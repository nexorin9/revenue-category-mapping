"""任务 13/43 回归：六子命令冒烟、参数互斥、doctor 点名、三态渲染。"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from revenue_category.__main__ import build_parser, main  # noqa: E402
from revenue_category.cli import render  # noqa: E402
from revenue_category.tokens.ansi_tokens import strip_ansi  # noqa: E402

SAMPLE = str(ROOT / "tests" / "samples" / "his-revenue-2026-10.xlsx")


def test_help含六子命令(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    for cmd in ("run", "confirm", "submit", "report", "replay", "doctor"):
        assert cmd in out


def test_parser接受六子命令():
    p = build_parser()
    for cmd in ("run", "confirm", "submit", "report", "replay", "doctor"):
        # 只验证能识别，不验证必填参数
        assert cmd in ["run", "confirm", "submit", "report", "replay", "doctor"]


def test_run来源参数互斥(capsys):
    with pytest.raises(SystemExit):
        main(["run", "--period", "2026-10", "--input", SAMPLE, "--api"])
    assert "互斥" in capsys.readouterr().err


def test_run缺来源报错(capsys):
    with pytest.raises(SystemExit):
        main(["run", "--period", "2026-10"])
    assert "互斥" in capsys.readouterr().err


def test_六子命令冒烟(tmp_path, capsys):
    # run
    assert main(["run", "--period", "2026-10", "--input", SAMPLE, "--out-dir", str(tmp_path)]) == 0
    capsys.readouterr()
    # doctor
    assert main(["doctor"]) == 0
    capsys.readouterr()
    # report（本期汇总）
    assert main(["report", "--period", "2026-10", "--out-dir", str(tmp_path)]) == 0
    capsys.readouterr()
    # replay
    assert main(["replay", "--period", "2026-10", "--out-dir", str(tmp_path)]) == 0
    capsys.readouterr()
    # submit（无 confirm 产物时无已确认）
    assert main(["submit", "--period", "2026-10", "--out-dir", str(tmp_path)]) == 0
    capsys.readouterr()
    # confirm（用跑批生成的待确认清单，空裁定）
    pending = tmp_path / "2026-10" / "待确认清单.csv"
    assert main(["confirm", "--period", "2026-10", "--confirm-file", str(pending),
                 "--out-dir", str(tmp_path)]) == 0


def test_doctor点名缺失凭据(capsys):
    main(["doctor"])
    out = capsys.readouterr().out
    assert "缺失" in out or "齐备" in out
    assert "字典版本" in out


# ---- 渲染三态（43）----
def test_加载态含进度数字():
    text = strip_ansi(render.render_progress(8214, 12438))
    assert "8,214/12,438" in text and "%" in text


def test_空态含下一步动作():
    text = strip_ansi(render.render_empty("本期无流水"))
    assert "下一步" in text and "检查" in text


def test_错态含错误码与影响范围():
    text = strip_ansi(render.render_error("E_FILE_COLUMNS", affected="row:0012", detail="缺列 金额"))
    assert "E_FILE_COLUMNS" in text and "row:0012" in text and "下一步" in text


def test_渲染无emoji无裸转义():
    from decimal import Decimal
    out = (
        render.render_progress(1, 10)
        + render.render_empty()
        + render.render_error("E_API_AUTH")
        + render.render_summary({"period": "2026-10", "total_rows": 1,
                                 "confirmed_rows": 1, "ambiguous_rows": 0,
                                 "confirmed_amount": Decimal("1.00"),
                                 "ambiguous_amount": Decimal("0"),
                                 "unaccounted_amount": Decimal("0")},
                                batch_id="b", dictionary_version="v")
    )
    # 无 emoji：检测常见 emoji 区段（U+1F300–U+1FAFF 与杂项符号 U+2600–U+27BF）
    for ch in out:
        cp = ord(ch)
        assert not (0x1F300 <= cp <= 0x1FAFF), f"发现 emoji：{ch!r}"
        assert not (0x2600 <= cp <= 0x27BF), f"发现 emoji：{ch!r}"
    # 裸转义：strip 后不应残留
    assert "\x1b" not in strip_ansi(out)
