"""14 类占比与环比报表（task 42，report 子命令）。

经营分析岗要的不是单月数字，而是「14 类占比是否漂了」。本期与上期对比 14 类金额、
占比、占比变化百分点，以及新增/消失科目清单，超阈值的占比漂移标 drift。
环比读上期已归档批次快照，不重新取数。上期不存在时报错点名可用批次，不按零计算。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from revenue_category.dictionary.catalog import CATEGORY_BY_CODE, CATEGORY_CODES

DEFAULT_DRIFT_THRESHOLD = 1.0  # 百分点


class PreviousPeriodMissingError(ValueError):
    """上期批次不存在。"""

    def __init__(self, period: str, available: list[str]) -> None:
        self.period = period
        super().__init__(
            f"上期批次 {period!r} 不存在，可用批次：{', '.join(available) or '(无)'};"
            "不按零计算（会造出假的占比漂移）"
        )


@dataclass
class CategoryComparison:
    """一类的环比。"""

    code: str
    name: str
    current_amount: Decimal
    previous_amount: Decimal
    current_share: Decimal
    previous_share: Decimal
    delta_point: Decimal  # 百分点变化
    drift: bool
    new_items: list[str] = field(default_factory=list)
    gone_items: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "current_amount": f"{self.current_amount:.2f}",
            "previous_amount": f"{self.previous_amount:.2f}",
            "current_share": f"{self.current_share:.4f}",
            "previous_share": f"{self.previous_share:.4f}",
            "delta_point": f"{self.delta_point:.4f}",
            "drift": self.drift,
            "new_items": self.new_items,
            "gone_items": self.gone_items,
        }


@dataclass
class Report:
    """环比报表。"""

    period: str
    previous_period: str
    threshold: float
    comparisons: list[CategoryComparison]

    @property
    def drift_codes(self) -> list[str]:
        return [c.code for c in self.comparisons if c.drift]

    def as_dict(self) -> dict[str, Any]:
        return {
            "period": self.period,
            "previous_period": self.previous_period,
            "threshold": self.threshold,
            "drift_codes": self.drift_codes,
            "comparisons": [c.as_dict() for c in self.comparisons],
        }


def _shares(amounts: dict[str, Decimal]) -> dict[str, Decimal]:
    total = sum(amounts.values(), Decimal("0.00"))
    return {code: (amounts.get(code, Decimal("0.00")) / total if total else Decimal("0.00"))
            for code in amounts}


def compare_periods(
    current: dict[str, Any],
    previous: dict[str, Any],
    *,
    threshold: float = DEFAULT_DRIFT_THRESHOLD,
) -> Report:
    """比较两期快照的 14 类金额/占比。``current`` / ``previous`` 是 manifest+汇总结构。"""
    cur_amounts = {k: Decimal(str(v)) for k, v in current.get("category_amounts", {}).items()}
    prev_amounts = {k: Decimal(str(v)) for k, v in previous.get("category_amounts", {}).items()}
    cur_items = {k: set(v) for k, v in current.get("category_items", {}).items()}
    prev_items = {k: set(v) for k, v in previous.get("category_items", {}).items()}

    cur_shares = _shares(cur_amounts)
    prev_shares = _shares(prev_amounts)

    comparisons: list[CategoryComparison] = []
    for code in CATEGORY_CODES:
        cs = cur_shares.get(code, Decimal("0.00"))
        ps = prev_shares.get(code, Decimal("0.00"))
        delta = (cs - ps) * 100  # 百分点
        drift = abs(delta) > Decimal(str(threshold))
        comparisons.append(CategoryComparison(
            code=code,
            name=CATEGORY_BY_CODE[code].name,
            current_amount=cur_amounts.get(code, Decimal("0.00")),
            previous_amount=prev_amounts.get(code, Decimal("0.00")),
            current_share=cs,
            previous_share=ps,
            delta_point=delta,
            drift=drift,
            new_items=sorted(cur_items.get(code, set()) - prev_items.get(code, set())),
            gone_items=sorted(prev_items.get(code, set()) - cur_items.get(code, set())),
        ))
    return Report(
        period=current.get("period", ""),
        previous_period=previous.get("period", ""),
        threshold=threshold,
        comparisons=comparisons,
    )


def load_archived(root: str | Path, period: str) -> dict[str, Any] | None:
    """读已归档批次快照（out/<period>/report-data.json）。"""
    path = Path(root) / period / "report-data.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def list_archived(root: str | Path) -> list[str]:
    """列出已归档账期。"""
    root = Path(root)
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "report-data.json").exists())


def write_report_md(report: Report, path: str | Path) -> Path:
    """落报表 md（数字与还原表同源同批）。"""
    lines: list[str] = []
    lines.append(f"# 收入费用 14 类占比与环比 · {report.period}")
    lines.append("")
    lines.append(f"- 对比上期：{report.previous_period}")
    lines.append(f"- 漂移阈值：{report.threshold} 个百分点")
    lines.append(f"- 漂移类目：{', '.join(report.drift_codes) or '无'}")
    lines.append("")
    lines.append("| 类目 | 本期金额 | 上期金额 | 本期占比 | 上期占比 | 变化(百分点) | 漂移 | 新增/消失科目 |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |")
    for c in report.comparisons:
        mark = "是" if c.drift else "否"
        changes = []
        if c.new_items:
            changes.append("新增 " + "/".join(c.new_items))
        if c.gone_items:
            changes.append("消失 " + "/".join(c.gone_items))
        lines.append(
            f"| {c.name} | {c.current_amount:.2f} | {c.previous_amount:.2f} | "
            f"{c.current_share * 100:.2f}% | {c.previous_share * 100:.2f}% | "
            f"{c.delta_point:.2f} | {mark} | {'；'.join(changes) or '-'} |"
        )
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


__all__ = [
    "DEFAULT_DRIFT_THRESHOLD",
    "CategoryComparison",
    "PreviousPeriodMissingError",
    "Report",
    "compare_periods",
    "list_archived",
    "load_archived",
    "write_report_md",
]
