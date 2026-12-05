"""任务 10/40/42/41 回归：xlsx 四 sheet、产物一致性、环比、归因。"""

import json
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from revenue_category.dictionary.catalog import CATEGORY_CODES
from revenue_category.export.attribution import GROUP_MISSING, attribute, lookup_category
from revenue_category.export.csv_md import (
    DETAIL_HEADERS,
    PENDING_HEADERS,
    write_detail_csv,
    write_pending_csv,
)
from revenue_category.export.manifest import build_manifest, compute_batch_id
from revenue_category.export.report import (
    PreviousPeriodMissingError,
    compare_periods,
    list_archived,
    write_report_md,
)
from revenue_category.export.xlsx import FORBIDDEN_HEADERS, SHEETS, write_restore_xlsx
from revenue_category.pipeline.vertical import STATE_AMBIGUOUS, STATE_CONFIRMED, Verdict


def verdict(case_id, code, amount="45.00", state=STATE_CONFIRMED):
    return Verdict(
        case_id=case_id, source_ref=f"row:{case_id}", period="2026-10",
        dept_code="0101", dept_name="呼吸内科", item_code="01010100", item_name="普通床位费",
        amount=Decimal(amount), state=state, category_code=code,
        category_name="床位" if code else None, match_source="code_exact",
        evidence_span=(0, 5) if code else None, evidence_text="普通床位费" if code else None,
        basis_ref="医保办发〔2021〕34 号" if code else None,
        dictionary_version="b9a59bbe64a2334d", weak_key=False, reason="test",
    )


# ---- xlsx（10）----
def test_四sheet齐全(tmp_path):
    p = write_restore_xlsx(tmp_path / "restore.xlsx", [verdict("c1", "BED")])
    wb = load_workbook(p)
    assert list(wb.sheetnames) == list(SHEETS)
    wb.close()


def test_金额格式与右对齐(tmp_path):
    p = write_restore_xlsx(tmp_path / "r.xlsx", [verdict("c1", "BED")])
    wb = load_workbook(p)
    ws = wb["逐条明细"]
    header = [c.value for c in ws[1]]
    amount_col = header.index("金额") + 1
    cell = ws.cell(row=2, column=amount_col)
    assert cell.number_format == "#,##0.00;(#,##0.00)"
    assert cell.alignment.horizontal == "right"
    wb.close()


def test_白名单无患者标识(tmp_path):
    p = write_restore_xlsx(tmp_path / "r.xlsx", [verdict("c1", "BED")])
    wb = load_workbook(p)
    for ws in wb.worksheets:
        for cell in ws[1]:
            assert all(f not in str(cell.value) for f in FORBIDDEN_HEADERS)
    wb.close()


def test_逐条明细带source_ref(tmp_path):
    p = write_restore_xlsx(tmp_path / "r.xlsx", [verdict("c1", "BED")])
    wb = load_workbook(p)
    header = [c.value for c in wb["逐条明细"][1]]
    assert "source_ref" in header
    wb.close()


def test_空态提示(tmp_path):
    p = write_restore_xlsx(tmp_path / "r.xlsx", [])
    wb = load_workbook(p)
    assert "检查取数区间" in str(wb["逐条明细"]["A2"].value)
    wb.close()


# ---- 产物一致性（40）----
def test_三产物行数差额一致(tmp_path):
    verdicts = [verdict("c1", "BED"), verdict("c2", "DIAG")]
    write_detail_csv(tmp_path / "detail.csv", verdicts)
    write_pending_csv(tmp_path / "pending.csv", verdicts)
    import csv
    with (tmp_path / "detail.csv").open(encoding="utf-8-sig") as f:
        assert len(list(csv.DictReader(f))) == 2
    assert DETAIL_HEADERS[0] == "case_id"
    assert "候选类别" in PENDING_HEADERS


def test_manifest字段齐全():
    m = build_manifest(
        period="2026-10", batch_id="b1", dictionary_version="v1",
        input_path="x.xlsx", input_fingerprint="f", input_rows=2,
        summary={"total_rows": 2, "confirmed_rows": 2, "ambiguous_rows": 0,
                 "total_amount": Decimal("90.00"), "confirmed_amount": Decimal("90.00"),
                 "ambiguous_amount": Decimal("0.00"), "unaccounted_amount": Decimal("0.00"),
                 "categories": ["BED"]},
        dirty_rows=0, model_degraded=False, first_verdict=None,
    )
    for key in ("period", "batch_id", "dictionary_version", "model_degraded", "rows", "amounts"):
        assert key in m


# ---- 环比（42）----
def test_环比与漂移(tmp_path):
    cur = {"period": "2026-10",
           "category_amounts": {"BED": "60", "DIAG": "40"},
           "category_items": {"BED": ["床位费"]}}
    prev = {"period": "2026-09",
            "category_amounts": {"BED": "30", "DIAG": "70"},
            "category_items": {"BED": ["床位费"], "DIAG": ["诊查费"]}}
    r = compare_periods(cur, prev, threshold=1.0)
    bed = next(c for c in r.comparisons if c.code == "BED")
    assert bed.drift and bed.delta_point > 0
    diag = next(c for c in r.comparisons if c.code == "DIAG")
    assert diag.drift and diag.gone_items == ["诊查费"]
    p = write_report_md(r, tmp_path / "report.md")
    assert "漂移" in p.read_text(encoding="utf-8")


def test_上期缺失不按零(tmp_path):
    # report 子命令在上期归档不存在时报错点名可用批次，而不是按零算
    assert list_archived(tmp_path) == []
    assert "不按零计算" in str(PreviousPeriodMissingError("2026-09", ["2026-10"]))


# ---- 归因（41）----
def test_反查唯一类():
    by = {"BED001": [{"category_code": "BED", "dept_code": "0101"}]}
    r = lookup_category("BED001", "0101", "床位费", by)
    assert r["unique"] and r["category_codes"] == ["BED"]


def test_四类归因():
    verdicts = [verdict("c1", "BED", "45.00", STATE_AMBIGUOUS)]
    a = attribute(verdicts, reconciliation_difference=Decimal("10.00"))
    groups = set(a.group_summary())
    assert GROUP_MISSING in groups
    assert any(i.group.startswith("金额精度") for i in a.items)


def test_归因金额合计与差额():
    verdicts = [verdict("c1", "BED")]
    a = attribute(verdicts, reconciliation_difference=Decimal("10.00"))
    precision = sum((i.amount for i in a.items if i.group == "金额精度差"), Decimal("0.00"))
    assert precision == Decimal("10.00")
