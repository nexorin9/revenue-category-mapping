"""任务 29 回归：xlsx / csv / GB18030 / 合并表头 / 脏行守恒。"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from revenue_category.adapters.base import AdapterSchemaError
from revenue_category.adapters.file_drop import read_charge_records, write_dirty_rows_csv

HEADER = ["账期", "科室编码", "科室名称", "收费项目编码", "收费项目名称", "金额", "方向", "收费时间", "source_ref"]
ROW = ["2026-10", "0101", "心血管内科", "01010100", "普通床位费", "1,200.00", "收入", "2026-10-03 08:12:00", "FILE-00001"]


def write_xlsx(path: Path, header: list[str], rows: list[list[str]], *, merged: str | None = None) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    if merged:
        ws.append([""] * len(header))
    for row in rows:
        ws.append(row)
    if merged:
        ws.merge_cells(merged)
    wb.save(path)
    return path


def test_xlsx正常取数(tmp_path: Path):
    path = write_xlsx(tmp_path / "in.xlsx", HEADER, [ROW])
    result = read_charge_records(path, "2026-10")
    assert result.total_rows == 1
    assert len(result.records) == 1
    record = result.records[0]
    assert record.amount == Decimal("1200.00")
    assert record.source_ref == "FILE-00001"


def test_csv_GB18030生僻字告警(tmp_path: Path):
    import csv

    path = tmp_path / "gbk.csv"
    row = ROW.copy()
    row[4] = "肺㿗瘵复查检查费"
    with path.open("w", encoding="gb18030", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerow(row)
    result = read_charge_records(path, "2026-10")
    assert result.records[0].item_name == "肺㿗瘵复查检查费"
    assert any("GB18030" in warning for warning in result.warnings)


def test_缺列报错点名(tmp_path: Path):
    header = [h for h in HEADER if h != "金额"]
    row = [v for h, v in zip(HEADER, ROW) if h != "金额"]
    path = write_xlsx(tmp_path / "missing.xlsx", header, [row])
    with pytest.raises(AdapterSchemaError) as exc:
        read_charge_records(path, "2026-10")
    assert "金额" in str(exc.value)
    assert "missing.xlsx" in str(exc.value)


def test_合并表头产生告警(tmp_path: Path):
    path = write_xlsx(tmp_path / "merged.xlsx", HEADER, [ROW], merged="A1:A2")
    result = read_charge_records(path, "2026-10")
    assert any("合并表头" in warning for warning in result.warnings)
    assert len(result.records) == 1


def test_脏行进清单且输入行守恒(tmp_path: Path):
    bad_amount = ROW.copy()
    bad_amount[4], bad_amount[5], bad_amount[8] = "待补金额", "待补", "FILE-00002"
    empty_name = ROW.copy()
    empty_name[4], empty_name[8] = "", "FILE-00003"
    wrong_period = ROW.copy()
    wrong_period[0], wrong_period[8] = "2026-11", "FILE-00004"
    blank = [""] * len(HEADER)

    path = write_xlsx(tmp_path / "dirty.xlsx", HEADER, [ROW, bad_amount, empty_name, wrong_period, blank])
    result = read_charge_records(path, "2026-10")
    assert result.total_rows == 5
    assert len(result.records) + len(result.dirty_rows) == result.total_rows
    assert any("待补" in row.raw.get("金额", "") for row in result.dirty_rows)
    assert any("账期不符" in row.reason for row in result.dirty_rows)
    assert any(row.reason == "整行空值" for row in result.dirty_rows)

    dirty_csv = tmp_path / "脏行清单.csv"
    write_dirty_rows_csv(dirty_csv, result.dirty_rows)
    text = dirty_csv.read_text(encoding="utf-8-sig")
    assert "待补" in text and "FILE-00004" in text


def test_金额非数字不打断整批(tmp_path: Path):
    bad = ROW.copy()
    bad[4], bad[5], bad[8] = "待补项目", "待补", "FILE-00002"
    path = write_xlsx(tmp_path / "amount.xlsx", HEADER, [ROW, bad])
    result = read_charge_records(path, "2026-10")
    assert result.total_rows == 2
    assert result.records[0].amount == Decimal("1200.00")
    assert len(result.dirty_rows) == 1
    assert "待补" in result.dirty_rows[0].raw["金额"]
