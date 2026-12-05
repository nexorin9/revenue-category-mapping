"""任务 30 回归：分页、断点续跑、有界重试、401 不落半成品。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from revenue_category.adapters.http_api import (
    ApiAuthError,
    ApiTimeoutError,
    PaginationConfig,
    TransportResponse,
    read_api_charge_records,
)
from revenue_category.config import Settings

ITEM = {
    "period": "2026-10",
    "deptCode": "0101",
    "deptName": "心血管内科",
    "itemCode": "01010100",
    "itemName": "普通床位费",
    "amount": "1200.00",
    "direction": "收入",
    "chargeTime": "2026-10-03 08:12:00",
    "sourceRef": "API-00001",
}


def settings() -> Settings:
    return Settings(
        his_integration_base_url="https://his-gw.intra.example",
        his_api_token="test-token",
        model_max_retries=2,
    )


def test_正常页码分页取数():
    seen: list[dict[str, Any]] = []

    def transport(method: str, url: str, params: dict[str, Any], headers: dict[str, str], timeout: float):
        assert headers["Authorization"] == "Bearer test-token"
        seen.append(dict(params))
        if params["page"] == 1:
            return TransportResponse(200, {"items": [ITEM], "has_more": True})
        return TransportResponse(200, {"items": [{**ITEM, "sourceRef": "API-00002"}], "has_more": False})

    result = read_api_charge_records("2026-10", settings=settings(), transport=transport)
    assert [p["page"] for p in seen] == [1, 2]
    assert len(result.records) == 2
    assert result.records[0].source_ref == "API-00001"


def test_游标中断后可续跑且不重复取数(tmp_path: Path):
    state_path = tmp_path / "api-state.json"
    seen: list[str] = []
    first_call = {"done": False}

    def transport(method: str, url: str, params: dict[str, Any], headers: dict[str, str], timeout: float):
        cursor = params.get("cursor", "")
        seen.append(cursor or "(start)")
        if cursor == "c2" and not first_call["done"]:
            raise TimeoutError("cursor page timeout")
        if cursor == "":
            return TransportResponse(200, {"items": [ITEM], "nextCursor": "c2"})
        return TransportResponse(200, {
            "items": [{**ITEM, "sourceRef": "API-00002"}],
            "nextCursor": "",
        })

    cfg = PaginationConfig(mode="cursor")
    with pytest.raises(ApiTimeoutError):
        read_api_charge_records(
            "2026-10", settings=settings(), transport=transport,
            pagination=cfg, state_path=state_path, max_retries=0, sleep=lambda _: None,
        )
    assert state_path.exists()

    first_call["done"] = True
    seen.clear()
    result = read_api_charge_records(
        "2026-10", settings=settings(), transport=transport,
        pagination=cfg, state_path=state_path, max_retries=0, sleep=lambda _: None,
    )
    assert seen == ["c2"], "续跑只应请求断点后的游标页"
    assert len(result.records) == 2
    assert {r.source_ref for r in result.records} == {"API-00001", "API-00002"}


def test_超时退避重试不超过两次():
    attempts = {"n": 0}
    sleeps: list[float] = []

    def transport(method: str, url: str, params: dict[str, Any], headers: dict[str, str], timeout: float):
        attempts["n"] += 1
        raise TimeoutError("always timeout")

    with pytest.raises(ApiTimeoutError):
        read_api_charge_records(
            "2026-10", settings=settings(), transport=transport,
            max_retries=5, sleep=sleeps.append,
        )
    assert attempts["n"] == 3
    assert sleeps == [0.01, 0.02]


def test_401鉴权失败且不写任何输出文件(tmp_path: Path):
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    def transport(method: str, url: str, params: dict[str, Any], headers: dict[str, str], timeout: float):
        return TransportResponse(401, {}, "unauthorized")

    with pytest.raises(ApiAuthError):
        read_api_charge_records(
            "2026-10", settings=settings(), transport=transport,
            state_path=out_dir / "state.json", max_retries=2,
        )
    assert list(out_dir.iterdir()) == [], "401 不得产出续跑状态或半份还原表"


def test_响应缺items显式失败():
    def transport(method: str, url: str, params: dict[str, Any], headers: dict[str, str], timeout: float):
        return TransportResponse(200, {"data": []})

    with pytest.raises(Exception) as exc:
        read_api_charge_records("2026-10", settings=settings(), transport=transport)
    assert "items" in str(exc.value)
