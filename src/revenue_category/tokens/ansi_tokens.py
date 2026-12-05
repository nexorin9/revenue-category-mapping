"""终端着色与排版令牌。

本产品是批处理作业，交付面只有两处：**终端运行摘要**与**导出表格**。
终端这一侧的视觉规范全部收在本模块里，业务代码只调用这里的函数，
**不得自行拼接 ANSI 转义序列**——转义前缀 ``ESC`` 是全仓唯一定义处。

三条纪律：

1. **令牌先行**：颜色、状态标签、对齐、金额格式都走令牌常量，
   业务代码里不出现裸色值、裸转义、裸列宽。
2. **颜色不单独承载含义**：状态一律同时给文字标签（``[已确认] [待确认] [拒判] [未取到]``），
   终端配色只是辅助（WCAG 1.4.1）；**emoji 不得作图标**。
3. **颜色随终端能力降级**：真彩 → 256 色 → 16 色 → 无色。
   管道重定向、``NO_COLOR``、``TERM=dumb`` 时输出纯文本，不留残留转义。

配色取自 ``docs/ui-stack.md`` 决策二（金融核查语义），与 ``uis/UI_BASELINE.md``
第四节语义四色同源但按本场景覆盖：医疗告警语境里红色一律表示危险，
琥珀表示待人工裁定，绿色表示已闭环。
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Final

#: ANSI 转义前缀。**全仓唯一的转义定义处**（用 ``\\u001b`` 写法，
#: 避免源码里出现裸转义字符，也避免可被 grep 的十六进制字面量）。
ESC: Final[str] = "\u001b"

#: 属性类 SGR（不依赖色深，16 色终端同样有效）
RESET: Final[str] = ESC + "[0m"
BOLD: Final[str] = ESC + "[1m"
DIM: Final[str] = ESC + "[2m"
UNDERLINE: Final[str] = ESC + "[4m"

#: ANSI 序列匹配（宽度计算与去色用）
_ANSI_RE: Final[re.Pattern[str]] = re.compile(re.escape(ESC) + r"\[[0-9;]*m")


class ColorDepth(str, Enum):
    """终端着色能力等级。"""

    NONE = "none"
    ANSI16 = "ansi16"
    ANSI256 = "ansi256"
    TRUECOLOR = "truecolor"


@dataclass(frozen=True)
class ColorToken:
    """一个语义色。

    ``hex`` 是设计真源（对应 ``docs/DESIGN.md`` 色彩表），
    ``ansi16`` 是 16 色终端下的手工回落（自动取色会挑到刺眼的原色，
    所以这里按语义人工指定，例如琥珀回落成亮黄而不是暗黄）。
    """

    key: str
    hex: str
    ansi16: int


#: 主角色：唯一被强调的结论（归入类目 + 依据出处）
PRIMARY: Final[ColorToken] = ColorToken("primary", "#175CD3", 12)
#: 成功 / 已确认 / 勾稽平
SUCCESS: Final[ColorToken] = ColorToken("success", "#2E7D32", 10)
#: 警示 / 待人工裁定 / 临界
WARNING: Final[ColorToken] = ColorToken("warning", "#B26A00", 11)
#: 危险 / 拒判 / 勾稽不平 / 失败
DANGER: Final[ColorToken] = ColorToken("danger", "#B3261E", 9)
#: 中性 / 次要文字 / 依据出处 / 禁用态
MUTED: Final[ColorToken] = ColorToken("muted", "#5F6368", 8)

#: 语义色全集（**不超过 5 个**，见 UI_BASELINE 第四节）
SEMANTIC_COLORS: Final[tuple[ColorToken, ...]] = (PRIMARY, SUCCESS, WARNING, DANGER, MUTED)


@dataclass(frozen=True)
class StatusTag:
    """状态标签：文字 + 语义色。终端与表格共用同一套标签文案。"""

    key: str
    label: str
    color: ColorToken


STATUS_CONFIRMED: Final[StatusTag] = StatusTag("confirmed", "已确认", SUCCESS)
STATUS_PENDING: Final[StatusTag] = StatusTag("pending", "待确认", WARNING)
STATUS_REJECTED: Final[StatusTag] = StatusTag("rejected", "拒判", DANGER)
STATUS_MISSING: Final[StatusTag] = StatusTag("missing", "未取到", MUTED)

#: 归属状态 → 状态标签
STATE_TAGS: Final[dict[str, StatusTag]] = {
    "confirmed": STATUS_CONFIRMED,
    "ambiguous": STATUS_PENDING,
    "pending": STATUS_PENDING,
    "rejected": STATUS_REJECTED,
    "missing": STATUS_MISSING,
}


class Align(str, Enum):
    """水平对齐。"""

    LEFT = "left"
    RIGHT = "right"
    CENTER = "center"


def detect_color_depth(*, force: bool | None = None) -> ColorDepth:
    """探测当前终端的着色能力。

    判定顺序：``NO_COLOR`` → ``TERM=dumb`` → ``FORCE_COLOR`` → 真彩环境变量 →
    ``256color`` → 是否 tty → 无色。
    """
    if force is True:
        return ColorDepth.TRUECOLOR
    if force is False:
        return ColorDepth.NONE
    if os.environ.get("NO_COLOR") is not None:
        return ColorDepth.NONE
    if os.environ.get("TERM", "") == "dumb":
        return ColorDepth.NONE
    if os.environ.get("FORCE_COLOR"):
        return ColorDepth.TRUECOLOR
    colorterm = os.environ.get("COLORTERM", "").lower()
    if colorterm in ("truecolor", "24bit") or os.environ.get("WT_SESSION"):
        return ColorDepth.TRUECOLOR
    if "256color" in os.environ.get("TERM", ""):
        return ColorDepth.ANSI256
    if os.environ.isatty():
        return ColorDepth.ANSI16
    return ColorDepth.NONE


def _rgb(hex_color: str) -> tuple[int, int, int]:
    """十六进制色 → RGB 三元组。"""
    value = hex_color.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"颜色必须是 #RRGGBB 形式：{hex_color!r}")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def _to_ansi256(hex_color: str) -> int:
    """十六进制色 → 256 色终端的最近色号。"""
    r, g, b = _rgb(hex_color)
    if abs(r - g) < 8 and abs(g - b) < 8:
        level = round(((r + g + b) / 3 - 8) / 10)
        level = max(0, min(23, level))
        return 232 + level
    index = 16 + 36 * round(r / 255 * 5) + 6 * round(g / 255 * 5) + round(b / 255 * 5)
    return int(index)


def _fg_code(token: ColorToken, depth: ColorDepth) -> str:
    """语义色 → 前景色 SGR 前缀。"""
    if depth is ColorDepth.TRUECOLOR:
        r, g, b = _rgb(token.hex)
        return f"{ESC}[38;2;{r};{g};{b}m"
    if depth is ColorDepth.ANSI256:
        return f"{ESC}[38;5;{_to_ansi256(token.hex)}m"
    if depth is ColorDepth.ANSI16:
        base = 30 + (token.ansi16 % 8) + (60 if token.ansi16 >= 8 else 0)
        return f"{ESC}[{base}m"
    return ""


def colorize(
    text: str,
    color: ColorToken | None = None,
    *,
    bold: bool = False,
    dim: bool = False,
    underline: bool = False,
    depth: ColorDepth | None = None,
) -> str:
    """给一段文字着色。无色终端下原样返回，不留任何转义残留。"""
    effective = detect_color_depth() if depth is None else depth
    if effective is ColorDepth.NONE:
        return text
    prefixes: list[str] = []
    if bold:
        prefixes.append(BOLD)
    if dim:
        prefixes.append(DIM)
    if underline:
        prefixes.append(UNDERLINE)
    if color is not None:
        prefixes.append(_fg_code(color, effective))
    if not prefixes:
        return text
    return "".join(prefixes) + text + RESET


def status_tag(state: str, *, depth: ColorDepth | None = None) -> str:
    """按归属状态渲染状态标签，如 ``[已确认]``。

    未知状态不猜语义：原样显示状态名并用中性色。
    """
    tag = STATE_TAGS.get(state)
    if tag is not None:
        return colorize(f"[{tag.label}]", tag.color, depth=depth)
    return colorize(f"[{state}]", MUTED, depth=depth)


def strip_ansi(text: str) -> str:
    """去掉 ANSI 转义序列，得到纯文本。"""
    return _ANSI_RE.sub("", text)


def char_width(char: str) -> int:
    """单字符在终端里的显示宽度（东亚全角算 2 列）。"""
    if unicodedata.combining(char):
        return 0
    if char == "\t":
        return 4
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def display_width(text: str) -> int:
    """文本在终端里的显示宽度（**忽略 ANSI 转义**）。

    中文按 2 列算——运行摘要里金额列右对齐必须按显示宽度算，
    否则「已归入14类」这种中英混排会错位。
    """
    return sum(char_width(char) for char in strip_ansi(text))


def align_text(text: str, width: int, align: Align = Align.LEFT) -> str:
    """按显示宽度对齐文本（转义安全）。"""
    current = display_width(text)
    if current >= width:
        return text
    padding = " " * (width - current)
    if align is Align.RIGHT:
        return padding + text
    if align is Align.CENTER:
        left = (width - current) // 2
        return " " * left + text + " " * (width - current - left)
    return text + padding


def pad_left(text: str, width: int) -> str:
    """右对齐（用于金额列）。"""
    return align_text(text, width, Align.RIGHT)


def format_money(amount: Decimal | int | str, *, paren_negative: bool = False) -> str:
    """金额格式：千分位 + 两位小数；负数默认带负号。

    ``paren_negative=True`` 时用会计括号（导出表里的写法），
    终端摘要用负号，两边都在文档里写明，不混用。
    """
    value = Decimal(str(amount)).quantize(Decimal("0.01"))
    negative = value < 0
    text = f"{abs(value):,.2f}"
    if not negative:
        return text
    return f"({text})" if paren_negative else f"-{text}"


def format_count(count: int) -> str:
    """计数格式：千分位（行数、条数）。"""
    return f"{count:,}"


def money_field(amount: Decimal | int | str, width: int, *, paren_negative: bool = False) -> str:
    """金额 + 右对齐到指定显示宽度。"""
    return pad_left(format_money(amount, paren_negative=paren_negative), width)


def label_value(label: str, value: str, *, label_width: int = 12) -> str:
    """「标签 值」一行的终端排版：标签占固定宽度，值顶格。"""
    return f"{align_text(label, label_width, Align.LEFT)}{value}"


__all__ = [
    "BOLD",
    "DANGER",
    "DIM",
    "ESC",
    "MUTED",
    "PRIMARY",
    "RESET",
    "SEMANTIC_COLORS",
    "STATUS_CONFIRMED",
    "STATUS_MISSING",
    "STATUS_PENDING",
    "STATUS_REJECTED",
    "SUCCESS",
    "STATE_TAGS",
    "UNDERLINE",
    "WARNING",
    "Align",
    "ColorDepth",
    "ColorToken",
    "StatusTag",
    "align_text",
    "char_width",
    "colorize",
    "detect_color_depth",
    "display_width",
    "format_count",
    "format_money",
    "label_value",
    "money_field",
    "pad_left",
    "status_tag",
    "strip_ansi",
]
