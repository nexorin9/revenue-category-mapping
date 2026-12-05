"""判定内核（task 8）：候选唯一 + 依据有效 + 规则通过 → confirmed。

把「判得对」的可判定内核落成可测代码：

- confirmed：唯一候选 + 依据片段有效 + 节点规则通过；
- ambiguous：多候选 / 名称含糊 / 口径待裁定（**不猜、不塞「其他」兜底**）；
- rejected：脏行（冲红无关联键 / 方向金额矛盾 / 零金额 / 账期非法 / 空项目名 /
  金额非数字 / 字典版本不匹配 / 跨期）/ 越界输出。

判定结论**携带 dictionary_version**，便于跨月复算对拍（spec.md §8）。
模型输出只是建议；本内核不推进任何业务状态（state 由 state/machine.py 管）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from revenue_category.adapters.base import PERIOD_PATTERN, ChargeRecord, parse_amount
from revenue_category.dictionary.catalog import CATEGORY_BY_CODE, is_closed_set_category
from revenue_category.dictionary.matcher import MatchResult, MATCH_CODE, match
from revenue_category.dictionary.model import NodeRule
from revenue_category.judge import semantic
from revenue_category.pipeline.base import StageError

STATE_CONFIRMED = "confirmed"
STATE_AMBIGUOUS = "ambiguous"
STATE_REJECTED = "rejected"


@dataclass(frozen=True)
class Judgement:
    """一条流水经判定内核的结论。"""

    case_id: str
    source_ref: str
    state: str
    category_code: str | None = None
    candidates: tuple[str, ...] = ()
    confidence: float = 0.0
    evidence_span: tuple[int, int] | None = None
    evidence_text: str | None = None
    basis_ref: str | None = None
    dictionary_version: str = ""
    weak_key: bool = False
    reason: str = ""
    rejected_reason: str = ""

    @property
    def is_confirmed(self) -> bool:
        return self.state == STATE_CONFIRMED


class RejectRule:
    """拒判原因码（供按规则归因与指标分组）。"""

    PERIOD = "E_PERIOD"
    ITEM_NAME = "E_ITEM_NAME"
    AMOUNT = "E_AMOUNT"
    ZERO_AMOUNT = "E_ZERO_AMOUNT"
    DIRECTION_CONFLICT = "E_DIRECTION_CONFLICT"
    REVERSAL_NO_LINK = "E_REVERSAL_NO_LINK"
    VERSION_MISMATCH = "E_DICT_VERSION"
    CROSS_PERIOD = "E_CROSS_PERIOD"
    OUT_OF_RANGE = "E_OUTPUT_INVALID"


def _reject(case_id: str, source_ref: str, reason: str, rule: str, version: str) -> Judgement:
    return Judgement(
        case_id=case_id,
        source_ref=source_ref,
        state=STATE_REJECTED,
        dictionary_version=version,
        reason=reason,
        rejected_reason=rule,
    )


def _admission_check(raw: dict[str, Any], *, current_version: str) -> str | None:
    """数据准入校验。返回拒判原因码；通过返回 None。"""
    period = str(raw.get("period", "")).strip()
    if not PERIOD_PATTERN.match(period):
        return RejectRule.PERIOD

    name = str(raw.get("item_name", "")).strip()
    if not name or set(name) <= {"　", " ", "-", "—", "—"}:
        return RejectRule.ITEM_NAME

    try:
        amount = parse_amount(raw.get("amount"))
    except (ValueError, InvalidOperation):
        return RejectRule.AMOUNT
    if amount == 0:
        return RejectRule.ZERO_AMOUNT

    direction = str(raw.get("direction", "")).strip() or "收入"
    if (direction == "冲红" and amount > 0) or (direction == "收入" and amount < 0):
        return RejectRule.DIRECTION_CONFLICT
    # 冲红行缺原单关联键，不得单独归入任何一类（gold-rej-01 note）
    if amount < 0 and not raw.get("reversal_link_key"):
        return RejectRule.REVERSAL_NO_LINK

    declared = str(raw.get("dictionary_version", "")).strip()
    if declared and declared != current_version:
        return RejectRule.VERSION_MISMATCH

    charge_time = str(raw.get("charge_time", "")).strip()
    if charge_time[:7] and charge_time[:7] != period:
        return RejectRule.CROSS_PERIOD

    return None


#: 加收/扩展标记（spec.md R8：这些与 14 类无一一对应，必须进待确认桶）
_SURCHARGE_MARKERS = ("加收", "加急", "扩展", "加成", "附加")


def _detect_surcharge(item_name: str) -> str | None:
    """检测加收/扩展标记。返回命中的标记；无则 None。"""
    for marker in _SURCHARGE_MARKERS:
        if marker in item_name:
            return marker
    return None


def _anchor(name: str, category_code: str) -> tuple[tuple[int, int] | None, str | None]:
    """在项目名里找类目别名作为依据片段；没有就整段项目名。"""
    cat = CATEGORY_BY_CODE.get(category_code)
    if cat is None:
        return None, None
    for alias in sorted(cat.aliases, key=len, reverse=True):
        pos = name.find(alias)
        if pos >= 0:
            return (pos, pos + len(alias)), name[pos : pos + len(alias)]
    if name:
        return (0, len(name)), name
    return None, None


def judge_case(
    raw: dict[str, Any],
    *,
    case_id: str,
    current_version: str,
    hospital_by_code: dict[str, list[dict[str, str]]] | None = None,
    rules: dict[str, NodeRule] | None = None,
    index: int = 1,
) -> Judgement:
    """对一条收费流水做完整判定。"""
    source_ref = str(raw.get("source_ref", f"row:{index:05d}"))

    # 1. 数据准入（脏行进拒判，不静默丢弃）
    reject_rule = _admission_check(raw, current_version=current_version)
    if reject_rule:
        return _reject(case_id, source_ref, f"数据准入失败：{reject_rule}", reject_rule, current_version)

    # 2. 构造 ChargeRecord（准入已过，这里只作结构化）
    try:
        record = ChargeRecord(
            period=str(raw["period"]).strip(),
            dept_code=str(raw.get("dept_code", "")).strip(),
            dept_name=str(raw.get("dept_name", "")).strip(),
            item_code=str(raw.get("item_code", "")).strip(),
            item_name=str(raw["item_name"]).strip(),
            amount=parse_amount(raw.get("amount")),
            direction=str(raw.get("direction", "")).strip() or "收入",
            charge_time=str(raw.get("charge_time", "")).strip(),
            source_ref=source_ref,
        )
    except (ValueError, TypeError) as exc:
        return _reject(case_id, source_ref, f"结构校验失败：{exc}", RejectRule.ITEM_NAME, current_version)

    from revenue_category.dictionary.matcher import normalize as _normalize

    name_norm = _normalize(record.item_name)

    # 3a. 加收 / 扩展项：spec.md R8 与 discoveries.md D1 —— 不得当噪声剥掉或唯一归类，
    #     即使编码精确命中也必须进待确认桶（加收项与 14 类无一一对应）。
    surcharge = _detect_surcharge(record.item_name)
    if surcharge:
        return Judgement(
            case_id=case_id,
            source_ref=record.source_ref,
            state=STATE_AMBIGUOUS,
            candidates=(),
            dictionary_version=current_version,
            weak_key=record.weak_key,
            reason=f"加收/扩展项「{surcharge}」与 14 类无一一对应，须人工裁定",
        )

    # 3b. 多义关键词（陪护床 / 重症监护 / 介入治疗 等）：即使唯一匹配命中也不硬猜
    amb_rule = semantic.detect_ambiguity(name_norm)
    if amb_rule is not None:
        return Judgement(
            case_id=case_id,
            source_ref=record.source_ref,
            state=STATE_AMBIGUOUS,
            candidates=amb_rule.candidates,
            dictionary_version=current_version,
            weak_key=record.weak_key,
            reason=f"多义项目，人工裁定：{amb_rule.basis}",
        )

    # 4. 四级确定性匹配
    result = match(record, hospital_by_code or {}, dept_conditions=_dept_conditions(rules))
    return _verdict_from_match(
        case_id,
        record,
        result,
        current_version=current_version,
        rules=rules,
        raw=raw,
    )


def _dept_conditions(rules: dict[str, NodeRule] | None) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for code, rule in (rules or {}).items():
        if rule.requires_dept:
            out[code] = rule.requires_dept
    return out


def _verdict_from_match(
    case_id: str,
    record: ChargeRecord,
    result: MatchResult,
    *,
    current_version: str,
    rules: dict[str, NodeRule] | None,
    raw: dict[str, Any],
) -> Judgement:
    from revenue_category.dictionary.matcher import normalize

    name_norm = normalize(record.item_name)

    # 多候选 → ambiguous（显式保留，供人工裁定）
    if result.state == "ambiguous":
        cands = tuple(c.category_code for c in result.candidates)
        return Judgement(
            case_id=case_id,
            source_ref=record.source_ref,
            state=STATE_AMBIGUOUS,
            candidates=cands,
            dictionary_version=current_version,
            weak_key=result.weak_key,
            reason=result.reason,
        )

    # 唯一命中 → 走规则核对 + 依据片段 → confirmed
    if result.state == "resolved" and result.candidates:
        code = result.candidates[0].category_code
        rule = (rules or {}).get(code, NodeRule())
        if rule.excludes and code in rule.excludes:
            return Judgement(
                case_id=case_id, source_ref=record.source_ref, state=STATE_AMBIGUOUS,
                candidates=(code,), dictionary_version=current_version, weak_key=result.weak_key,
                reason=f"候选 {code} 被节点规则 excludes 排除，歧义保留",
            )
        span, text = _anchor(record.item_name, code)
        if span is None or text is None or not text.strip():
            return Judgement(
                case_id=case_id, source_ref=record.source_ref, state=STATE_REJECTED,
                dictionary_version=current_version, reason="无有效依据片段，不得 confirmed",
                rejected_reason=RejectRule.OUT_OF_RANGE,
            )
        # 越界校验：category 必须在树内、依据区间必须落在原文内
        if not is_closed_set_category(code) or span[0] < 0 or span[1] > len(record.item_name) or span[0] >= span[1]:
            return Judgement(
                case_id=case_id, source_ref=record.source_ref, state=STATE_REJECTED,
                dictionary_version=current_version, reason="输出越界（类别或依据区间）",
                rejected_reason=RejectRule.OUT_OF_RANGE,
            )
        cat = CATEGORY_BY_CODE[code]
        confidence = 0.9 if result.candidates[0].source == MATCH_CODE else 0.75
        return Judgement(
            case_id=case_id,
            source_ref=record.source_ref,
            state=STATE_CONFIRMED,
            category_code=code,
            candidates=(code,),
            confidence=confidence,
            evidence_span=span,
            evidence_text=text,
            basis_ref=cat.basis_ref,
            dictionary_version=current_version,
            weak_key=result.weak_key,
            reason=f"{result.candidates[0].source} 唯一命中",
        )

    # 4. 四级未命中 → 残差语义消歧（确定性规则，不猜类别）
    amb_rule = semantic.detect_ambiguity(name_norm)
    if amb_rule is not None:
        return Judgement(
            case_id=case_id,
            source_ref=record.source_ref,
            state=STATE_AMBIGUOUS,
            candidates=amb_rule.candidates,
            dictionary_version=current_version,
            weak_key=record.weak_key,
            reason=f"多义项目，人工裁定：{amb_rule.basis}",
        )

    resolution = semantic.resolve_residual(name_norm)
    if resolution is not None and is_closed_set_category(resolution.category_code):
        span, text = _anchor(record.item_name, resolution.category_code)
        if span is None:
            span, text = (0, len(record.item_name)), record.item_name
        cat = CATEGORY_BY_CODE[resolution.category_code]
        return Judgement(
            case_id=case_id,
            source_ref=record.source_ref,
            state=STATE_CONFIRMED,
            category_code=resolution.category_code,
            candidates=(resolution.category_code,),
            confidence=0.7,
            evidence_span=span,
            evidence_text=text,
            basis_ref=resolution.basis,
            dictionary_version=current_version,
            weak_key=record.weak_key,
            reason=f"残差语义消歧：{resolution.basis}",
        )

    # 判不了 → ambiguous（老实进待确认桶，不硬猜、不塞「其他」）
    return Judgement(
        case_id=case_id,
        source_ref=record.source_ref,
        state=STATE_AMBIGUOUS,
        dictionary_version=current_version,
        weak_key=record.weak_key,
        reason="四级匹配与残差规则均未命中，需人工裁定",
    )


def judge_batch(
    rows: list[tuple[str, dict[str, Any]]],
    *,
    current_version: str,
    hospital_by_code: dict[str, list[dict[str, str]]] | None = None,
    rules: dict[str, NodeRule] | None = None,
) -> list[Judgement]:
    """批量判定。``rows`` = [(case_id, raw_dict), ...]。"""
    return [
        judge_case(
            raw, case_id=case_id, current_version=current_version,
            hospital_by_code=hospital_by_code, rules=rules, index=i,
        )
        for i, (case_id, raw) in enumerate(rows, start=1)
    ]


__all__ = [
    "RejectRule",
    "STATE_AMBIGUOUS",
    "STATE_CONFIRMED",
    "STATE_REJECTED",
    "Judgement",
    "judge_batch",
    "judge_case",
]
