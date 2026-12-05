"""导出表格（xlsx）样式令牌。

核查型表格是本产品真正的「界面」——财务主管在 Excel 里逐条复核收入费用还原表，
所以列宽、数字对齐、状态底色本身就是可核对性的一部分，不是装饰。

本模块是导出表格样式的唯一来源：**色值、列宽、行高、数字格式、字体一律走令牌**，
业务代码不出现裸色值、裸数字格式。样式对象（``Font`` / ``PatternFill`` / ``Alignment``）
也在这里按令牌生成，避免各导出模块各写一套。

取值与 ``docs/ui-stack.md`` 决策二一致：
表头底 ``#F1F3F4``、正文 ``#202124``、负数字色 ``#B3261E``、
待确认行整行底 ``#FFF4E5``、勾稽不平行整行底 ``#FCE8E6``。
"""

from __future__ import annotations

from typing import Final

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

# --------------------------------------------------------------------------
# 数字格式
# --------------------------------------------------------------------------

#: 金额：千分位 + 两位小数；负数用会计括号（导出表与终端摘要的负数写法不同，见 DESIGN.md）
NUMBER_FORMAT_MONEY: Final[str] = "#,##0.00;(#,##0.00)"
#: 占比
NUMBER_FORMAT_PERCENT: Final[str] = "0.00%"
#: 计数
NUMBER_FORMAT_INT: Final[str] = "#,##0"

# --------------------------------------------------------------------------
# 字体
# --------------------------------------------------------------------------

#: 中文字体（院内机器以 Windows 为主；macOS / Linux 由 Excel 自行替换回落）
FONT_SANS: Final[str] = "Microsoft YaHei"
#: 回落候选（文档记录用，实际写入 Excel 的只有 FONT_SANS）
FONT_SANS_FALLBACKS: Final[tuple[str, ...]] = (
    "PingFang SC",
    "HarmonyOS Sans SC",
    "Source Han Sans SC",
    "Noto Sans CJK SC",
    "SimHei",
)

FONT_SIZE_HEADER: Final[int] = 10
FONT_SIZE_BODY: Final[int] = 10
FONT_SIZE_SMALL: Final[int] = 9

# --------------------------------------------------------------------------
# 颜色（语义四色 + 中性色）
# --------------------------------------------------------------------------

#: 表头底色
COLOR_HEADER_FILL: Final[str] = "FFF1F3F4"
#: 正文文字
COLOR_BODY_TEXT: Final[str] = "FF202124"
#: 次要文字（依据出处、说明、禁用态）
COLOR_MUTED_TEXT: Final[str] = "FF5F6368"
#: 负数（冲红行）字色
COLOR_NEGATIVE_TEXT: Final[str] = "FFB3261E"
#: 待人工确认行整行底色
COLOR_PENDING_FILL: Final[str] = "FFFFF4E5"
#: 勾稽不平行 / 异常行整行底色
COLOR_ALERT_FILL: Final[str] = "FFFCE8E6"
#: 中性块底色（表头、次要区块）
COLOR_NEUTRAL_FILL: Final[str] = "FFF1F3F4"
#: 分隔线（发丝线）
COLOR_BORDER: Final[str] = "FFE3E7EA"

#: 状态底色语义四色：正常 / 待确认 / 异常 / 中性
FILL_NORMAL: Final[str | None] = None
FILL_PENDING: Final[str] = COLOR_PENDING_FILL
FILL_ALERT: Final[str] = COLOR_ALERT_FILL
FILL_NEUTRAL: Final[str] = COLOR_NEUTRAL_FILL

# --------------------------------------------------------------------------
# 尺寸与对齐
# --------------------------------------------------------------------------

#: 表头行高
ROW_HEIGHT_HEADER: Final[int] = 24
#: 表体行高（核查型表格，比常规表格紧）
ROW_HEIGHT_BODY: Final[int] = 18

ALIGN_LEFT: Final[str] = "left"
ALIGN_RIGHT: Final[str] = "right"
ALIGN_CENTER: Final[str] = "center"
VALIGN_TOP: Final[str] = "top"
VALIGN_CENTER: Final[str] = "center"

# --------------------------------------------------------------------------
# 列宽（按列语义键，不按列序；导出模块按表头顺序取用）
# --------------------------------------------------------------------------

#: 通用列宽令牌
COLUMN_WIDTH_NARROW: Final[float] = 12
COLUMN_WIDTH_MEDIUM: Final[float] = 18
COLUMN_WIDTH_WIDE: Final[float] = 26
COLUMN_WIDTH_XWIDE: Final[float] = 34

