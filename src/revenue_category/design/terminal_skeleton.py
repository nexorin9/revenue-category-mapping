"""终端运行摘要的**视觉骨架**（灰度）。

这个模块只回答一个问题：**跑完一批之后，终端上那几行字应该长什么样**——
版式、层级、留白、状态标签的位置全部先定下来，后面每个功能任务（尤其是
``cli/render.py`` 的三态打磨）都往这个骨架里填内容，不再各写各的。

规矩：

- **不接业务逻辑**：样例数据写死在模块里，不读文件、不碰归类内核。
- **只用令牌**：颜色、状态标签、对齐、金额格式全部取自
  :mod:`revenue_category.tokens.ansi_tokens`，本模块不出现任何转义序列。
- **七态齐备**：默认 / 强调 / 待确认 / 拒判 / 加载 / 空 / 错，各有一处真实版式。

后续 ``cli/render.py``（收尾任务）会把这里的静态样例换成真实批次数据，
版式与令牌不变。
"""

from __future__ import annotations

from decimal import Decimal

from revenue_category.tokens.ansi_tokens import (
    DANGER,
    MUTED,
    PRIMARY,
    SUCCESS,
    WARNING,
    Align,
    ColorDepth,
    align_text,
    colorize,
    display_width,
    format_count,
    format_money,
    label_value,
    money_field,
    status_tag,
)

#: 样例账期
SAMPLE_PERIOD = "2026-10"
#: 样例口径版本号
SAMPLE_DICTIONARY_VERSION = "b9a59bbe64a2334d"
#: 样例批次号
SAMPLE_BATCH_ID = "6410cc38a07f"

_LABEL_WIDTH = 12
_MONEY_WIDTH = 16


def _amount_block(depth: ColorDepth | None = None) -> list[str]:
    """金额口径块：金额右对齐、负数带括号，是核查型摘要的固定构件。"""
    rows = (
        ("本期收入总额", Decimal("10697.50")),
        ("已归入 14 类", Decimal("6992.50")),
        ("待人工裁定", Decimal("3705.00")),
        ("未归属差额", Decimal("0.00")),
    )
    lines = ["", "  金额口径（元）"]
    for label, amount in rows:
        value = money_field(amount, _MONEY_WIDTH)
        if label == "待人工裁定":
            value = colorize(value, WARNING, depth=depth)
        elif label == "未归属差额":
            value = colorize(value, SUCCESS if amount == 0 else DANGER, depth=depth)
        else:
            value = colorize(value, PRIMARY, depth=depth)
        lines.append("    " + align_text(label, 16, Align.LEFT) + value)
    return lines


def render_summary(depth: ColorDepth | None = None) -> list[str]:
    """满数据态：运行摘要 + 金额口径 + 首条带依据的归属。"""
    lines: list[str] = []
    header = f"收入费用归类 · 批次 {SAMPLE_PERIOD}（口径版本 {SAMPLE_DICTIONARY_VERSION}）"
    lines.append(colorize(header, PRIMARY, bold=True, depth=depth))
    lines.append(label_value("  输入文件", "tests/samples/his-revenue-2026-10.xlsx", label_width=_LABEL_WIDTH))
    lines.append(
        label_value(
            "  读入流水",
            f"{format_count(36)} 行（脏行 {format_count(4)} 行已登记，不静默丢弃）",
            label_width=_LABEL_WIDTH,
        )
    )
    lines.extend(_amount_block(depth))
    lines.append(label_value("  模型降级", "否（本次只走确定性路径，未调用模型）", label_width=_LABEL_WIDTH))

    lines.append("")
    lines.append(colorize("首条归属", PRIMARY, bold=True, depth=depth))
    lines.append(label_value("  case_id", "2026-10-00001", label_width=_LABEL_WIDTH))
    lines.append(label_value("  项目", "普通床位费（心血管内科 / 01010100）", label_width=_LABEL_WIDTH))
    # 唯一主角：归入哪一类 + 凭什么
    lines.append(
        label_value(
            "  归入",
            colorize("床位（BED）", PRIMARY, bold=True, depth=depth),
            label_width=_LABEL_WIDTH,
        )
    )
    lines.append(label_value("  命中方式", "item_code_exact", label_width=_LABEL_WIDTH))
    lines.append(
        label_value(
            "  原文依据",
            "「普通床位费」（项目名第 1-5 字）",
            label_width=_LABEL_WIDTH,
        )
    )
    lines.append(
        label_value(
            "  口径依据",
            colorize(
                "domain/dictionaries/医保结算清单字段规范.md（医保办发〔2021〕34 号）",
                MUTED,
                depth=depth,
            ),
            label_width=_LABEL_WIDTH,
        )
    )
    lines.append(label_value("  可回指", "row:00001", label_width=_LABEL_WIDTH))
    return lines


