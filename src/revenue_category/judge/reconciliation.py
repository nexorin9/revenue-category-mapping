"""勾稽复算（task 26）：Σ14 类 = 本期收入总额（容差 0.01 元，不平不抹平）。

依据 ``domain/corpus/settlement/settlement_list_js_…txt``（苏医保办发〔2021〕38 号）
第二条的勾稽关系。本产品口径：Σ14 类金额 = 本期收入总额，容差 0.01 元。
不平**不抹平**：不平条目进失败清单并报差额；一归多 / 多归一显式标记。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

TOLERANCE = Decimal("0.01")


@dataclass
class CategoryAmount:
    """一类费用的金额与占比。"""

    category_code: str
    category_name: str
    rows: int
    amount: Decimal
    share: Decimal


@dataclass
class ReconciliationResult:
    """勾稽复算结果。"""

    period_total: Decimal
    category_sum: Decimal
    difference: Decimal
    balanced: bool
    categories: list[CategoryAmount] = field(default_factory=list)
    unbalanced_items: list[str] = field(default_factory=list)
    multi_map_items: list[str] = field(default_factory=list)

    def as_dict(self):
        return {
            "period_total": f"{self.period_total:.2f}",
            "category_sum": f"{self.category_sum:.2f}",
            "difference": f"{self.difference:.2f}",
            "balanced": self.balanced,
            "categories": [
                {
                    "code": c.category_code,
                    "name": c.category_name,
                    "rows": c.rows,
                    "amount": f"{c.amount:.2f}",
                    "share": f"{c.share:.4f}",
                }
                for c in self.categories
            ],
            "unbalanced_items": self.unbalanced_items,
            "multi_map_items": self.multi_map_items,
        }


def reconcile(
    period_total: Decimal,
    category_amounts: dict[str, Decimal],
    *,
    category_rows: dict[str, int] | None = None,
    category_names: dict[str, str] | None = None,
    tolerance: Decimal = TOLERANCE,
    multi_map: dict[str, list[str]] | None = None,
) -> ReconciliationResult:
    """按 14 类汇总金额与本期总额逐项比对。

    ``multi_map`` = source_ref → [category_code,...]；同一行归入多类 → 显式标记。
    """
    category_rows = category_rows or {}
    category_names = category_names or {}
    category_sum = sum(category_amounts.values(), Decimal("0.00"))
    difference = period_total - category_sum
    balanced = abs(difference) <= tolerance

    cats: list[CategoryAmount] = []
    for code, amount in sorted(category_amounts.items()):
        share = (amount / category_sum) if category_sum else Decimal("0.00")
        cats.append(
            CategoryAmount(
                category_code=code,
                category_name=category_names.get(code, code),
                rows=category_rows.get(code, 0),
                amount=amount,
                share=share,
            )
        )

    unbalanced: list[str] = []
    if not balanced:
        unbalanced.append(f"Σ14 类 {category_sum:.2f} 与本期总额 {period_total:.2f} 差 {difference:.2f} 元")

    multi_items: list[str] = []
    for ref, codes in (multi_map or {}).items():
        if len(codes) > 1:
            multi_items.append(f"{ref} 被归入多类：{sorted(set(codes))}")

    return ReconciliationResult(
        period_total=period_total,
        category_sum=category_sum,
        difference=difference,
        balanced=balanced,
        categories=cats,
        unbalanced_items=unbalanced,
        multi_map_items=multi_items,
    )


__all__ = ["TOLERANCE", "CategoryAmount", "ReconciliationResult", "reconcile"]
