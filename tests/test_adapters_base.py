"""任务 9 回归：ChargeRecord 契约、弱键标记、三形态字段映射表。"""

from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from revenue_category.adapters.base import ChargeRecord, parse_amount
from revenue_category.adapters.fieldmap import (
    INTERNAL_FIELDS,
    MAPPINGS,
    get_mapping,
    mapping_version,
)
from revenue_category.config import Settings


def _valid_record(**overrides):
    base = dict(
        period="2026-10",
        item_name="普通床位费",
        amount="45.00",
        source_ref="row:00001",
    )
    base.update(overrides)
    return ChargeRecord(**base)


def test_必填校验_period():
    with pytest.raises(ValidationError):
        ChargeRecord(period="202610", item_name="床位费", amount="1.00")


def test_必填校验_item_name():
    with pytest.raises(ValidationError):
        ChargeRecord(period="2026-10", item_name="  ", amount="1.00")


def test_必填校验_amount():
    with pytest.raises(ValidationError):
        ChargeRecord(period="2026-10", item_name="床位费")


def test_弱键标记():
    assert _valid_record(item_code="").weak_key is True
    assert _valid_record(item_code="01010100").weak_key is False


def test_金额两位小数与负数():
    r = _valid_record(amount="-300")
    assert str(r.amount) == "-300.00"
    assert r.is_reversal is True


def test_parse_amount_三种写法():
    assert parse_amount("1,234.56") == Decimal("1234.56")
    assert parse_amount("(45.00)") == Decimal("-45.00")
    assert parse_amount("-300.00") == Decimal("-300.00")


def test_三形态映射表可加载():
    for source in ("view", "file", "api"):
        mapping = get_mapping(source)
        assert mapping.source == source
        assert set(mapping.external_to_internal.values()) <= set(INTERNAL_FIELDS)
        assert mapping.required_external()


def test_未知形态报错():
    with pytest.raises(ValueError):
        get_mapping("ldap")


def test_映射表版本号可复算():
    assert mapping_version() == mapping_version()
    assert len(mapping_version()) == 16


def test_env_example_列出凭据位且无真实值():
    env_path = Path(__file__).resolve().parents[1] / ".env.example"
    text = env_path.read_text(encoding="utf-8")
    for key in ("FINANCE_BASE_URL", "FINANCE_API_TOKEN", "HIS_DB_HOST", "HIS_API_TOKEN",
                "MODEL_BASE_URL", "MODEL_API_KEY", "MODEL_NAME"):
        assert key in text
    # 凭据位要么留空，要么是端口/参数默认值，不含真实 token
    for line in text.splitlines():
        if line.startswith(("FINANCE_API_TOKEN=", "HIS_API_TOKEN=", "MODEL_API_KEY=")):
            assert line.split("=", 1)[1].strip() == ""


def test_settings_missing_for点名():
    s = Settings(finance_base_url="", finance_api_token="", model_base_url="http://x",
                 model_api_key="k", model_name="m")
    assert "FINANCE_BASE_URL" in s.missing_for("finance")
    assert s.missing_for("model") == []
