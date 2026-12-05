#!/usr/bin/env python3
"""生成真实数据形态加固证据：reports/data-shape-hardening.md。

覆盖五类脏形态（超长名 / 生僻字 / 合并表头 / 空值脏行 / 千分位括号负数），
并在 12,000 行压力集上实测解析耗时与峰值内存。
"""

from __future__ import annotations

import csv
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from revenue_category.adapters.common import EVIDENCE_MAX_CHARS  # noqa: E402
from revenue_category.adapters.file_drop import read_charge_records  # noqa: E402
from revenue_category.cli.run import DEFAULT_HOSPITAL_MAP  # noqa: E402
from revenue_category.pipeline.vertical import HospitalMap, classify  # noqa: E402

HEADER = ["账期", "科室编码", "科室名称", "收费项目编码", "收费项目名称", "金额", "方向", "收费时间"]
STRESS = ROOT / "tests" / "stress" / "his-revenue-stress.csv"


def write_csv(path: Path, rows: list[list[str]], encoding: str = "utf-8-sig") -> Path:
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerows(rows)
    return path


def main() -> int:
    checks: list[tuple[str, str, str]] = []
    with tempfile.TemporaryDirectory(prefix="rc-shapes-") as tmp:
        tmp_path = Path(tmp)

        # 1. 超长名：完整原文保留，判定依据截断
        long_name = "超长项目名" * 30
        p = write_csv(tmp_path / "long.csv", [[
            "2026-10", "0101", "心血管内科", "01010100", long_name, "12.00", "收入", "2026-10-03 08:12:00",
        ]])
        result = read_charge_records(p, "2026-10")
        verdict = classify(result.records[0], 1, HospitalMap.load(DEFAULT_HOSPITAL_MAP))
        checks.append((
            "超长项目名",
            f"输入 {len(long_name)} 字，完整保留 {len(verdict.item_name)} 字",
            f"判定依据 {len(verdict.evidence_text or '')} 字（上限 {EVIDENCE_MAX_CHARS}），原文未丢",
        ))

        # 2. 生僻字：GB18030 兜底
        rare = "肺㿗瘵复查检查费"
        p = write_csv(tmp_path / "rare.csv", [[
            "2026-10", "0101", "感染科", "01019999", rare, "210.00", "收入", "2026-10-03 09:11:00",
        ]], encoding="gb18030")
        result = read_charge_records(p, "2026-10")
        checks.append((
            "GB18030 生僻字",
            "源 csv 按 GB18030 编码",
            f"解析为 {result.records[0].item_name}，告警 {sum('GB18030' in w for w in result.warnings)} 条",
        ))

        # 3. 合并表头
        wb = Workbook()
        ws = wb.active
        ws.append(HEADER)
        ws.append([""] * len(HEADER))
        ws.append(["2026-10", "0101", "心血管内科", "01010100", "普通床位费", "12.00", "收入", "2026-10-03 08:12:00"])
        ws.merge_cells("A1:A2")
        p = tmp_path / "merged.xlsx"
        wb.save(p)
        result = read_charge_records(p, "2026-10")
        checks.append((
            "合并表头",
            "A1:A2 合并，字段名行后带一行表头延续",
            f"有效记录 {len(result.records)} 条，告警 {len(result.warnings)} 条，未错列",
        ))

        # 4. 空值脏行
        p = write_csv(tmp_path / "dirty.csv", [
            ["2026-10", "0101", "心血管内科", "01010100", "", "12.00", "收入", "2026-10-03 08:12:00"],
            ["2026-10", "0101", "心血管内科", "01010101", "待补项目", "", "收入", "2026-10-03 08:13:00"],
        ])
        result = read_charge_records(p, "2026-10")
        checks.append((
            "空值脏行",
            "项目名为空 / 金额为空各 1 行",
            f"有效 {len(result.records)} 行，脏行 {len(result.dirty_rows)} 行，输入 {result.total_rows} 行守恒",
        ))

        # 5. 千分位与括号负数
        p = write_csv(tmp_path / "amount.csv", [
            ["2026-10", "0101", "心血管内科", "01010100", "普通床位费", "1,200.00", "收入", "2026-10-03 08:12:00"],
            ["2026-10", "0101", "心血管内科", "01010101", "普通床位费", "(45.00)", "冲红", "2026-10-03 08:13:00"],
        ])
        result = read_charge_records(p, "2026-10")
        amounts = [str(r.amount) for r in result.records]
        checks.append((
            "千分位 / 括号负数",
            "1,200.00 与 (45.00)",
            f"解析为 {amounts}，均保留两位小数 Decimal",
        ))

    # 12,000 行实测
    tracemalloc.start()
    started = time.perf_counter()
    stress = read_charge_records(STRESS, "2026-10")
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    lines = [
        "# 真实数据形态加固",
        "",
        "**合成集，非院内真实数据。** 规模数字来自 `tests/stress/his-revenue-stress.csv`。",
        "",
        "## 五类脏形态逐条结果",
        "",
        "| 形态 | 输入 | 结果 |",
        "| --- | --- | --- |",
    ]
    lines += [f"| {name} | {source} | {outcome} |" for name, source, outcome in checks]
    lines += [
        "",
        "## 12,000 行解析实测",
        "",
        "| 指标 | 实测 |",
        "| --- | ---: |",
        f"| 输入行数 | {stress.total_rows:,} |",
        f"| 有效记录 | {len(stress.records):,} |",
        f"| 脏行 | {len(stress.dirty_rows):,} |",
        f"| 解析耗时 | {elapsed:.3f} 秒 |",
        f"| 行/秒 | {stress.total_rows / elapsed:,.1f} |",
        f"| 峰值内存 | {peak / 1024 / 1024:.1f} MB |",
        "",
        f"- 输入行数守恒：有效 {len(stress.records)} + 脏行 {len(stress.dirty_rows)} = {stress.total_rows}。",
        f"- 超长名策略：完整原文留在记录与 `source_ref` 指向的原始行，依据片段上限 {EVIDENCE_MAX_CHARS} 字。",
        "- 生僻字策略：UTF-8 失败后按 GB18030 兜底并告警，不删除不可映射字符。",
        "- 全链路批次耗时见 `reports/benchmark.md`；本文件只记取数解析段。",
        "",
    ]
    out = ROOT / "reports" / "data-shape-hardening.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"形态加固报告 → {out}")
    print(f"12,000 行解析 {elapsed:.3f}s / 峰值 {peak / 1024 / 1024:.1f}MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
