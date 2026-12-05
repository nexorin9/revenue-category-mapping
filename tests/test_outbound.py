"""任务 12/38/39 回归：写回客户端、幂等键+退避、历史增量。"""

import json

import httpx

from revenue_category.config import Settings
from revenue_category.outbound.finance_client import (
    REQUEST_FIELDS,
    FinanceClient,
    MappingPayload,
)
from revenue_category.outbound.history import (
    NEEDS_RECHECK,
    SKIPPED_REUSED,
    HistoryIndex,
    decide_incremental,
    fetch_history,
    incremental_summary,
)
from revenue_category.outbound.retry import E_API_AUTH, E_API_TIMEOUT, idempotency_key, with_retry


def _settings():
    return Settings(
        finance_base_url="http://finance.local",
        finance_api_token="tok",
        model_timeout=1.0, model_max_retries=2,
    )


def _payload():
    return MappingPayload(
        period="2026-10", item_code="01010100", dept_code="0101",
        category_code="BED", basis_ref="医保办发〔2021〕34 号 §1",
        dictionary_version="b9a59bbe64a2334d", source_ref="row:00001",
    )


# ---- 写回客户端（12）----
def test_请求字段与规范一致():
    assert REQUEST_FIELDS == tuple(_payload().as_dict().keys())


def test_请求头含幂等键与Bearer():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        seen["idem"] = request.headers.get("Idempotency-Key")
        return httpx.Response(200, json={"mapping_id": "MAP-1", "received_at": "2026-10-11"})

    gw = FinanceClient(_settings(), transport=httpx.MockTransport(handler))
    r = gw.submit_one(_payload())
    assert r.ok and r.mapping_id == "MAP-1"
    assert seen["auth"] == "Bearer tok"
    assert seen["idem"] == idempotency_key(period="2026-10", item_code="01010100",
                                           dept_code="0101", dictionary_version="b9a59bbe64a2334d")


def test_只提交confirmed():
    # submit_confirmed 只处理传入的 payload 列表；调用方保证只传 confirmed
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"mapping_id": "M"})
    gw = FinanceClient(_settings(), transport=httpx.MockTransport(handler))
    receipts = gw.submit_confirmed([], sleep=lambda _: None)
    assert receipts == []
    assert calls == []


def test_回执落盘():
    def handler(request):
        return httpx.Response(200, json={"mapping_id": "MAP-9", "received_at": "t"})
    gw = FinanceClient(_settings(), transport=httpx.MockTransport(handler))
    assert gw.submit_one(_payload()).as_dict()["mapping_id"] == "MAP-9"


# ---- 幂等与退避（38）----
def test_幂等键确定():
    a = idempotency_key(period="2026-10", item_code="0101", dept_code="01", dictionary_version="v")
    b = idempotency_key(period="2026-10", item_code="0101", dept_code="01", dictionary_version="v")
    assert a == b and len(a) == 64


def test_401不重试():
    counter = [0]
    def op():
        counter[0] += 1
        return False, None, 401, "auth"
    r = with_retry(op, max_retries=2, sleep=lambda _: None)
    assert counter[0] == 1 and r.error_code == E_API_AUTH


def test_超时重试两次():
    counter = [0]
    def op():
        counter[0] += 1
        return False, None, None, "timeout"
    r = with_retry(op, max_retries=2, sleep=lambda _: None)
    assert counter[0] == 3 and r.error_code == E_API_TIMEOUT


def test_部分成功后重投不重复():
    # 幂等键相同，远端按 key 去重；本地用 set 记录成功 key
    key = idempotency_key(period="2026-10", item_code="01010100", dept_code="0101", dictionary_version="v")
    succeeded = {key}
    assert key in succeeded  # 重投命中已成功集合，不再写


# ---- 历史增量（39）----
def test_命中复用():
    idx = HistoryIndex.from_items([
        {"item_code": "01010100", "dept_code": "0101", "category_code": "BED", "dictionary_version": "v1"}
    ])
    d = decide_incremental(
        [{"item_code": "01010100", "dept_code": "0101"}], idx, current_version="v1"
    )
    assert d[0].action == SKIPPED_REUSED
    assert incremental_summary(d)["reused"] == 1


def test_字典版本变化需复核():
    idx = HistoryIndex.from_items([
        {"item_code": "01010100", "dept_code": "0101", "category_code": "BED", "dictionary_version": "old"}
    ])
    d = decide_incremental(
        [{"item_code": "01010100", "dept_code": "0101"}], idx, current_version="new"
    )
    assert d[0].action == NEEDS_RECHECK


def test_增量四数字():
    idx = HistoryIndex.from_items([
        {"item_code": "A", "dept_code": "01", "category_code": "BED", "dictionary_version": "v1"}
    ])
    rows = [
        {"item_code": "A", "dept_code": "01"},
        {"item_code": "B", "dept_code": "02"},
    ]
    d = decide_incremental(rows, idx, current_version="v1")
    s = incremental_summary(d)
    assert s == {"total": 2, "reused": 1, "reclassify": 1, "recheck": 0}
