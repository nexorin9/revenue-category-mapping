"""终端运行摘要渲染（task 43）：加载 / 空 / 错三态 + 反馈文案。

批处理形态没有 GUI，终端摘要与导出表格就是本产品的界面。财务会计看到的那几行字
决定了他信不信这张表。三态齐备：

- 加载态：长任务输出单行进度（含行号进度），不刷屏、不清屏依赖；
- 空态：本期无流水 / 字典版本不可用时给下一步动作，不打印空表；
- 错态：错误码 + 中文说明 + 影响范围 + 下一步动作；禁 emoji、禁裸 ANSI。

配色与状态标签全部取自 tokens/ansi_tokens.py；xlsx 三态底色取自 tokens/xlsx_tokens.py。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from revenue_category.observability.errors import describe, normalize_code
from revenue_category.tokens import ansi_tokens as TOK


def render_progress(current: int, total: int, *, label: str = "归类中") -> str:
    """加载态单行进度：不刷屏、不清屏依赖。"""
    pct = (current / total * 100) if total else 100.0
    return (
        f"{TOK.colorize(label, TOK.MUTED)} "
        f"{TOK.format_count(current)}/{TOK.format_count(total)} "
        f"({pct:.0f}%)"
    )


def render_empty(reason: str = "本期无流水") -> str:
    """空态：给下一步动作，不打印空表。"""
    if reason == "字典版本不可用":
        action = "下一步：用 doctor 查看可用字典版本，确认口径后重跑"
    else:
        action = "下一步：检查取数区间与视图条件，确认账期后重跑"
    lines = [
        TOK.colorize(f"[空态] {reason}", TOK.WARNING),
        action,
    ]
    return "\n".join(lines)


def render_error(
    error_code: str,
    *,
    affected: str = "",
    detail: str = "",
) -> str:
    """错态：错误码 + 中文说明 + 影响范围 + 下一步动作；无 emoji、无裸转义。"""
    code = normalize_code(error_code)
    prompt, advice = describe(code)
    lines = [
        TOK.colorize(f"[错误] {code}", TOK.DANGER),
        f"  说明：{prompt}" + (f"（{detail}）" if detail else ""),
    ]
    if affected:
        lines.append(f"  影响范围：{affected}")
    lines.append(f"  下一步：{advice}")
    return "\n".join(lines)


def render_summary(stats: dict[str, Any], *, batch_id: str, dictionary_version: str,
                   model_degraded: bool = False) -> str:
    """渲染满数据运行摘要，状态标签走令牌层。"""
    lines: list[str] = []
    lines.append(
        TOK.colorize(f"收入费用归类 · 批次 {stats.get('period', '')}", TOK.PRIMARY, bold=True)
        + f"（口径版本 {dictionary_version}）"
    )
    lines.append(f"  批次号       {batch_id}")
    lines.append(
        f"  {TOK.label_value('读入流水', '')}{TOK.format_count(int(stats.get('total_rows', 0)))} 行"
    )
    confirmed = int(stats.get("confirmed_rows", 0))
    ambiguous = int(stats.get("ambiguous_rows", 0))
    lines.append(
        "  " + TOK.status_tag("confirmed") + " "
        + TOK.money_field(stats.get("confirmed_amount", Decimal("0.00")), 12, paren_negative=False)
        + f" 元 · {TOK.format_count(confirmed)} 行"
    )
    lines.append(
        "  " + TOK.status_tag("pending") + " "
        + TOK.money_field(stats.get("ambiguous_amount", Decimal("0.00")), 12, paren_negative=False)
        + f" 元 · {TOK.format_count(ambiguous)} 行"
    )
    lines.append(
        f"  未归属差额  {TOK.format_money(stats.get('unaccounted_amount', Decimal('0.00')))} 元"
    )
    if model_degraded:
        lines.append("  " + TOK.status_tag("missing") + " 模型不可达，残差已全部进待确认桶，本次不写回")
    return "\n".join(lines)


__all__ = ["render_empty", "render_error", "render_progress", "render_summary"]