#: 逐条明细 sheet 的列宽（键 = 列语义）
DETAIL_COLUMN_WIDTHS: Final[dict[str, float]] = {
    "case_id": 18,
    "source_ref": 14,
    "dept_name": 14,
    "item_code": 14,
    "item_name": 26,
    "amount": 14,
    "state": 10,
    "category_name": 12,
    "category_code": 10,
    "match_source": 16,
    "evidence_text": 22,
    "evidence_span": 12,
    "dictionary_version": 18,
}

#: 14 类汇总 sheet 的列宽
SUMMARY_COLUMN_WIDTHS: Final[dict[str, float]] = {
    "category_code": 12,
    "category_name": 16,
    "rows": 10,
    "amount": 16,
    "share": 12,
}

#: 归属歧义 sheet 的列宽
AMBIGUITY_COLUMN_WIDTHS: Final[dict[str, float]] = {
    "case_id": 18,
    "source_ref": 14,
    "item_name": 26,
    "dept_name": 14,
    "amount": 14,
    "candidates": 22,
    "action": 12,
    "category_code": 12,
    "reviewer": 12,
    "reviewed_at": 18,
}

#: 口径反查 sheet 的列宽
LOOKUP_COLUMN_WIDTHS: Final[dict[str, float]] = {
    "item_code": 14,
    "item_name": 26,
    "dept_code": 12,
    "category_name": 14,
    "category_code": 12,
    "evidence_text": 24,
    "dictionary_version": 18,
}


def header_font() -> Font:
    """表头字体：加粗、正文色。"""
    return Font(name=FONT_SANS, size=FONT_SIZE_HEADER, bold=True, color=COLOR_BODY_TEXT)


def body_font(*, color: str = COLOR_BODY_TEXT, bold: bool = False, size: int = FONT_SIZE_BODY) -> Font:
    """表体字体。负数行用 ``COLOR_NEGATIVE_TEXT``，次要说明用 ``COLOR_MUTED_TEXT``。"""
    return Font(name=FONT_SANS, size=size, bold=bold, color=color)


def solid_fill(color: str | None) -> PatternFill:
    """纯色填充。``None`` 表示不铺底色（白底）。"""
    if color is None:
        return PatternFill(fill_type=None)
    return PatternFill(fill_type="solid", start_color=color, end_color=color)


def cell_alignment(horizontal: str = ALIGN_LEFT, *, wrap_text: bool = False) -> Alignment:
    """单元格对齐。金额列一律右对齐（等价于 tabular-nums 的等宽观感）。"""
    return Alignment(
        horizontal=horizontal,
        vertical=VALIGN_CENTER,
        wrap_text=wrap_text,
    )


def bottom_border() -> Border:
    """表头下的发丝分隔线。"""
    side = Side(style="thin", color=COLOR_BORDER)
    return Border(bottom=side)


__all__ = [
    "ALIGN_CENTER",
    "ALIGN_LEFT",
    "ALIGN_RIGHT",
    "AMBIGUITY_COLUMN_WIDTHS",
    "COLOR_ALERT_FILL",
    "COLOR_BODY_TEXT",
    "COLOR_BORDER",
    "COLOR_HEADER_FILL",
    "COLOR_MUTED_TEXT",
    "COLOR_NEGATIVE_TEXT",
    "COLOR_NEUTRAL_FILL",
    "COLOR_PENDING_FILL",
    "COLUMN_WIDTH_MEDIUM",
    "COLUMN_WIDTH_NARROW",
    "COLUMN_WIDTH_WIDE",
    "COLUMN_WIDTH_XWIDE",
    "DETAIL_COLUMN_WIDTHS",
    "FILL_ALERT",
    "FILL_NEUTRAL",
    "FILL_NORMAL",
    "FILL_PENDING",
    "FONT_SANS",
    "FONT_SANS_FALLBACKS",
    "FONT_SIZE_BODY",
    "FONT_SIZE_HEADER",
    "FONT_SIZE_SMALL",
    "LOOKUP_COLUMN_WIDTHS",
    "NUMBER_FORMAT_INT",
    "NUMBER_FORMAT_MONEY",
    "NUMBER_FORMAT_PERCENT",
    "ROW_HEIGHT_BODY",
    "ROW_HEIGHT_HEADER",
    "SUMMARY_COLUMN_WIDTHS",
    "VALIGN_CENTER",
    "VALIGN_TOP",
    "body_font",
    "bottom_border",
    "cell_alignment",
    "header_font",
    "solid_fill",
]
