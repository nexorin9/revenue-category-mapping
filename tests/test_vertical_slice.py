"""竖切主路径的回归测试。

覆盖：真实形态导出文件 → 逐条归类 → 带原文依据的结论 → 可核对产物落盘。
判定内核的准确率门槛由金标准夹具（``tests/gold/``，id 3）承担，
本文件只守住「主干能跑通、依据能回指、脏行不丢」三件事。
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from revenue_category.cli.run import run_batch
from revenue_category.dictionary.catalog import CATEGORY_CODES, DICTIONARY_VERSION

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE = PROJECT_ROOT / "tests" / "samples" / "his-revenue-2026-10.xlsx"


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("out")
    return run_batch(period="2026-10", input_path=SAMPLE, out_dir=out_dir)


def test_样例文件存在():
    assert SAMPLE.exists(), f"样例导出文件缺失：{SAMPLE}"


def test_首条归属带原文片段依据(result):
    verdict = result.first_verdict
    assert verdict is not None, "本批至少应产出一条已确认归属"
    assert verdict.state == "confirmed"
    assert verdict.category_code in CATEGORY_CODES
    assert verdict.evidence_text, "已确认结论必须带原文依据片段"
    assert verdict.evidence_span is not None
    start, end = verdict.evidence_span
    assert verdict.item_name[start:end] == verdict.evidence_text, "依据片段必须落在原始项目名内"
    assert verdict.source_ref, "每条结论必须可回指原始行"


def test_清单与金额口径自洽(result):
    stats = result.summary
    assert stats["confirmed_rows"] > 0
    assert stats["ambiguous_rows"] > 0, "样例里带了歧义行，应进歧义桶"
    assert stats["unaccounted_amount"] == Decimal("0.00"), "总额 − 已归入 − 待裁定 应为 0.00"
    assert stats["confirmed_amount"] + stats["ambiguous_amount"] == stats["total_amount"]


def test_产物落盘且manifest字段齐全(result):
    manifest_path = result.out_dir / "manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["period"] == "2026-10"
    assert manifest["dictionary_version"] == DICTIONARY_VERSION
    assert manifest["model_degraded"] is False
    assert manifest["input"]["rows"] > 0
    assert manifest["rows"]["confirmed"] + manifest["rows"]["ambiguous"] == manifest["rows"]["total"]
    assert manifest["first_verdict"]["evidence_text"]
    for name in ("归属明细.csv", "待确认清单.csv", "勾稽报告.md"):
        assert (result.out_dir / name).exists(), f"缺少产物 {name}"


def test_脏行进清单不丢行(result):
    assert result.dirty_rows > 0, "样例里带了空值与错账期行，应登记进脏行清单"
    dirty_csv = result.out_dir / "脏行清单.csv"
    assert dirty_csv.exists()
    assert dirty_csv.read_text(encoding="utf-8-sig").strip()


def test_生僻字不丢(result):
    pending = (result.out_dir / "待确认清单.csv").read_text(encoding="utf-8-sig")
    assert "㿗" in pending, "GB18030 生僻字不得在读取或归一过程中丢失"


def test_冲红负数按负金额入账(result):
    detail = (result.out_dir / "归属明细.csv").read_text(encoding="utf-8-sig")
    assert "-300.00" in detail, "普通负数（冲红行）应解析为负金额"
    assert "-45.00" in detail, "会计括号负数应解析为负金额"
