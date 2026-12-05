#!/usr/bin/env python3
"""采集真实运行证据到 docs/screenshots/（task 14）。

批处理形态没有 GUI，真实截图 = 真实命令的终端回显（.txt）。每张文件对应一条实际
执行的命令，文件名写入 MANIFEST.md 记录命令与采集时间。**禁止**用设计稿 / 示意图
冒充实测；本脚本只运行真实命令、抓真实产物片段，不生成假图。
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screenshots"
SRC = ROOT / "src"
SAMPLE = ROOT / "tests" / "samples" / "his-revenue-2026-10.xlsx"
OUT = ROOT / "out" / "2026-10"


def run(argv: list[str]) -> str:
    env = {"PYTHONPATH": str(SRC)}
    import os
    full_env = dict(os.environ)
    full_env.update(env)
    result = subprocess.run(argv, cwd=ROOT, env=full_env, capture_output=True, text=True)
    return (result.stdout + result.stderr).rstrip() + "\n"


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    commands: list[tuple[str, list[str], str]] = []

    # 1. 满数据 run 摘要
    cmd_run = [sys.executable, "-m", "revenue_category", "run", "--period", "2026-10",
               "--input", str(SAMPLE)]
    out = run(cmd_run)
    (SHOTS / "cli-run-summary.txt").write_text(out, encoding="utf-8")
    commands.append(("cli-run-summary.txt", cmd_run, "满数据跑批终端摘要"))

    # 2. 加载态：直接调用渲染函数（真实代码路径），含行号进度
    load_out = run([sys.executable, "-c",
                    "from revenue_category.cli.render import render_progress;"
                    "from revenue_category.tokens.ansi_tokens import strip_ansi;"
                    "print(strip_ansi(render_progress(8214, 12438)))"])
    (SHOTS / "cli-progress.txt").write_text(load_out, encoding="utf-8")
    commands.append(("cli-progress.txt", ["(render_progress 8214/12438)"], "加载态单行进度"))

    # 3. 空态 + 错态
    state_out = run([sys.executable, "-c",
                     "from revenue_category.cli.render import render_empty, render_error;"
                     "from revenue_category.tokens.ansi_tokens import strip_ansi;"
                     "print(strip_ansi(render_empty('本期无流水')));"
                     "print('---');"
                     "print(strip_ansi(render_error('E_FILE_COLUMNS', affected='row:0012', detail='缺列 金额')))"])
    (SHOTS / "cli-empty-and-error.txt").write_text(state_out, encoding="utf-8")
    commands.append(("cli-empty-and-error.txt", ["(render_empty + render_error)"], "空态与错态文案"))

    # 4. doctor（真实自检输出）
    doc_out = run([sys.executable, "-m", "revenue_category", "doctor"])
    (SHOTS / "cli-doctor.txt").write_text(doc_out, encoding="utf-8")
    commands.append(("cli-doctor.txt", [sys.executable, "-m", "revenue_category", "doctor"], "自检输出"))

    # 5. 导出片段：真实产物（勾稽报告 + 待确认清单前几行）
    frag: list[str] = ["# 真实导出产物片段（非设计稿）", ""]
    recon = OUT / "勾稽报告.md"
    if recon.exists():
        frag.append("## 勾稽报告.md（前 12 行）")
        frag.extend(recon.read_text(encoding="utf-8").splitlines()[:12])
        frag.append("")
    pending = OUT / "待确认清单.csv"
    if pending.exists():
        frag.append("## 待确认清单.csv（表头 + 前 6 行）")
        frag.extend(pending.read_text(encoding="utf-8-sig").splitlines()[:7])
    (SHOTS / "ambiguity-and-reconciliation.txt").write_text("\n".join(frag) + "\n", encoding="utf-8")
    commands.append(("ambiguity-and-reconciliation.txt", ["cat out/2026-10/勾稽报告.md + 待确认清单.csv"], "导出产物片段"))

    # 6. xlsx 真实 sheet 结构（用 openpyxl 读真实产物）
    xlsx_frag = ["# 收入费用还原表.xlsx 真实结构（openpyxl 读取真实产物）", ""]
    xlsx = OUT / "收入费用还原表.xlsx"
    if xlsx.exists():
        from openpyxl import load_workbook
        wb = load_workbook(xlsx)
        for name in wb.sheetnames:
            ws = wb[name]
            xlsx_frag.append(f"## sheet: {name} ({ws.max_row} 行 × {ws.max_column} 列)")
            for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 4), values_only=True):
                xlsx_frag.append(" | ".join(str(v) if v is not None else "" for v in row))
            xlsx_frag.append("")
        wb.close()
    (SHOTS / "xlsx-restore-table.txt").write_text("\n".join(xlsx_frag) + "\n", encoding="utf-8")
    commands.append(("xlsx-restore-table.txt", ["openpyxl 读 out/2026-10/收入费用还原表.xlsx"], "四 sheet 真实结构"))

    # MANIFEST：每张图对应的真实命令
    lines = ["# 实测截图清单（真实运行产物，非设计稿）", "",
             f"采集时间：{datetime.now().astimezone().isoformat(timespec='seconds')}", "",
             "| 文件 | 对应命令 / 来源 | 内容 |", "| --- | --- | --- |"]
    for filename, cmd, desc in commands:
        cmd_text = " ".join(str(x) for x in cmd).replace("|", "\\|")
        lines.append(f"| `{filename}` | `{cmd_text}` | {desc} |")
    lines.append("")
    lines.append("> 批处理形态无 GUI，实测截图即真实终端回显与真实产物片段（.txt）。"
                 "每张文件都由上方命令实际执行采集，无设计稿、无示意图。")
    (SHOTS / "MANIFEST.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"采集 {len(commands)} 份真实证据 → {SHOTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
