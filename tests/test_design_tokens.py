"""令牌层与视觉骨架的回归测试。

守住三条纪律：

1. **令牌先行**：业务代码里不出现裸 ANSI 转义、裸色值。
2. **颜色不单独承载含义**：状态永远带文字标签，禁用 emoji 当图标。
3. **骨架可渲染**：终端七态与还原表四 sheet 都能真实渲染出来，样式取自令牌。
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from revenue_category.design.terminal_skeleton import (
    render_empty,
    render_error,
    render_loading,
    render_money_sample,
    render_status_legend,
    render_summary,
    render_terminal_skeleton,
)
from revenue_category.design.xlsx_skeleton import (
    describe_sheets,
    write_xlsx_skeleton,
)
from revenue_category.tokens import ansi_tokens, xlsx_tokens
from revenue_category.tokens.ansi_tokens import (
    Align,
    ColorDepth,
    align_text,
    colorize,
    display_width,
    format_money,
    status_tag,
    strip_ansi,
)

PACKAGE_ROOT = Path(__file__).resolve().parent.parent / "src" / "revenue_category"
SRC_ROOT = PACKAGE_ROOT.parent

#: 十六进制形式的转义字面量（源码里不得出现）
RAW_ESCAPE_PATTERN = re.compile(r"\\x1b|\\033|\\e\[", re.IGNORECASE)
#: emoji / 装饰性符号区段（箭头 U+2190–U+21FF 不算，散文里可以正常用）
EMOJI_RANGES: tuple[tuple[int, int], ...] = (
    (0x2600, 0x27BF),   # 杂项符号与装饰符
    (0x2B00, 0x2BFF),   # 补充箭头等符号
    (0x1F000, 0x1FAFF), # 绝大多数 emoji 字面
)
EMOJI_PATTERN = re.compile(
    "[" + "".join(f"{chr(low)}-{chr(high)}" for low, high in EMOJI_RANGES) + chr(0xFE0F) + "]"
)


def _python_sources() -> list[Path]:
    return sorted(SRC_ROOT.rglob("*.py"))


def test_tokens_modules_expose_expected_surface() -> None:
    assert ansi_tokens.ESC == "\u001b"
    assert ansi_tokens.status_tag("confirmed", depth=ColorDepth.NONE) == "[已确认]"
    assert xlsx_tokens.NUMBER_FORMAT_MONEY == "#,##0.00;(#,##0.00)"
    assert len(ansi_tokens.SEMANTIC_COLORS) <= 5


def test_no_raw_escape_outside_token_layer() -> None:
    """转义前缀只在令牌层定义，业务代码不得自行拼接。"""
    for path in _python_sources():
        text = path.read_text(encoding="utf-8")
        if path == PACKAGE_ROOT / "tokens" / "ansi_tokens.py":
            continue
        assert chr(27) not in text, f"{path} 出现裸 ANSI 转义字符"
        assert not RAW_ESCAPE_PATTERN.search(text), f"{path} 出现裸转义字面量"


def test_no_emoji_used_as_icon() -> None:
    for path in _python_sources():
        assert not EMOJI_PATTERN.search(path.read_text(encoding="utf-8")), f"{path} 出现 emoji 符号"


def test_display_width_counts_cjk_as_two_columns() -> None:
    assert display_width("床位") == 4
    assert display_width("BED") == 3
    assert display_width(colorize("床位", ansi_tokens.PRIMARY, depth=ColorDepth.TRUECOLOR)) == 4


def test_align_text_right_aligns_by_display_width() -> None:
    padded = align_text("1,234.56", 14, Align.RIGHT)
    assert padded.endswith("1,234.56")
    assert display_width(padded) == 14
    assert align_text("床位", 8, Align.LEFT).startswith("床位")
    assert display_width(align_text("床位", 8, Align.LEFT)) == 8


def test_format_money_keeps_two_decimals_and_thousand_separator() -> None:
    assert format_money(Decimal("1234.5")) == "1,234.50"
    assert format_money(Decimal("-300")) == "-300.00"
    assert format_money(Decimal("-300"), paren_negative=True) == "(300.00)"


def test_colorize_is_plain_when_terminal_has_no_color() -> None:
    assert colorize("床位", ansi_tokens.PRIMARY, depth=ColorDepth.NONE) == "床位"
    assert strip_ansi(colorize("床位", ansi_tokens.DANGER, depth=ColorDepth.TRUECOLOR)) == "床位"


def test_status_tags_carry_text_label() -> None:
    """颜色不单独承载含义：四个状态都有文字标签。"""
    assert status_tag("confirmed", depth=ColorDepth.NONE) == "[已确认]"
    assert status_tag("ambiguous", depth=ColorDepth.NONE) == "[待确认]"
    assert status_tag("rejected", depth=ColorDepth.NONE) == "[拒判]"
    assert status_tag("missing", depth=ColorDepth.NONE) == "[未取到]"


def test_terminal_skeleton_covers_seven_states() -> None:
    """默认 / 强调 / 待确认 / 拒判 / 加载 / 空 / 错，七态各有一处版式。"""
    skeleton = render_terminal_skeleton(ColorDepth.NONE)
    assert "收入费用归类" in skeleton
    assert "床位（BED）" in skeleton
    assert "[已确认]" in skeleton and "[待确认]" in skeleton
    assert "[拒判]" in skeleton and "[未取到]" in skeleton
    assert "读取流水 12,438 行" in render_loading(ColorDepth.NONE)[0]
    assert "下一步" in "\n".join(render_empty(ColorDepth.NONE))
    error_block = "\n".join(render_error(ColorDepth.NONE))
    assert "E_FILE_COLUMNS" in error_block
    assert "影响范围" in error_block and "下一步" in error_block
    assert "状态标签" in "\n".join(render_status_legend(ColorDepth.NONE))
    assert "10,697.50" in "\n".join(render_summary(ColorDepth.NONE))


def test_terminal_skeleton_has_no_emoji_and_no_raw_escape() -> None:
    skeleton = render_terminal_skeleton(ColorDepth.NONE)
    assert not EMOJI_PATTERN.search(skeleton)
    assert chr(27) not in skeleton


def test_money_sample_shows_both_negative_conventions() -> None:
    sample = render_money_sample(ColorDepth.NONE)
    assert "-300.00" in sample
    assert "(300.00)" in sample


def test_xlsx_skeleton_has_four_sheets_with_expected_headers() -> None:
    sheets = describe_sheets()
    assert [title for title, _ in sheets] == ["14 类汇总", "逐条明细", "归属歧义", "口径反查"]
    detail_headers = dict(sheets)["逐条明细"]
    assert "原文依据" in detail_headers
    assert "依据字符区间" in detail_headers
    assert "口径版本号" in detail_headers


def test_xlsx_skeleton_styles_come_from_tokens(tmp_path) -> None:
    path = write_xlsx_skeleton(tmp_path / "骨架样例.xlsx")
    workbook = load_workbook(path)

    summary = workbook["14 类汇总"]
    assert summary["A1"].fill.start_color.rgb == xlsx_tokens.COLOR_HEADER_FILL
    assert summary["A1"].font.bold is True
    # 金额列右对齐 + 数字格式走令牌
    assert summary["D2"].alignment.horizontal == xlsx_tokens.ALIGN_RIGHT
    assert summary["D2"].number_format == xlsx_tokens.NUMBER_FORMAT_MONEY
    # 占比列走百分比格式
    assert summary["E2"].number_format == xlsx_tokens.NUMBER_FORMAT_PERCENT
    # 末行是「未归属差额」，演示勾稽不平的异常态底色
    assert summary.cell(row=len(summary["A"]) , column=1).value == "未归属差额"
    assert summary.cell(row=len(summary["A"]), column=1).fill.start_color.rgb == xlsx_tokens.COLOR_ALERT_FILL

    detail = workbook["逐条明细"]
    assert detail.freeze_panes == "B2"
    # 负数（冲红行）字色走令牌
    negative_cell = detail["F4"]
    assert negative_cell.value == Decimal("-300.00")
    assert negative_cell.font.color.rgb == xlsx_tokens.COLOR_NEGATIVE_TEXT

    ambiguity = workbook["归属歧义"]
    assert ambiguity["A2"].fill.start_color.rgb == xlsx_tokens.COLOR_PENDING_FILL


def test_xlsx_skeleton_contains_no_patient_identifiers() -> None:
    path = write_xlsx_skeleton(Path("out/design-preview/_test-骨架.xlsx"))
    workbook = load_workbook(path)
    forbidden = ("姓名", "住院号", "证件号", "身份证", "患者姓名")
    for sheet in workbook.worksheets:
        for cell in sheet[1]:
            assert not any(word in str(cell.value) for word in forbidden)
    path.unlink()
