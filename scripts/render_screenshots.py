#!/usr/bin/env python3
"""把真实终端回显 .txt 原样渲染成 PNG 证据图。

批处理形态无 GUI，无法截窗口；本脚本不生成任何设计稿或示意图，只把
``docs/screenshots/*.txt`` 中由真实命令采集的内容逐字渲染到等宽字体画布上。
PNG 与 TXT 一一对应，TXT 始终是原始证据。
"""

from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screenshots"

FONT_CANDIDATES = (
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)
BG = (24, 28, 34)
FG = (230, 237, 243)
MUTED = (138, 156, 172)
BAR = (36, 44, 54)
ACCENT = (79, 177, 166)


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def wrap_line(line: str, width: int) -> list[str]:
    if len(line) <= width:
        return [line]
    return textwrap.wrap(line, width=width, break_long_words=True, break_on_hyphens=False) or [""]


def render_one(source: Path, target: Path) -> None:
    raw = source.read_text(encoding="utf-8")
    lines: list[str] = []
    for line in raw.splitlines():
        lines.extend(wrap_line(line.rstrip(), 120))

    font = load_font(15)
    title_font = load_font(14)
    char_w = font.getlength("M")
    line_h = 22
    pad = 22
    bar_h = 44
    width = min(1400, max(760, int(char_w * 124) + pad * 2))
    height = bar_h + pad * 2 + line_h * max(1, len(lines))

    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, bar_h), fill=BAR)
    draw.rectangle((0, bar_h - 2, width, bar_h), fill=ACCENT)
    draw.text((pad, 13), f"真实命令回显转录 · {source.name}", font=title_font, fill=MUTED)

    y = bar_h + pad
    for line in lines:
        draw.text((pad, y), line, font=font, fill=FG)
        y += line_h
    image.save(target)


def main() -> int:
    sources = sorted(SHOTS.glob("*.txt"))
    if not sources:
        print("未找到真实回显 .txt，先运行 scripts/capture_screenshots.py")
        return 1
    for source in sources:
        target = source.with_suffix(".png")
        render_one(source, target)
        print(f"{source.name} → {target.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
