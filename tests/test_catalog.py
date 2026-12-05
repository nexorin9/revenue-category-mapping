"""任务 18 回归：14 类闭集、别名零冲突、basis_ref 三要素、对照表 basis_label。"""

import csv
from pathlib import Path

from revenue_category.dictionary.catalog import (
    CATEGORIES,
    CATEGORY_CODES,
    OFFICIAL_BASIS,
)
from revenue_category.dictionary.catalog_meta import (
    alias_conflicts,
    all_category_meta,
    category_meta,
)


def test_14类闭集不多不少():
    assert len(CATEGORY_CODES) == 14
    assert len(set(CATEGORY_CODES)) == 14
    assert set(CATEGORY_CODES) == {
        "BED", "DIAG", "EXAM", "LAB", "TREAT", "SURG", "NURS",
        "MATL", "WMD", "HMD", "CPM", "GEN", "REG", "OTH",
    }


def test_别名零冲突():
    assert alias_conflicts() == {}


def test_每类basis_ref非空且三要素齐全():
    for meta in all_category_meta():
        assert meta["basis_ref"]
        assert meta["basis_file"]
        assert "医保办发" in meta["basis_document_no"]
        assert meta["basis_clause"]
        assert meta["effective_from"] == "2021-09-06"


def test_category_meta官方类名一致():
    by_code = {c.code: c.name for c in CATEGORIES}
    for code in CATEGORY_CODES:
        assert category_meta(code)["name"] == by_code[code]


def test_对照表每行basis_label非空():
    path = Path(__file__).resolve().parents[1] / "src" / "revenue_category" / "dictionary" / "hospital_map.csv"
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows
    for row in rows:
        assert row.get("basis_label")
        assert "院内维护口径" in row["basis_label"]
        assert row["category_code"] in CATEGORY_CODES


def test_OFFICIAL_BASIS含文号():
    assert "医保办发〔2021〕34 号" in OFFICIAL_BASIS
