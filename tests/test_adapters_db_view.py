"""任务 28 回归：只读视图正常取数与四类失败路径。"""

from __future__ import annotations

from typing import Any

import pytest

from revenue_category.adapters.base import AdapterError, AdapterSchemaError
from revenue_category.adapters.db_view import (
    DbViewError,
    build_select_sql,
    read_view_charge_records,
)
from revenue_category.config import Settings


def settings(**overrides: Any) -> Settings:
    base = dict(
        his_db_host="his-db.intra.example",
        his_db_name="his",
        his_db_user="ro_user",
        his_db_password="ro_secret",
        his_db_view="v_his_revenue_detail",
    )
    base.update(overrides)
    return Settings(**base)


def sample_rows() -> list[dict[str, Any]]:
    return [{
        "账期": "2026-10",
        "科室编码": "0101",
        "科室名称": "心血管内科",
        "收费项目编码": "01010100",
        "收费项目名称": "普通床位费",
        "金额": "1,200.00",
        "方向": "收入",
        "收费时间": "2026-10-03 08:12:00",
        "原始行标识": "VIEW-00001",
    }]


def test_select_sql为只读且视图名被转义():
    sql = build_select_sql("v_his`revenue")
    assert sql.startswith("SELECT * FROM")
    assert "v_his``revenue" in sql
    assert "INSERT" not in sql and "UPDATE" not in sql and "DELETE" not in sql


def test_正常取数产出ChargeRecord():
    calls: list[str] = []

    def fetcher(sql: str, params: dict[str, Any], cfg: Settings, view: str) -> list[Any]:
        calls.append(sql)
        assert params["period"] == "2026-10"
        assert view == "v_his_revenue_detail"
        return sample_rows()

    result = read_view_charge_records("2026-10", settings=settings(), fetcher=fetcher)
    assert calls and len(result.records) == 1
    record = result.records[0]
    assert record.item_name == "普通床位费"
    assert str(record.amount) == "1200.00"
    assert record.source_ref == "VIEW-00001"


def test_缺列报错点名列名与视图():
    rows = sample_rows()
    rows[0].pop("收费项目名称")

    def fetcher(sql: str, params: dict[str, Any], cfg: Settings, view: str) -> list[Any]:
        return rows

    with pytest.raises(AdapterSchemaError) as exc:
        read_view_charge_records("2026-10", settings=settings(), fetcher=fetcher)
    assert "收费项目名称" in str(exc.value)
    assert "v_his_revenue_detail" in str(exc.value)
    assert exc.value.code == "E_DB_COLUMN_MISSING"


def test_连不上报错含主机与视图():
    def fetcher(sql: str, params: dict[str, Any], cfg: Settings, view: str) -> list[Any]:
        raise ConnectionRefusedError("connect refused")

    with pytest.raises(DbViewError) as exc:
        read_view_charge_records("2026-10", settings=settings(), fetcher=fetcher)
    assert exc.value.code == "E_DB_CONNECT"
    assert "his-db.intra.example" in str(exc.value)
    assert "v_his_revenue_detail" in str(exc.value)


def test_只读账号无权限报错():
    def fetcher(sql: str, params: dict[str, Any], cfg: Settings, view: str) -> list[Any]:
        raise PermissionError("SELECT command denied to user 'ro_user'")

    with pytest.raises(DbViewError) as exc:
        read_view_charge_records("2026-10", settings=settings(), fetcher=fetcher)
    assert exc.value.code == "E_DB_PERMISSION"
    assert "SELECT" in str(exc.value)


def test_GBK字节兜底解码并告警():
    rows = sample_rows()
    rows[0]["收费项目名称"] = "肺㿗瘵复查检查费".encode("gb18030")

    def fetcher(sql: str, params: dict[str, Any], cfg: Settings, view: str) -> list[Any]:
        return rows

    result = read_view_charge_records("2026-10", settings=settings(), fetcher=fetcher)
    assert result.records[0].item_name == "肺㿗瘵复查检查费"
    assert any("GB18030" in w for w in result.warnings)


def test_默认取数缺凭据时点名缺失项():
    with pytest.raises(AdapterError) as exc:
        read_view_charge_records("2026-10", settings=Settings())
    assert isinstance(exc.value, DbViewError)
    assert "HIS_DB_HOST" in str(exc.value)
