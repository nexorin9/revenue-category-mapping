"""增量归类（task 39）：拉历史映射做增量，只处理新增与变更条目。

每月全量重跑 1.2 万行不现实——多数收费项目跨月不变。用
GET {FINANCE_BASE_URL}/api/v1/revenue-structure/mappings?period= 拉回历史映射，
把已归类且口径未变的条目直接复用，只对新增项目、口径变更项目与字典版本变化影响到
的条目重跑归类。增量必须给出「跳过多少、为什么跳过」的数字。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

import httpx

from revenue_category.config import Settings, get_settings

#: 增量判定结果
SKIPPED_REUSED = "skipped_reused"
NEEDS_RECHECK = "needs_recheck"
NEEDS_CLASSIFY = "needs_classify"


@dataclass
class HistoryIndex:
    """历史映射索引：(item_code, dept_code) → (category_code, dictionary_version)。"""

    entries: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)

    @classmethod
    def from_items(cls, items: Iterable[dict[str, Any]]) -> "HistoryIndex":
        index: dict[tuple[str, str], tuple[str, str]] = {}
        for item in items:
            key = (str(item.get("item_code", "")).strip(), str(item.get("dept_code", "")).strip())
            value = (
                str(item.get("category_code", "")).strip(),
                str(item.get("dictionary_version", "")).strip(),
            )
            index[key] = value
        return cls(entries=index)

    def get(self, item_code: str, dept_code: str) -> tuple[str, str] | None:
        return self.entries.get((item_code.strip(), dept_code.strip()))


def fetch_history(
    *,
    period: str,
    settings: Settings | None = None,
    transport: httpx.BaseTransport | None = None,
) -> HistoryIndex:
    """分页拉历史映射。凭据来自环境变量。"""
    settings = settings or get_settings()
    url = settings.finance_base_url.rstrip("/") + "/api/v1/revenue-structure/mappings"
    headers = {"Authorization": f"Bearer {settings.finance_api_token}"}
    items: list[dict[str, Any]] = []
    cursor: str | None = None
    with httpx.Client(timeout=settings.model_timeout, transport=transport) as client:
        while True:
            params: dict[str, Any] = {"period": period, "page_size": 200}
            if cursor:
                params["cursor"] = cursor
            response = client.get(url, headers=headers, params=params)
            response.raise_for_status()
            data = response.json()
            items.extend(data.get("items", []))
            cursor = data.get("next_cursor")
            if not cursor:
                break
    return HistoryIndex.from_items(items)


@dataclass
class IncrementalDecision:
    """一行的增量判定。"""

    item_code: str
    dept_code: str
    action: str  # skipped_reused / needs_recheck / needs_classify
    category_code: str = ""
    reason: str = ""


def decide_incremental(
    rows: list[dict[str, Any]],
    history: HistoryIndex,
    *,
    current_version: str,
    changed_items: set[tuple[str, str]] | None = None,
) -> list[IncrementalDecision]:
    """判定每行：命中历史且字典版本未变且未变更 → 复用；版本变 → 需复核；否则重算。"""
    changed = changed_items or set()
    decisions: list[IncrementalDecision] = []
    for raw in rows:
        code = str(raw.get("item_code", "")).strip()
        dept = str(raw.get("dept_code", "")).strip()
        key = (code, dept)
        historic = history.get(code, dept)
        if historic is None:
            decisions.append(IncrementalDecision(code, dept, NEEDS_CLASSIFY, reason="历史无此映射，新增条目"))
        elif key in changed:
            decisions.append(IncrementalDecision(code, dept, NEEDS_RECHECK, reason="本批项目发生变更"))
        elif historic[1] and historic[1] != current_version:
            decisions.append(IncrementalDecision(
                code, dept, NEEDS_RECHECK, reason=f"字典版本由 {historic[1]} 变为 {current_version}"
            ))
        else:
            decisions.append(IncrementalDecision(
                code, dept, SKIPPED_REUSED, category_code=historic[0],
                reason="命中历史映射且口径未变，复用结论",
            ))
    return decisions


def incremental_summary(decisions: list[IncrementalDecision]) -> dict[str, int]:
    """四数字摘要：总行数 / 复用 / 重算 / 需复核。"""
    return {
        "total": len(decisions),
        "reused": sum(1 for d in decisions if d.action == SKIPPED_REUSED),
        "reclassify": sum(1 for d in decisions if d.action == NEEDS_CLASSIFY),
        "recheck": sum(1 for d in decisions if d.action == NEEDS_RECHECK),
    }


__all__ = [
    "NEEDS_CLASSIFY",
    "NEEDS_RECHECK",
    "SKIPPED_REUSED",
    "HistoryIndex",
    "IncrementalDecision",
    "decide_incremental",
    "fetch_history",
    "incremental_summary",
]
