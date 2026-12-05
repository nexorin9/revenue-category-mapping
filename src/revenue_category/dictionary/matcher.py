"""四级匹配器（task 5）：编码精确 / 别名 / 归一 / 模糊 + 同名跨科室歧义拒绝。

确定性归类第一道关口，也是模型不可越过的闸门。四级：

1. 非空 ``item_code`` 命中院内编码对照表（权威键，spec.md R5）；
2. 别名词表精确命中；
3. 字符归一（全角半角、空白、常见后缀）后精确或前缀命中；
4. 编辑距离模糊命中（阈值可配）。

同名跨科室（requires_dept）返回**多候选并标 ambiguous**，禁止塞「其他」兜底。
四级都不命中返回 ``unresolved``，交残差路径（模型），不得直接给类别。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from revenue_category.adapters.base import ChargeRecord
from revenue_category.dictionary.catalog import (
    ALIAS_TO_CATEGORY,
    CATEGORY_BY_CODE,
    CATEGORY_CODES,
)

MATCH_CODE = "code_exact"
MATCH_ALIAS = "alias_exact"
MATCH_NORMALIZED = "normalized"
MATCH_FUZZY = "fuzzy"
MATCH_NONE = "unresolved"

#: 归一化时剥离的常见后缀（**不含「加收 / 扩展」**——见 spec.md R8，加收项进歧义桶）
_STRIP_SUFFIXES = ("（自费）", "(自费)", "（甲类）", "(甲类)", "（乙类）", "(乙类)")


@dataclass(frozen=True)
class Candidate:
    """一个候选归属：类别码 + 命中来源 + 命中强度。"""

    category_code: str
    source: str
    score: float = 1.0

    def as_dict(self) -> dict[str, object]:
        return {"category_code": self.category_code, "source": self.source, "score": self.score}


@dataclass
class MatchResult:
    """匹配结果。"""

    candidates: list[Candidate] = field(default_factory=list)
    state: str = MATCH_NONE  # resolved / ambiguous / unresolved
    weak_key: bool = False
    reason: str = ""

    @property
    def is_ambiguous(self) -> bool:
        return self.state == "ambiguous"

    @property
    def is_resolved(self) -> bool:
        return self.state == "resolved"


def normalize(name: str) -> str:
    """字符归一：全角转半角、去所有空白、剥离自费/甲乙类后缀、统一括号。"""
    text = unicodedata.normalize("NFKC", name)
    text = re.sub(r"\s+", "", text)
    for suffix in _STRIP_SUFFIXES:
        text = text.replace(suffix, "")
    return text.strip()


def _edit_distance(a: str, b: str) -> int:
    """Levenshtein 编辑距离（DP，短串足够）。"""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(
                min(
                    current[j - 1] + 1,
                    previous[j] + 1,
                    previous[j - 1] + (0 if char_a == char_b else 1),
                )
            )
        previous = current
    return previous[-1]


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    distance = _edit_distance(a, b)
    return 1.0 - distance / max(len(a), len(b))


def match(
    record: ChargeRecord,
    hospital_by_code: dict[str, list[dict[str, str]]],
    *,
    dept_conditions: dict[str, tuple[str, ...]] | None = None,
    fuzzy_threshold: float = 0.75,
) -> MatchResult:
    """对一条记录做四级匹配。

    ``hospital_by_code`` 是院内对照表按 item_code 索引（每行含 category_code / dept_code）。
    ``dept_conditions`` 是 requires_dept 规则：category_code → 允许的科室编码集合。
    """
    dept_conditions = dept_conditions or {}
    weak_key = record.weak_key

    def _with_dept_filter(candidates: list[Candidate]) -> MatchResult:
        filtered: list[Candidate] = []
        for cand in candidates:
            required = dept_conditions.get(cand.category_code, ())
            if required and record.dept_code and record.dept_code not in required:
                continue  # requires_dept 不满足，剔除
            filtered.append(cand)
        # 去重（同一类别多条命中只留最高分）
        best: dict[str, Candidate] = {}
        for cand in filtered:
            if cand.category_code not in best or cand.score > best[cand.category_code].score:
                best[cand.category_code] = cand
        unique = list(best.values())
        if not unique:
            return MatchResult(state=MATCH_NONE, weak_key=weak_key, reason="候选被科室条件剔除后为空")
        if len(unique) > 1:
            return MatchResult(
                candidates=unique,
                state="ambiguous",
                weak_key=weak_key,
                reason="多候选且无法按科室唯一收敛（同名跨科室歧义）",
            )
        return MatchResult(candidates=unique, state="resolved", weak_key=weak_key, reason="唯一命中")

    # 级别 1：编码精确
    if record.item_code:
        rows = hospital_by_code.get(record.item_code, [])
        codes = {r.get("category_code", "") for r in rows}
        codes = {c for c in codes if c in CATEGORY_CODES}
        # 同名跨科室：同一编码在不同科室映射到不同类 → 多候选
        if codes:
            dept_to_code = {
                r.get("dept_code", ""): r.get("category_code", "")
                for r in rows
                if r.get("category_code") in CATEGORY_CODES
            }
            if len(dept_to_code) > 1 and record.dept_code in dept_to_code:
                code = dept_to_code[record.dept_code]
                return _with_dept_filter([Candidate(code, MATCH_CODE)])
            if len(codes) > 1:
                return _with_dept_filter([Candidate(c, MATCH_CODE) for c in sorted(codes)])
            # 单类目但 dept_code 不匹配任何一行 → 歧义（同名跨科室，禁止兜底）
            known_depts = {d for d in dept_to_code if d}
            if known_depts and record.dept_code and record.dept_code not in known_depts:
                return MatchResult(
                    candidates=[Candidate(c, MATCH_CODE) for c in sorted(codes)],
                    state="ambiguous",
                    weak_key=weak_key,
                    reason=f"编码跨科室多义：{record.item_code} 在 {sorted(known_depts)} 下各有映射，本行科室 {record.dept_code} 无对应",
                )
            return _with_dept_filter([Candidate(next(iter(codes)), MATCH_CODE)])

    # 级别 2：别名精确
    alias_code = ALIAS_TO_CATEGORY.get(record.item_name.strip())
    if alias_code:
        return _with_dept_filter([Candidate(alias_code, MATCH_ALIAS)])

    # 级别 3：归一后精确 / 前缀
    normalized = normalize(record.item_name)
    for alias, code in ALIAS_TO_CATEGORY.items():
        norm_alias = normalize(alias)
        if normalized == norm_alias:
            return _with_dept_filter([Candidate(code, MATCH_NORMALIZED, 0.95)])
    prefix_hits = [
        Candidate(code, MATCH_NORMALIZED, 0.85)
        for alias, code in ALIAS_TO_CATEGORY.items()
        if normalized.startswith(normalize(alias)) and normalize(alias)
    ]
    if prefix_hits:
        return _with_dept_filter(prefix_hits)

    # 级别 3b：归一后子串包含（取最长别名，且须唯一类别）。
    # 只收长度≥3 的别名，避免「床」这类单字误伤「陪护床使用费」等多义项；
    # 多个不同类别同时命中则不返回，交残差/人工（不硬猜）。
    contains_hits: list[tuple[int, str]] = []
    for alias, code in ALIAS_TO_CATEGORY.items():
        norm_alias = normalize(alias)
        if len(norm_alias) >= 3 and norm_alias in normalized:
            contains_hits.append((len(norm_alias), code))
    if contains_hits:
        contains_hits.sort(key=lambda x: -x[0])
        unique_codes = {code for _, code in contains_hits}
        if len(unique_codes) == 1:
            longest = contains_hits[0][0]
            return _with_dept_filter([Candidate(contains_hits[0][1], MATCH_NORMALIZED, 0.8)])

    # 级别 4：编辑距离模糊（阈值可配）
    fuzzy: list[Candidate] = []
    for alias, code in ALIAS_TO_CATEGORY.items():
        score = _similarity(normalized, normalize(alias))
        if score >= fuzzy_threshold:
            fuzzy.append(Candidate(code, MATCH_FUZZY, round(score, 3)))
    if fuzzy:
        return _with_dept_filter(fuzzy)

    # 四级都未命中：交残差路径，不给类别
    return MatchResult(state=MATCH_NONE, weak_key=weak_key, reason="四级匹配均未命中，交残差语义消歧")


__all__ = [
    "MATCH_ALIAS",
    "MATCH_CODE",
    "MATCH_FUZZY",
    "MATCH_NONE",
    "MATCH_NORMALIZED",
    "Candidate",
    "MatchResult",
    "match",
    "normalize",
]
