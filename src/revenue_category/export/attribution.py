"""口径反查与差异归因（task 41）：反查 sheet + 一归多/多归一归因。

面对 14 类与院内收费科目的一对多/多对一关系（月报里出现的差额），说清
「哪几行、归到哪几类、差多少、为什么」，让财务主管拿着清单去问科室。

归因分组四类：多归一的科目 / 一归多的行 / 金额精度差 / 口径缺项。
每条归因附 source_ref 与金额，人能点回原行核对。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from revenue_category.dictionary.catalog import CATEGORY_BY_CODE, is_closed_set_category
from revenue_category.pipeline.vertical import Verdict

GROUP_MULTI_TO_ONE = "多归一的科目"
GROUP_ONE_TO_MULTI = "一归多的行"
GROUP_PRECISION = "金额精度差"
GROUP_MISSING = "口径缺项"


@dataclass
class AttributionItem:
    """一条归因。"""

    group: str
    source_ref: str
    amount: Decimal
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {"group": self.group, "source_ref": self.source_ref,
                "amount": f"{self.amount:.2f}", "detail": self.detail}


@dataclass
class Attribution:
    """口径反查 + 差异归因结果。"""

    lookups: list[dict[str, Any]] = field(default_factory=list)
    items: list[AttributionItem] = field(default_factory=list)

    def by_group(self) -> dict[str, list[AttributionItem]]:
        grouped: dict[str, list[AttributionItem]] = {}
        for item in self.items:
            grouped.setdefault(item.group, []).append(item)
        return grouped

    def group_summary(self) -> dict[str, dict[str, Any]]:
        """每组的条数与金额合计。"""
        out: dict[str, dict[str, Any]] = {}
        for group, items in self.by_group().items():
            out[group] = {
                "count": len(items),
                "amount": f"{sum((i.amount for i in items), Decimal('0.00')):.2f}",
            }
        return out


def lookup_category(
    item_code: str,
    dept_code: str,
    item_name: str,
    hospital_by_code: dict[str, list[dict[str, str]]],
) -> dict[str, Any]:
    """按 item_code / dept_code / 项目名反查归属类别与依据。"""
    rows = hospital_by_code.get(item_code, []) if item_code else []
    matches = [r for r in rows if not r.get("dept_code") or r.get("dept_code") == dept_code] if dept_code else rows
    codes = {r.get("category_code", "") for r in matches if is_closed_set_category(r.get("category_code", ""))}
    return {
        "item_code": item_code,
        "dept_code": dept_code,
        "item_name": item_name,
        "category_codes": sorted(codes),
        "category_names": [CATEGORY_BY_CODE[c].name for c in sorted(codes) if c in CATEGORY_BY_CODE],
        "unique": len(codes) == 1,
    }


def attribute(
    verdicts: list[Verdict],
    *,
    reconciliation_difference: Decimal,
    hospital_by_code: dict[str, list[dict[str, str]]] | None = None,
) -> Attribution:
    """产出反查表 + 四类归因分组。归因金额合计应等于勾稽不平差额（容差 0.01）。"""
    hospital_by_code = hospital_by_code or {}
    result = Attribution()

    seen: set[tuple[str, str, str]] = set()
    code_to_refs: dict[str, list[Verdict]] = {}
    for v in verdicts:
        key = (v.item_code, v.dept_code, v.item_name)
        if key not in seen:
            seen.add(key)
            result.lookups.append(
                lookup_category(v.item_code, v.dept_code, v.item_name, hospital_by_code)
            )
        if v.category_code:
            code_to_refs.setdefault(v.category_code, []).append(v)

    # 多归一的科目：多个院内科目归到同一类且类内金额与差额相关
    for code, refs in code_to_refs.items():
        distinct_items = {(r.item_code, r.dept_code) for r in refs}
        if len(distinct_items) > 1:
            for ref in refs[:3]:  # 每条归因可点回原行
                result.items.append(AttributionItem(
                    group=GROUP_MULTI_TO_ONE,
                    source_ref=ref.source_ref,
                    amount=ref.amount,
                    detail=f"多个院内科目归入 {CATEGORY_BY_CODE.get(code, code).name}",
                ))

    # 一归多的行：同一 source_ref 出现在多个类
    refs_seen: dict[str, set[str]] = {}
    for v in verdicts:
        if v.category_code:
            refs_seen.setdefault(v.source_ref, set()).add(v.category_code)
    for ref, codes in refs_seen.items():
        if len(codes) > 1:
            first = next((v for v in verdicts if v.source_ref == ref), None)
            result.items.append(AttributionItem(
                group=GROUP_ONE_TO_MULTI,
                source_ref=ref,
                amount=first.amount if first else Decimal("0.00"),
                detail=f"同一行归入多类：{sorted(codes)}",
            ))

    # 口径缺项：无法归入 14 类的院内自定科目（歧义/拒判行）
    for v in verdicts:
        if v.state != "confirmed":
            result.items.append(AttributionItem(
                group=GROUP_MISSING,
                source_ref=v.source_ref,
                amount=v.amount,
                detail=f"「{v.item_name}」未能归入 14 类，须财务处确认口径",
            ))

    # 金额精度差：不平差额本身（容差内记 0）
    if abs(reconciliation_difference) > Decimal("0.01"):
        result.items.append(AttributionItem(
            group=GROUP_PRECISION,
            source_ref="(批次汇总)",
            amount=reconciliation_difference,
            detail="勾稽不平差额，按不平如实报出，不摊派抹平",
        ))

    return result


__all__ = [
    "GROUP_MISSING",
    "GROUP_MULTI_TO_ONE",
    "GROUP_ONE_TO_MULTI",
    "GROUP_PRECISION",
    "Attribution",
    "AttributionItem",
    "attribute",
    "lookup_category",
]
