"""任务 17/44/34 回归：压力集确定性、规模实测、脏形态加固。"""

import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from gen_stress import generate_rows, sha256_file, write_csv  # noqa: E402

from revenue_category.adapters.base import ChargeRecord, parse_amount  # noqa: E402
from revenue_category.judge import benchmark  # noqa: E402


# ---- 压力集（17）----
def test_同种子两次sha256一致(tmp_path):
    rows, _ = generate_rows(1200, seed=42, period="2026-10")
    a = write_csv(rows, tmp_path / "a.csv")
    b = write_csv(rows, tmp_path / "b.csv")
    assert sha256_file(a) == sha256_file(b)


def test_不同种子sha256不同(tmp_path):
    r1, _ = generate_rows(1200, seed=42, period="2026-10")
    r2, _ = generate_rows(1200, seed=43, period="2026-10")
    a = write_csv(r1, tmp_path / "a.csv")
    b = write_csv(r2, tmp_path / "b.csv")
    assert sha256_file(a) != sha256_file(b)


def test_覆盖14类8科室():
    rows, _ = generate_rows(5000, seed=7, period="2026-10")
    cats = {r["_category_hint"] for r in rows}
    depts = {r["科室编码"] for r in rows if r["科室编码"]}
    assert len(cats) == 14
    assert len(depts) == 8


def test_脏行注入约8():
    rows, dirty = generate_rows(12000, seed=20261001, period="2026-10")
    total = sum(dirty.values())
    assert 0.05 <= total / len(rows) <= 0.11
    assert dirty["rare_char"] > 0 and dirty["paren_negative"] > 0


def test_断网降级生成一致(tmp_path, monkeypatch):
    # 生成过程零网络请求：把 socket 换成抛错也不影响输出
    import socket
    def boom(*args, **kwargs):
        raise AssertionError("不应联网")
    monkeypatch.setattr(socket.socket, "connect", boom)
    rows, _ = generate_rows(1000, seed=9, period="2026-10")
    p = write_csv(rows, tmp_path / "offline.csv")
    assert p.exists() and len(rows) == 1000


# ---- 规模实测（44）----
def test_规模实测数字():
    stress = ROOT / "tests" / "stress" / "his-revenue-stress.csv"
    if not stress.exists():
        pytest.skip("压力集未生成")
    out = Path("/tmp") / "bench-test.md"
    r = benchmark.run_benchmark(stress, out_path=out, rows_limit=2000)
    assert r["rows"] == 2000
    assert r["total_seconds"] < 600
    assert r["rows_per_second"] > 0
    assert out.exists()


def test_可复现两次同量级():
    stress = ROOT / "tests" / "stress" / "his-revenue-stress.csv"
    if not stress.exists():
        pytest.skip("压力集未生成")

    # 短批次易受调度抖动影响：每组取 5 次中位数后再比，阈值仍保持 ±20%。
    def median_rate() -> float:
        rates = [
            benchmark.run_benchmark(stress, rows_limit=5000)["rows_per_second"]
            for _ in range(5)
        ]
        return sorted(rates)[len(rates) // 2]

    a = median_rate()
    b = median_rate()
    assert a > 0 and abs(a - b) / a <= 0.20


# ---- 脏形态加固（34）----
def test_超长项目名可构造():
    name = "床位费（" + "超长" * 100 + "）"
    r = ChargeRecord(period="2026-10", item_name=name, amount=Decimal("45.00"))
    assert len(r.item_name) > 120


def test_生僻字原样保留():
    r = ChargeRecord(period="2026-10", item_name="床位费㿗", amount=Decimal("45.00"))
    assert "㿗" in r.item_name


def test_千分位与括号负数():
    assert parse_amount("1,234.56") == Decimal("1234.56")
    assert parse_amount("(45.00)") == Decimal("-45.00")


def test_空值脏行进清单不整批中断():
    rows = [
        {"账期": "2026-10", "收费项目名称": "床位费", "金额": "45.00", "收费项目编码": "B"},
        {"账期": "2026-10", "收费项目名称": "", "金额": "45.00", "收费项目编码": "B"},
        {"账期": "2026-10", "收费项目名称": "诊查费", "金额": "待补", "收费项目编码": "D"},
    ]
    good = 0
    dirty = 0
    for raw in rows:
        try:
            ChargeRecord(period=raw["账期"], item_name=raw["收费项目名称"],
                         amount=parse_amount(raw["金额"]))
            good += 1
        except ValueError:
            dirty += 1
    assert good == 1 and dirty == 2
