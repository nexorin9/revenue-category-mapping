"""竖切归类：把一条收费流水归到 14 类之一，并给出可回指的原文片段依据。

这是本产品主路径的**最窄一条真实路径**——四段链（analyse → locate → verify → assign）
在完整形态下分别由 id 20–24 承担；本模块先把「输入 → 归属结论 + 依据片段 → 可核对产物」
这条主干跑通，支撑后续段级留痕、判定内核与勾稽复算接上来。

本阶段只走两条**确定性**路径：

1. **编码精确**：院内收费项目编码命中院内对照表（权威键，spec.md R5「编码优先」）。
2. **名称精确**：收费项目名称整体命中别名集（院内别名 → 官方类目的桥）。

两条都不命中时**不猜、不塞「其他」兜底**，直接进歧义桶等人工裁定（spec.md R8）。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from revenue_category.adapters.base import ChargeRecord
from revenue_category.adapters.common import EVIDENCE_MAX_CHARS
from revenue_category.dictionary.catalog import (
    ALIAS_TO_CATEGORY,
    CATEGORY_BY_CODE,
    DICTIONARY_VERSION,
    CategoryDef,
    category_of_alias,
)

#: 归属状态（本阶段只出两种；ambiguous = 等人工裁定）
STATE_CONFIRMED = "confirmed"
STATE_AMBIGUOUS = "ambiguous"

#: 命中来源标记
MATCH_ITEM_CODE = "item_code_exact"
MATCH_NAME = "name_exact"
MATCH_NONE = "none"


@dataclass(frozen=True)
class HospitalMapRow:
    """院内「收费项目 → 14 类」对照表的一行。"""

    item_code: str
    item_name: str
    dept_code: str
    category_code: str
    basis_label: str


@dataclass(frozen=True)
class Verdict:
    """一条流水的归属结论。

    ``evidence_span`` 是**原始项目名内的字符区间**，``evidence_text`` 是对应的原文片段——
    财务主管可以拿这一段去回查原始流水，这就是「判得对」能被人复核的前提。
    """

    case_id: str
    source_ref: str
    period: str
    dept_code: str
    dept_name: str
    item_code: str
    item_name: str
    amount: Decimal
    state: str
    category_code: str | None
    category_name: str | None
    match_source: str
    evidence_span: tuple[int, int] | None
    evidence_text: str | None
    basis_ref: str | None
    dictionary_version: str
    weak_key: bool
    reason: str

    @property
    def is_confirmed(self) -> bool:
        return self.state == STATE_CONFIRMED


@dataclass
class HospitalMap:
    """院内对照表索引。"""

    rows: tuple[HospitalMapRow, ...] = ()
    by_code: dict[str, list[HospitalMapRow]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> "HospitalMap":
        rows: list[HospitalMapRow] = []
        with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
            for raw in csv.DictReader(handle):
                item_code = (raw.get("item_code") or "").strip()
                if not item_code:
                    continue
                rows.append(
                    HospitalMapRow(
                        item_code=item_code,
                        item_name=(raw.get("item_name") or "").strip(),
                        dept_code=(raw.get("dept_code") or "").strip(),
                        category_code=(raw.get("category_code") or "").strip(),
                        basis_label=(raw.get("basis_label") or "").strip(),
                    )
                )
        by_code: dict[str, list[HospitalMapRow]] = {}
        for row in rows:
            by_code.setdefault(row.item_code, []).append(row)
        return cls(rows=tuple(rows), by_code=by_code)

    @property
    def empty(self) -> bool:
        return not self.rows


def _anchor_span(item_name: str, category: CategoryDef) -> tuple[tuple[int, int] | None, str | None]:
    """在项目名里找出该类目的别名片段，作为可回指的原文依据。

    找不到别名时退回整段项目名——依据仍然是输入原文，只是粒度粗一档。
    """
    best: tuple[int, int] | None = None
    for alias in sorted(category.aliases, key=len, reverse=True):
        pos = item_name.find(alias)
        if pos >= 0:
            best = (pos, pos + len(alias))
            break
    if best is None:
        if not item_name:
            return None, None
        # 超长脏名：原文完整留在记录与 source_ref 指向的原始行，
        # 依据片段只取前 N 字，避免依据列被一条脏名撑爆。
        end = min(len(item_name), EVIDENCE_MAX_CHARS)
        return (0, end), item_name[:end]
    return best, item_name[best[0] : best[1]]


def classify(record: ChargeRecord, index: int, hospital_map: HospitalMap) -> Verdict:
    """把一条流水归到 14 类之一，或明确标为歧义。"""
    case_id = f"{record.period}-{index:05d}"
    item_name = record.item_name.strip()

    # 路径一：编码精确（权威键优先，spec.md R5）
    if record.item_code:
        matches = hospital_map.by_code.get(record.item_code, [])
        if not matches:
            reason = f"编码 {record.item_code} 不在院内对照表内"
            return _ambiguous(record, case_id, MATCH_NONE, reason)
        categories = {m.category_code for m in matches}
        if len(categories) > 1:
            return _ambiguous(
                record,
                case_id,
                MATCH_ITEM_CODE,
                f"编码 {record.item_code} 对应多个类目（{'、'.join(sorted(categories))}），口径待裁定",
            )
        match = matches[0]
        category = CATEGORY_BY_CODE.get(match.category_code)
        if category is None:
            return _ambiguous(
                record, case_id, MATCH_ITEM_CODE, f"对照表类别 {match.category_code} 不在 14 类闭集内"
            )
        if match.dept_code and record.dept_code and match.dept_code != record.dept_code:
            return _ambiguous(
                record,
                case_id,
                MATCH_ITEM_CODE,
                f"同名跨科室：编码 {record.item_code} 在科室 {match.dept_code} 下有映射，本行科室为 {record.dept_code}",
            )
        span, text = _anchor_span(item_name, category)
        return Verdict(
            case_id=case_id,
            source_ref=record.source_ref,
            period=record.period,
            dept_code=record.dept_code,
            dept_name=record.dept_name,
            item_code=record.item_code,
            item_name=item_name,
            amount=record.amount,
            state=STATE_CONFIRMED,
            category_code=category.code,
            category_name=category.name,
            match_source=MATCH_ITEM_CODE,
            evidence_span=span,
            evidence_text=text,
            basis_ref=category.basis_ref,
            dictionary_version=DICTIONARY_VERSION,
            weak_key=record.weak_key,
            reason=f"编码 {record.item_code} 命中院内对照表",
        )

    # 路径二：名称精确（院内别名 → 官方类目）
    category = category_of_alias(item_name)
    if category is not None:
        span, text = _anchor_span(item_name, category)
        return Verdict(
            case_id=case_id,
            source_ref=record.source_ref,
            period=record.period,
            dept_code=record.dept_code,
            dept_name=record.dept_name,
            item_code=record.item_code,
            item_name=item_name,
            amount=record.amount,
            state=STATE_CONFIRMED,
            category_code=category.code,
            category_name=category.name,
            match_source=MATCH_NAME,
            evidence_span=span,
            evidence_text=text,
            basis_ref=category.basis_ref,
            dictionary_version=DICTIONARY_VERSION,
            weak_key=record.weak_key,
            reason=f"项目名精确命中别名「{item_name}」",
        )

    # 两条确定性路径都不命中：老实进歧义桶，不猜、不塞「其他」
    reason = "编码与别名均未命中，且名称非精确别名，需人工裁定"
    if record.weak_key:
        reason += "（弱键条目）"
    return _ambiguous(record, case_id, MATCH_NONE, reason)


def _ambiguous(
    record: ChargeRecord, case_id: str, match_source: str, reason: str
) -> Verdict:
    return Verdict(
        case_id=case_id,
        source_ref=record.source_ref,
        period=record.period,
        dept_code=record.dept_code,
        dept_name=record.dept_name,
        item_code=record.item_code,
        item_name=record.item_name.strip(),
        amount=record.amount,
        state=STATE_AMBIGUOUS,
        category_code=None,
        category_name=None,
        match_source=match_source,
        evidence_span=None,
        evidence_text=None,
        basis_ref=None,
        dictionary_version=DICTIONARY_VERSION,
        weak_key=record.weak_key,
        reason=reason,
    )


def classify_all(records: list[ChargeRecord], hospital_map: HospitalMap) -> list[Verdict]:
    """批量归类。"""
    return [classify(record, index, hospital_map) for index, record in enumerate(records, start=1)]


def summarise(verdicts: list[Verdict], total_amount: Decimal) -> dict[str, object]:
    """汇总本批的归属情况与金额口径。"""
    confirmed = [v for v in verdicts if v.state == STATE_CONFIRMED]
    ambiguous = [v for v in verdicts if v.state == STATE_AMBIGUOUS]
    confirmed_amount = sum((v.amount for v in confirmed), Decimal("0.00"))
    ambiguous_amount = sum((v.amount for v in ambiguous), Decimal("0.00"))
    unaccounted = total_amount - confirmed_amount - ambiguous_amount
    return {
        "total_rows": len(verdicts),
        "confirmed_rows": len(confirmed),
        "ambiguous_rows": len(ambiguous),
        "total_amount": total_amount,
        "confirmed_amount": confirmed_amount,
        "ambiguous_amount": ambiguous_amount,
        "unaccounted_amount": unaccounted,
        "categories": sorted({v.category_code for v in confirmed if v.category_code}),
    }


__all__ = [
    "ALIAS_TO_CATEGORY",
    "HospitalMap",
    "HospitalMapRow",
    "MATCH_ITEM_CODE",
    "MATCH_NAME",
    "MATCH_NONE",
    "STATE_AMBIGUOUS",
    "STATE_CONFIRMED",
    "Verdict",
    "classify",
    "classify_all",
    "summarise",
]
