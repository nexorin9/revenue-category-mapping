"""任务 11/36/37 回归：状态机、确认解析、审计快照。"""

import csv
from pathlib import Path

import pytest

from revenue_category.state.audit import (
    AuditStore,
    BatchSnapshot,
    EvidenceEntry,
    SnapshotIncompleteError,
)
from revenue_category.state.confirmation import ConfirmationResult, parse_confirmation_csv
from revenue_category.state.machine import (
    STATE_AMBIGUOUS,
    STATE_CONFIRMED,
    STATE_REJECTED,
    STATE_WRITTEN_BACK,
    IllegalTransitionError,
    StateSnapshot,
    StateStore,
    can_transition,
)


# ---- 状态机（11）----
def test_合法迁移序列():
    s = StateSnapshot(period="2026-10", case_id="c1")
    assert s.current == "pending"
    s.transition(STATE_AMBIGUOUS, actor="sys", reason="多候选")
    s.transition(STATE_CONFIRMED, actor="财务主管", reason="裁定归 BED")
    s.transition(STATE_WRITTEN_BACK, actor="submit", reason="写回成功")
    assert s.current == STATE_WRITTEN_BACK


def test_ambiguous直接written_back被拒():
    s = StateSnapshot(period="2026-10", case_id="c1", current=STATE_AMBIGUOUS)
    with pytest.raises(IllegalTransitionError) as exc:
        s.transition(STATE_WRITTEN_BACK, actor="x", reason="y")
    assert "ambiguous" in str(exc.value) and "written_back" in str(exc.value)


def test_终态重复推进被拒():
    s = StateSnapshot(period="2026-10", case_id="c1", current=STATE_REJECTED)
    with pytest.raises(IllegalTransitionError):
        s.transition(STATE_CONFIRMED, actor="x", reason="y")


def test_快照可读回(tmp_path):
    store = StateStore(tmp_path)
    s = StateSnapshot(period="2026-10", case_id="c1")
    s.transition(STATE_CONFIRMED, actor="sys", reason="唯一命中")
    s.category_code = "BED"
    path = store.save(s)
    assert path.exists()
    loaded = store.load("2026-10", "c1")
    assert loaded.current == STATE_CONFIRMED
    assert loaded.category_code == "BED"
    assert len(loaded.history) == 1


def test_can_transition():
    assert can_transition("pending", STATE_CONFIRMED)
    assert not can_transition("ambiguous", STATE_WRITTEN_BACK)


# ---- 确认解析（36）----
def _write_confirm(path, rows):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["case_id", "action", "category_code", "reviewer", "reviewed_at"])
        w.writeheader()
        for r in rows:
            w.writerow(r)


def test_好行全部采纳(tmp_path):
    p = tmp_path / "confirm.csv"
    _write_confirm(p, [{"case_id": "c1", "action": "confirm", "category_code": "BED",
                        "reviewer": "张主管", "reviewed_at": "2026-10-11T10:00:00"}])
    r = parse_confirmation_csv(p, known_case_ids={"c1"})
    assert r.accepted_count == 1 and r.rejected_count == 0
    assert "已采纳 1 条" in r.summary_line()


def test_四类坏行列出行号(tmp_path):
    p = tmp_path / "bad.csv"
    _write_confirm(p, [
        {"case_id": "unknown", "action": "confirm", "category_code": "BED", "reviewer": "x", "reviewed_at": "2026-10-11T10:00:00"},
        {"case_id": "c1", "action": "confirm", "category_code": "FAKE", "reviewer": "x", "reviewed_at": "2026-10-11T10:00:00"},
        {"case_id": "c1", "action": "confirm", "category_code": "BED", "reviewer": "", "reviewed_at": "2026-10-11T10:00:00"},
        {"case_id": "c1", "action": "maybe", "category_code": "BED", "reviewer": "x", "reviewed_at": "not-a-date"},
    ])
    r = parse_confirmation_csv(p, known_case_ids={"c1"})
    assert r.rejected_count == 4
    assert all(bad.line_no >= 2 for bad in r.rejected)


def test_好坏混合仅好行生效(tmp_path):
    p = tmp_path / "mix.csv"
    _write_confirm(p, [
        {"case_id": "c1", "action": "confirm", "category_code": "BED", "reviewer": "x", "reviewed_at": "2026-10-11T10:00:00"},
        {"case_id": "c1", "action": "confirm", "category_code": "BED", "reviewer": "", "reviewed_at": "2026-10-11T10:00:00"},
    ])
    states = {"c1": StateSnapshot(period="2026-10", case_id="c1", current=STATE_AMBIGUOUS)}
    r = parse_confirmation_csv(p, known_case_ids={"c1"}, states=states)
    assert r.accepted_count == 1 and r.rejected_count == 1
    assert states["c1"].current == STATE_CONFIRMED


# ---- 审计快照（37）----
def test_快照按period反查不串档(tmp_path):
    store = AuditStore(tmp_path)
    s1 = BatchSnapshot(period="2026-10", batch_id="b1", dictionary_version="v1", input_rows=2,
                       entries=[EvidenceEntry("c1", "r1", "BED", "床位费", [0, 3], "v1")])
    s2 = BatchSnapshot(period="2026-11", batch_id="b2", dictionary_version="v1", input_rows=1,
                       entries=[EvidenceEntry("c2", "r2", "BED", "床位费", [0, 3], "v1")])
    store.save(s1)
    store.save(s2)
    assert store.load("2026-10").batch_id == "b1"
    assert store.load("2026-11").batch_id == "b2"


def test_缺依据片段校验失败():
    s = BatchSnapshot(period="2026-10", batch_id="b1", dictionary_version="v1", input_rows=1,
                      entries=[EvidenceEntry("c1", "r1", "BED", None, None, "v1")])
    with pytest.raises(SnapshotIncompleteError) as exc:
        import revenue_category.state.audit as audit
        audit.validate_snapshot(s)
    assert "c1" in exc.value.missing


def test_回执ID可回指():
    e = EvidenceEntry("c1", "r1", "BED", "床位费", [0, 3], "v1", writeback_receipt_id="MAP-123")
    assert e.as_dict()["writeback_receipt_id"] == "MAP-123"
