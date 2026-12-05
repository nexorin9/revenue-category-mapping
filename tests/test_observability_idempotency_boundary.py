"""任务 32/33/35 回归：可观测性、幂等重放、边界校验。"""

from decimal import Decimal

import pytest

from revenue_category.boundary import (
    BoundaryViolation,
    WritebackCandidate,
    check_no_cross_period,
    check_writeback_admission,
    quantize_money,
    validate_period,
)
from revenue_category.idempotency import (
    BatchExistsError,
    Checkpoint,
    CheckpointStore,
    guard_existing,
    make_batch_key,
    merge_preserving_confirmed,
    resume_pages,
)
from revenue_category.observability.errors import describe, normalize_code
from revenue_category.observability.logger import JsonlLogger, build_run_summary
from revenue_category.state.machine import STATE_CONFIRMED, StateSnapshot


# ---- 可观测性（32）----
def test_错误码表每个码有中文提示():
    from revenue_category.observability.errors import ERRORS
    for code in ERRORS:
        prompt, advice = describe(code)
        assert prompt and advice


def test_模型不可达记E_MODEL_UNREACHABLE():
    log = JsonlLogger("/tmp/obs-test.jsonl")
    event = log.emit("model", "call", error_code="E_MODEL_CONNECT", detail="x")
    assert event.error_code == "E_MODEL_UNREACHABLE"
    assert "确定性路径" in event.user_message()


def test_运行摘要计数():
    log = JsonlLogger("/tmp/obs-test2.jsonl")
    log.emit("adapter", "read", error_code="E_FILE_COLUMNS")
    log.emit("adapter", "read", error_code="E_FILE_COLUMNS")
    summary = build_run_summary(period="2026-10", batch_id="b", dictionary_version="v",
                                input_rows=10, output_rows=8, stage_durations={"read": 5},
                                error_counts=log.error_counts(), model_degraded=False)
    assert summary["error_counts"]["E_FILE_COLUMNS"] == 2
    assert summary["input_rows"] == 10


# ---- 幂等（33）----
def test_批次幂等键确定():
    a = make_batch_key("2026-10", "v1", "fp")
    b = make_batch_key("2026-10", "v1", "fp")
    assert a == b
    assert a != make_batch_key("2026-10", "v2", "fp")


def test_重跑不覆盖已确认():
    recomputed = {"c1": "new", "c2": "new"}
    confirmed = {"c1": "locked"}
    merged = merge_preserving_confirmed(recomputed, confirmed)
    assert merged["c1"] == "locked" and merged["c2"] == "new"


def test_断点续跑不重复取():
    cp = Checkpoint(batch_id="b", fetched_pages=[1, 2])
    assert resume_pages(cp, 5) == [3, 4, 5]
    assert resume_pages(None, 3) == [1, 2, 3]


def test_断点可序列化(tmp_path):
    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(batch_id="b", completed_stages=["analyse"], fetched_pages=[1]))
    loaded = store.load("b")
    assert loaded.completed_stages == ["analyse"]


def test_未force报错点名批次(tmp_path):
    batch = tmp_path / "2026-10"
    batch.mkdir()
    (batch / "x.txt").write_text("x")
    with pytest.raises(BatchExistsError) as exc:
        guard_existing(batch, batch_id="abc123", period="2026-10", force=False)
    assert "abc123" in str(exc.value)
    guard_existing(batch, batch_id="abc123", period="2026-10", force=True)  # 不抛


# ---- 边界（35）----
def test_金额精度RoundHalfUp():
    assert quantize_money("2.345") == Decimal("2.35")
    assert quantize_money(Decimal("2.344")) == Decimal("2.34")


def test_禁止float中转():
    with pytest.raises(BoundaryViolation):
        quantize_money(0.1 + 0.2)


def test_period校验():
    assert validate_period("2026-10") == "2026-10"
    with pytest.raises(BoundaryViolation):
        validate_period("2026-13")


def test_非法迁移被拒_写回准入():
    states = {"c1": StateSnapshot(period="2026-10", case_id="c1", current="ambiguous")}
    cands = [WritebackCandidate("c1", "2026-10", STATE_CONFIRMED, "45.00")]
    admitted, violations = check_writeback_admission(
        cands, period="2026-10", batch_case_ids={"c1"}, states=states
    )
    assert admitted == [] and violations  # ambiguous 不得写回


def test_越权写回_跨期_非本批():
    cands = [
        WritebackCandidate("c1", "2026-11", STATE_CONFIRMED, "1"),  # 跨期
        WritebackCandidate("c2", "2026-10", STATE_CONFIRMED, "1"),  # 非本批
        WritebackCandidate("c3", "2026-10", "pending", "1"),        # 未确认
    ]
    admitted, violations = check_writeback_admission(
        cands, period="2026-10", batch_case_ids={"c1"}
    )
    assert admitted == [] and len(violations) == 3


def test_跨期拒写():
    v = check_no_cross_period([{"source_ref": "r1", "charge_time": "2026-11-02"}], "2026-10")
    assert v and "r1" in v[0]
