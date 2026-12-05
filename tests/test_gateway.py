"""任务 7 回归：协议兼容、越界判无效、超时降级、审计字段。

本地 httpx.MockTransport 只作协议验证替身，不作最终对接方式（spec.md §9）。
"""

import json

import httpx

from revenue_category.config import Settings
from revenue_category.gateway.client import E_SCHEMA, E_TIMEOUT, ModelGateway
from revenue_category.gateway.schema import validate_response


def _settings():
    return Settings(
        model_base_url="http://model.local/v1",
        model_api_key="test-key",
        model_name="test-model",
        model_timeout=0.5,
        model_max_retries=0,
    )


def _ok_response(payload):
    body = {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
    return httpx.Response(200, json=body)


def test_schema校验成功():
    payload = {"category_code": "BED", "confidence": 0.9,
               "evidence_span": {"start": 0, "end": 3}}
    ok, reason = validate_response(payload, item_name="床位费")
    assert ok, reason


def test_越界category_code判无效():
    payload = {"category_code": "FAKE", "confidence": 0.9,
               "evidence_span": {"start": 0, "end": 3}}
    ok, reason = validate_response(payload, item_name="床位费")
    assert not ok


def test_越界evidence_span判无效():
    payload = {"category_code": "BED", "confidence": 0.9,
               "evidence_span": {"start": 0, "end": 99}}
    ok, reason = validate_response(payload, item_name="床位费")
    assert not ok


def test_协议兼容_结构化响应解析成功():
    payload = {"category_code": "BED", "confidence": 0.85,
               "evidence_span": {"start": 0, "end": 5}, "alternatives": []}

    def handler(request):
        return _ok_response(payload)

    gw = ModelGateway(_settings(), transport=httpx.MockTransport(handler))
    res = gw.classify(item_id="case-1", item_name="普通床位费")
    assert res.ok and res.payload["category_code"] == "BED"
    assert res.audit and res.audit.call_id and res.audit.prompt_hash


def test_越界输出判无效():
    payload = {"category_code": "FAKE", "confidence": 0.9,
               "evidence_span": {"start": 0, "end": 3}}

    def handler(request):
        return _ok_response(payload)

    gw = ModelGateway(_settings(), transport=httpx.MockTransport(handler))
    res = gw.classify(item_id="case-2", item_name="床位费")
    assert not res.ok and res.error_code == E_SCHEMA and res.degraded


def test_超时降级_写回零():
    def handler(request):
        raise httpx.TimeoutException("timeout")

    gw = ModelGateway(_settings(), transport=httpx.MockTransport(handler))
    res = gw.classify(item_id="case-3", item_name="床位费")
    assert not res.ok and res.error_code == E_TIMEOUT and res.degraded
    # 模型降级不得推进业务状态：此处只有建议，无写回副作用
    assert res.payload is None


def test_凭据不齐直接降级不联网():
    def handler(request):
        raise AssertionError("不应发起网络调用")

    gw = ModelGateway(Settings(model_base_url="", model_api_key="", model_name=""),
                      transport=httpx.MockTransport(handler))
    res = gw.classify(item_id="case-4", item_name="床位费")
    assert res.degraded and not res.ok


def test_审计元数据字段齐全():
    def handler(request):
        return _ok_response({"category_code": "DIAG", "confidence": 0.7,
                             "evidence_span": {"start": 0, "end": 3}})

    gw = ModelGateway(_settings(), transport=httpx.MockTransport(handler))
    res = gw.classify(item_id="case-5", item_name="诊查费")
    data = res.audit.as_dict()
    for key in ("call_id", "model", "prompt_hash", "latency_ms", "input_item_id",
                "output_category", "degraded"):
        assert key in data
