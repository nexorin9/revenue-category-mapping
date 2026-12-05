#!/usr/bin/env python3
"""渲染视觉骨架预览：终端七态 + 导出还原表四 sheet。

这个脚本是**设计自查工具**，不是产品命令：它把
``tokens/`` + ``design/`` 里的版式原样打印 / 落盘，用来回答
「终端上那几行字、Excel 里那四个 sheet，现在长什么样」。

用法：

    python scripts/design_preview.py                      # 打印 + 落一份 xlsx 骨架
    python scripts/design_preview.py --color always       # 强制着色（截图用）
    python scripts/design_preview.py --no-xlsx            # 只看终端版式

产物落在 ``out/design-preview/``，属于运行时产物（发布前清理任务会清掉）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from revenue_category.design.terminal_skeleton import (  # noqa: E402
    render_money_sample,
    render_terminal_skeleton,
)
from revenue_category.design.xlsx_skeleton import (  # noqa: E402
    describe_sheets,
    write_xlsx_skeleton,
)
from revenue_category.tokens.ansi_tokens import ColorDepth, detect_color_depth  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="渲染收入费用归类系统的视觉骨架预览")
    parser.add_argument(
        "--out-dir",
        default="out/design-preview",
        help="xlsx 骨架落盘目录，默认 out/design-preview",
    )
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="着色策略：auto 按终端能力探测，always 强制真彩，never 关闭",
    )
    parser.add_argument("--no-xlsx", action="store_true", help="只渲染终端版式，不落 xlsx")
    args = parser.parse_args()

    if args.color == "always":
        depth = ColorDepth.TRUECOLOR
    elif args.color == "never":
        depth = ColorDepth.NONE
    else:
        depth = detect_color_depth()

    print(render_terminal_skeleton(depth))
    print()
    print(render_money_sample(depth))
    print()

    if not args.no_xlsx:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        xlsx_path = write_xlsx_skeleton(out_dir / "收入费用还原表-骨架样例.xlsx")
        print("导出还原表骨架（四个 sheet）：")
        for title, headers in describe_sheets():
            print(f"  {title}：{len(headers)} 列 · {headers[0]} / {headers[-1]} …")
        print(f"已落盘：{xlsx_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
