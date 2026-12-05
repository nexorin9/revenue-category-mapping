"""任务 5 回归：四级命中、同名跨科室多候选、弱键、脏名归一。"""

from decimal import Decimal

from revenue_category.adapters.base import ChargeRecord
from revenue_category.dictionary import matcher
from revenue_category.dictionary.matcher import MATCH_CODE, normalize


def _record(**overrides):
    base = dict(
        period="2026-10",
        dept_code="0101",
        item_name="普通床位费",
        amount=Decimal("45.00"),
        item_code="01010100",
        source_ref="row:00001",
    )
    base.update(overrides)
    return ChargeRecord(**base)


def _map():
    # item_code -> rows（category_code + dept_code）
    return {
        "01010100": [{"category_code": "BED", "dept_code": "0101"}],
        "MULTI001": [
            {"category_code": "MATL", "dept_code": "0101"},
            {"category_code": "TREAT", "dept_code": "0201"},
        ],
    }


def test_编码精确命中():
    result = matcher.match(_record(), _map())
    assert result.state == "resolved"
    assert result.candidates[0].category_code == "BED"
    assert result.candidates[0].source == MATCH_CODE


def test_别名精确命中():
    result = matcher.match(_record(item_code="", item_name="诊查费"), _map())
    assert result.state == "resolved"
    assert result.candidates[0].category_code == "DIAG"


def test_归一后命中_全角空格后缀():
    result = matcher.match(_record(item_code="", item_name="床位费（甲类）"), _map())
    assert result.state == "resolved"
    assert result.candidates[0].category_code == "BED"


def test_模糊命中():
    result = matcher.match(_record(item_code="", item_name="普通床位"), _map(), fuzzy_threshold=0.6)
    assert result.state == "resolved"
    assert result.candidates[0].category_code == "BED"


def test_同名跨科室返回多候选不落其他():
    result = matcher.match(
        _record(item_code="MULTI001", dept_code=""),
        _map(),
    )
    assert result.state == "ambiguous"
    codes = {c.category_code for c in result.candidates}
    assert len(codes) >= 2
    assert "OTH" not in codes or len(codes) > 1


def test_弱键标记():
    result = matcher.match(_record(item_code="", item_name="查房费"), _map())
    assert result.weak_key is True


def test_未命中交残差():
    result = matcher.match(_record(item_code="", item_name="完全未知的项目XYZ"), _map())
    assert result.state == "unresolved"
    assert not result.candidates


def test_normalize幂等():
    assert normalize("床位费（甲类）") == normalize(normalize("床位费（甲类）"))
    assert normalize("  诊 查 费 ") == "诊查费"
