"""任务 31 回归：同一份样例走三形态，逐字段相等。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from revenue_category.adapters.base import AdapterSchemaError, ChargeRecord
from revenue_category.adapters.db_view import read_view_charge_records
from revenue_category.adapters.fieldmap import INTERNAL_FIELDS
from revenue_category.adapters.file_drop import read_charge_records
from revenue_category.adapters.http_api import TransportResponse, read_api_charge_records
from revenue_category.config import Settings

PERIOD = "2026-10"
BASE_ROWS = [
    {
        "period": PERIOD, "dept_code": "0101", "dept_name": "心血管内科",
        "item_code": "01010100", "item_name": "普通床位费", "amount": "1,200.00",
        "direction": "收入", "charge_time": "2026-10-03 08:12:00", "source_ref": "ROW-00001",
    },
    {
        "period": PERIOD, "dept_code": "0301", "dept_name": "检验科",
        "item_code": "", "item_name": "血常规检验费㿗", "amount": "(45.00)",
        "direction": "冲红", "charge_time": "2026-10-03 09:11:00", "source_ref": "ROW-00002",
    },
    {
        "period": PERIOD, "dept_code": "", "dept_name": "",
        "item_code": "05010100", "item_name": "雾化吸入治疗费", "amount": "88.60",
        "direction": "收入", "charge_time": "2026-10-04 10:00:00", "source_ref": "ROW-00003",
    },
]


def as_dicts(records: list[ChargeRecord]) -> list[dict[str, Any]]:
    return [
        {**{name: getattr(record, name) for name in INTERNAL_FIELDS}, "weak_key": record.weak_key}
        for record in records
    ]


def view_rows() -> list[dict[str, Any]]:
    mapping = {
        "period": "账期", "dept_code": "科室编码", "dept_name": "科室名称",
        "item_code": "收费项目编码", "item_name": "收费项目名称", "amount": "金额",
        "direction": "方向", "charge_time": "收费时间", "source_ref": "原始行标识",
    }
    return [{ext: row[internal] for internal, ext in mapping.items()} for row in BASE_ROWS]


def api_rows() -> list[dict[str, Any]]:
    mapping = {
        "period": "period", "dept_code": "deptCode", "dept_name": "deptName",
        "item_code": "itemCode", "item_name": "itemName", "amount": "amount",
        "direction": "direction", "charge_time": "chargeTime", "source_ref": "sourceRef",
    }
    return [{ext: row[internal] for internal, ext in mapping.items()} for row in BASE_ROWS]


def file_path(tmp_path: Path) -> Path:
    header = ["账期", "科室编码", "科室名称", "收费项目编码", "收费项目名称", "金额", "方向", "收费时间", "source_ref"]
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    for row in BASE_ROWS:
        ws.append([
            row["period"], row["dept_code"], row["dept_name"], row["item_code"],
            row["item_name"], row["amount"], row["direction"], row["charge_time"], row["source_ref"],
        ])
    path = tmp_path / "conformance.xlsx"
    wb.save(path)
    return path


def test_三形态逐字段相等(tmp_path: Path):
    view = read_view_charge_records(
        PERIOD,
        settings=Settings(his_db_host="h", his_db_name="d", his_db_user="u", his_db_password="p", his_db_view="v"),
        fetcher=lambda sql, params, cfg, name: view_rows(),
    )
    file = read_charge_records(file_path(tmp_path), PERIOD)
    api = read_api_charge_records(
        PERIOD,
        settings=Settings(his_integration_base_url="https://gw.intra", his_api_token="t"),
        transport=lambda method, url, params, headers, timeout: TransportResponse(
            200, {"items": api_rows(), "has_more": False}
        ),
    )

    assert [r.total_rows for r in (view, file, api)] == [3, 3, 3]
    assert [r.dirty_rows for r in (view, file, api)] == [[], [], []]
    assert as_dicts(view.records) == as_dicts(file.records) == as_dicts(api.records)


def test_金额两位小数逐条相等(tmp_path: Path):
    view = read_view_charge_records(
        PERIOD,
        settings=Settings(his_db_host="h", his_db_name="d", his_db_user="u", his_db_password="p", his_db_view="v"),
        fetcher=lambda sql, params, cfg, name: view_rows(),
    )
    api = read_api_charge_records(
        PERIOD,
        settings=Settings(his_integration_base_url="https://gw.intra", his_api_token="t"),
        transport=lambda method, url, params, headers, timeout: TransportResponse(
            200, {"items": api_rows(), "has_more": False}
        ),
    )
    amounts = [str(r.amount) for r in view.records]
    assert amounts == ["1200.00", "-45.00", "88.60"]
    assert amounts == [str(r.amount) for r in api.records]


def test_source_ref三形态回指同一标识(tmp_path: Path):
    view = read_view_charge_records(
        PERIOD,
        settings=Settings(his_db_host="h", his_db_name="d", his_db_user="u", his_db_password="p", his_db_view="v"),
        fetcher=lambda sql, params, cfg, name: view_rows(),
    )
    file = read_charge_records(file_path(tmp_path), PERIOD)
    api = read_api_charge_records(
        PERIOD,
        settings=Settings(his_integration_base_url="https://gw.intra", his_api_token="t"),
        transport=lambda method, url, params, headers, timeout: TransportResponse(
            200, {"items": api_rows(), "has_more": False}
        ),
    )
    expected = ["ROW-00001", "ROW-00002", "ROW-00003"]
    for result in (view, file, api):
        assert [r.source_ref for r in result.records] == expected


def test_三形态缺字段错误类型一致(tmp_path: Path):
    # 视图：缺必需列
    rows = view_rows()
    for row in rows:
        row.pop("金额")
    with pytest.raises(AdapterSchemaError) as view_exc:
        read_view_charge_records(
            PERIOD,
            settings=Settings(his_db_host="h", his_db_name="d", his_db_user="u", his_db_password="p", his_db_view="v"),
            fetcher=lambda sql, params, cfg, name: rows,
        )

    # 文件：缺必需列
    bad_file = tmp_path / "bad.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["账期", "收费项目名称", "方向"])
    ws.append([PERIOD, "普通床位费", "收入"])
    wb.save(bad_file)
    with pytest.raises(AdapterSchemaError) as file_exc:
        read_charge_records(bad_file, PERIOD)

    # 接口：缺必需 key
    bad_items = api_rows()
    for item in bad_items:
        item.pop("amount")
    with pytest.raises(AdapterSchemaError) as api_exc:
        read_api_charge_records(
            PERIOD,
            settings=Settings(his_integration_base_url="https://gw.intra", his_api_token="t"),
            transport=lambda method, url, params, headers, timeout: TransportResponse(
                200, {"items": bad_items, "has_more": False}
            ),
        )

    assert type(view_exc.value) is type(file_exc.value) is type(api_exc.value) is AdapterSchemaError
