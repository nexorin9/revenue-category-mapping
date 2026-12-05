"""任务 34 回归：五类脏形态逐条给出预期结果，整批不中断。"""

from __future__ import annotations

import time
import tracemalloc
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook

from revenue_category.adapters.common import EVIDENCE_MAX_CHARS
from revenue_category.adapters.file_drop import read_charge_records
from revenue_category.cli.run import DEFAULT_HOSPITAL_MAP
from revenue_category.pipeline.vertical import HospitalMap, classify

ROOT = Path(__file__).resolve().parents[1]
STRESS = ROOT / "tests" / "stress" / "his-revenue-stress.csv"
HEADER = ["账期", "科室编码", "科室名称", "收费项目编码", "收费项目名称", "金额", "方向", "收费时间"]


def write_csv(path: Path, rows: list[list[str]], *, encoding: str = "utf-8-sig") -> Path:
    import csv

    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerows(rows)
    return path


def test_超长名完整保留且依据片段截断(tmp_path: Path):
    long_name = "超长项目名" * 30
    path = write_csv(
        tmp_path / "long_name.csv",
        [["2026-10", "0101", "心血管内科", "01010100", long_name, "12.00", "收入", "2026-10-03 08:12:00"]],
    )
    result = read_charge_records(path, "2026-10")
    record = result.records[0]
    assert record.item_name == long_name
    assert any("超长" in warning for warning in result.warnings)

    hm = HospitalMap.load(DEFAULT_HOSPITAL_MAP)
    verdict = classify(record, 1, hm)
    assert verdict.state == "confirmed"
    assert len(verdict.item_name) > EVIDENCE_MAX_CHARS
    assert verdict.evidence_text and len(verdict.evidence_text) <= EVIDENCE_MAX_CHARS
    assert record.item_name.startswith(verdict.evidence_text)


def test_GB18030生僻字原样保留(tmp_path: Path):
    name = "肺㿗瘵复查检查费"
    path = write_csv(
        tmp_path / "rare.csv",
        [["2026-10", "0101", "心血管内科", "01019999", name, "210.00", "收入", "2026-10-03 08:12:00"]],
        encoding="gb18030",
    )
    result = read_charge_records(path, "2026-10")
    assert result.records[0].item_name == name
    assert any("GB18030" in warning for warning in result.warnings)


def test_合并表头告警但不整批失败(tmp_path: Path):
    wb = Workbook()
    ws = wb.active
    ws.append(HEADER)
    ws.append([""] * len(HEADER))
    ws.append(["2026-10", "0101", "心血管内科", "01010100", "普通床位费", "12.00", "收入", "2026-10-03 08:12:00"])
    ws.merge_cells("A1:A2")
    path = tmp_path / "merged.xlsx"
    wb.save(path)
    result = read_charge_records(path, "2026-10")
    assert any("合并表头" in warning for warning in result.warnings)
    assert len(result.records) == 1


def test_空值与千分位括号负数逐条处理(tmp_path: Path):
    rows = [
        ["2026-10", "0101", "心血管内科", "01010100", "普通床位费", "1,200.00", "收入", "2026-10-03 08:12:00"],
        ["2026-10", "0101", "心血管内科", "01010101", "普通床位费", "(45.00)", "冲红", "2026-10-03 08:13:00"],
        ["2026-10", "0101", "心血管内科", "01010102", "", "12.00", "收入", "2026-10-03 08:14:00"],
        ["2026-10", "0101", "心血管内科", "01010103", "待补项目", "待补", "收入", "2026-10-03 08:15:00"],
    ]
    path = write_csv(tmp_path / "mixed.csv", rows)
    result = read_charge_records(path, "2026-10")
    assert result.total_rows == 4
    assert len(result.records) == 2
    assert len(result.dirty_rows) == 2
    assert [str(r.amount) for r in result.records] == ["1200.00", "-45.00"]
    assert result.records[1].amount == Decimal("-45.00")


def test_12000行解析规模与内存():
    assert STRESS.exists(), "压力集缺失，请先运行 scripts/gen_stress.py"
    tracemalloc.start()
    started = time.perf_counter()
    result = read_charge_records(STRESS, "2026-10")
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert result.total_rows == 12000
    assert len(result.records) + len(result.dirty_rows) == result.total_rows
    assert elapsed < 60, f"1.2 万行解析耗时过长：{elapsed:.3f}s"
    assert peak < 300 * 1024 * 1024, f"1.2 万行解析峰值内存过高：{peak / 1024 / 1024:.1f}MB"
