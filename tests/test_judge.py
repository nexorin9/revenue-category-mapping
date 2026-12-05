"""任务 8 回归：判定内核三态、无依据不得 confirmed、携带字典版本。"""

from decimal import Decimal

from revenue_category.dictionary.catalog import DICTIONARY_VERSION
from revenue_category.judge.engine import (
    RejectRule,
    STATE_AMBIGUOUS,
    STATE_CONFIRMED,
    STATE_REJECTED,
    judge_case,
)


def case(**overrides):
    base = dict(
        period="2026-10", dept_code="0101", dept_name="呼吸内科",
        item_code="01010100", item_name="普通床位费", amount="45.00",
        direction="收入", charge_time="2026-10-03 08:00", source_ref="row:00001",
    )
    base.update(overrides)
    return base


BY_CODE = {"01010100": [{"category_code": "BED", "dept_code": "0101"}]}


def judge(raw, **kw):
    return judge_case(raw, case_id="t-1", current_version=DICTIONARY_VERSION,
                      hospital_by_code=BY_CODE, **kw)


def test_confirmed():
    j = judge(case())
    assert j.state == STATE_CONFIRMED
    assert j.category_code == "BED"
    assert j.evidence_text and j.evidence_span


def test_携带字典版本():
    assert judge(case()).dictionary_version == DICTIONARY_VERSION


def test_ambiguous_多候选():
    by = {"01010100": [{"category_code": "BED", "dept_code": ""}, {"category_code": "DIAG", "dept_code": ""}]}
    j = judge_case(case(item_code="01010100"), case_id="t", current_version=DICTIONARY_VERSION, hospital_by_code=by)
    assert j.state == STATE_AMBIGUOUS


def test_rejected_账期非法():
    j = judge(case(period="2026-13"))
    assert j.state == STATE_REJECTED
    assert j.rejected_reason == RejectRule.PERIOD


def test_rejected_方向金额矛盾():
    j = judge(case(amount="45.00", direction="冲红"))
    assert j.state == STATE_REJECTED
    assert j.rejected_reason == RejectRule.DIRECTION_CONFLICT


def test_rejected_金额为零():
    j = judge(case(amount="0.00"))
    assert j.state == STATE_REJECTED
    assert j.rejected_reason == RejectRule.ZERO_AMOUNT


def test_rejected_版本不匹配():
    j = judge(case(dictionary_version="0000000000000000"))
    assert j.state == STATE_REJECTED
    assert j.rejected_reason == RejectRule.VERSION_MISMATCH


def test_rejected_跨期():
    j = judge(case(charge_time="2026-11-02 09:00"))
    assert j.state == STATE_REJECTED
    assert j.rejected_reason == RejectRule.CROSS_PERIOD


def test_无依据不得confirmed_空项目名():
    j = judge(case(item_name=""))
    assert j.state == STATE_REJECTED


def test_加收项进歧义桶():
    j = judge(case(item_name="床位费（加收）", item_code="01010107"))
    assert j.state == STATE_AMBIGUOUS


def test_残差语义消歧():
    j = judge(case(item_code="", item_name="中成药注射剂（血塞通）", dept_code="0803"))
    assert j.state == STATE_CONFIRMED
    assert j.category_code == "CPM"