def render_loading(depth: ColorDepth | None = None) -> list[str]:
    """加载态：单行进度，不刷屏、不清屏。"""
    return [
        colorize("读取流水 12,438 行…", MUTED, dim=True, depth=depth),
        colorize("归类中… 8,214/12,438", MUTED, dim=True, depth=depth),
    ]


def render_empty(depth: ColorDepth | None = None) -> list[str]:
    """空态：说清「空」和「下一步怎么办」，不打一张空白表。"""
    return [
        colorize("本期无可归类流水（0 行）", WARNING, depth=depth),
        colorize(
            "下一步：检查取数区间与视图条件；确认该账期是否已出账；"
            "若账期口径非自然月，先与财务处核对账期定义。",
            MUTED,
            depth=depth,
        ),
    ]


def render_error(depth: ColorDepth | None = None) -> list[str]:
    """错态：错误码 + 中文说明 + 影响范围 + 下一步动作。"""
    return [
        colorize("[错误] E_FILE_COLUMNS 导出文件缺少必需列：收费项目名称、金额", DANGER, depth=depth),
        colorize("  影响范围：36 行全部未处理，0 行进入归类，未产出任何产物文件", MUTED, depth=depth),
        colorize(
            "  下一步：核对导出模板是否与院内 HIS 当前导出版本一致；缺列补齐后重跑本批次。",
            MUTED,
            depth=depth,
        ),
    ]


def render_status_legend(depth: ColorDepth | None = None) -> list[str]:
    """状态标签样例：四种状态一律**文字 + 颜色**，颜色不单独承载含义。"""
    return [
        colorize("状态标签", PRIMARY, bold=True, depth=depth),
        "  " + "  ".join(
            status_tag(state, depth=depth)
            for state in ("confirmed", "ambiguous", "rejected", "missing")
        ),
        colorize("  （状态永远带文字标签，不靠颜色单独表意；不用 emoji 当图标）", MUTED, depth=depth),
    ]


def render_terminal_skeleton(depth: ColorDepth | None = None) -> str:
    """把七态骨架拼成一份完整预览。"""
    blocks: list[tuple[str, list[str]]] = [
        ("满数据（默认 + 强调：唯一主角是「归入哪一类 + 凭什么」）", render_summary(depth)),
        ("加载态", render_loading(depth)),
        ("空态", render_empty(depth)),
        ("错态", render_error(depth)),
        ("状态标签（待确认 / 拒判 / 未取到）", render_status_legend(depth)),
    ]
    lines: list[str] = []
    for index, (title, body) in enumerate(blocks):
        if index:
            lines.append("")
        rule = "─" * max(4, 76 - display_width(title) - 4)
        lines.append(colorize(f"── {title} {rule}", MUTED, depth=depth))
        lines.extend(body)
    return "\n".join(lines)


def render_money_sample(depth: ColorDepth | None = None) -> str:
    """金额格式样例：终端用负号，导出表用会计括号，两边都在文档里写明。"""
    samples = (Decimal("1234.56"), Decimal("-300.00"), Decimal("0.00"))
    terminal = "  ".join(format_money(value) for value in samples)
    paren = "  ".join(format_money(value, paren_negative=True) for value in samples)
    return (
        colorize("终端摘要", MUTED, depth=depth)
        + "  " + terminal
        + "\n"
        + colorize("导出表格", MUTED, depth=depth)
        + "  " + paren
    )


__all__ = [
    "SAMPLE_BATCH_ID",
    "SAMPLE_DICTIONARY_VERSION",
    "SAMPLE_PERIOD",
    "render_empty",
    "render_error",
    "render_loading",
    "render_money_sample",
    "render_status_legend",
    "render_summary",
    "render_terminal_skeleton",
]
