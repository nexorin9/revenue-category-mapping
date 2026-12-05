"""ModelGateway 客户端（task 7）：OpenAI-compatible 结构化输出调用。

协议只选一种：OpenAI-compatible。``base_url`` / ``api_key`` / ``model`` / ``timeout`` /
``max_retries`` 全部来自环境变量（config.Settings），业务层不直连厂商 SDK。院内
vLLM 与云服务共用同一配置面。

错误语义分类：超时 / 连接失败 / HTTP 4xx / HTTP 5xx / 结构校验失败 / 拒答，
各自分配错误码并落 manifest。

**降级**：模型不可达或超时 → ``model_degraded=true``，只跑确定性路径，残差全部进
待确认桶，**写回条数必须为 0**，模型不得推进任何业务状态。
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

from revenue_category.config import Settings, get_settings
from revenue_category.dictionary.catalog import CATEGORY_CODES
from revenue_category.gateway.schema import response_schema, validate_response

# 错误码（与 observability 的错误码表对齐；这里先定义，id 32 统一收口）
E_TIMEOUT = "E_MODEL_TIMEOUT"
E_CONNECT = "E_MODEL_CONNECT"
E_HTTP4XX = "E_MODEL_HTTP_4XX"
E_HTTP5XX = "E_MODEL_HTTP_5XX"
E_SCHEMA = "E_OUTPUT_INVALID"
E_REFUSAL = "E_MODEL_REFUSAL"


@dataclass
class AuditRecord:
    """每次调用的审计元数据，可按条目 ID 反查。"""

    call_id: str
    model: str
    prompt_hash: str
    latency_ms: int
    input_item_id: str
    output_category: str | None
    degraded: bool
    error_code: str = ""
    input_tokens: int = 0
    output_tokens: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "model": self.model,
            "prompt_hash": self.prompt_hash,
            "latency_ms": self.latency_ms,
            "input_item_id": self.input_item_id,
            "output_category": self.output_category,
            "degraded": self.degraded,
            "error_code": self.error_code,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }


@dataclass
class GatewayResponse:
    """一次模型调用结果。"""

    ok: bool
    payload: dict[str, Any] | None = None
    audit: AuditRecord | None = None
    error_code: str = ""
    error_message: str = ""
    degraded: bool = False


class ModelGateway:
    """OpenAI-compatible 结构化输出网关。"""

    def __init__(self, settings: Settings | None = None, *, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings or get_settings()
        self._transport = transport
        self._audits: list[AuditRecord] = []

    @property
    def available(self) -> bool:
        """凭据是否齐备（doctor 用）。"""
        return not self.settings.missing_for("model")

    @property
    def audits(self) -> list[AuditRecord]:
        return list(self._audits)

    def _build_request(self, *, item_name: str, dept_name: str, item_code: str) -> dict[str, Any]:
        schema = response_schema(CATEGORY_CODES)
        system = (
            "你是医院财务收入归类助手。把收费项目归入《医疗保障基金结算清单》14 类费用之一。"
            "只输出结构化 JSON，category_code 必须是给定枚举之一，evidence_span 必须是项目名原文的"
            "合法字符区间。判不出就给 alternatives，不要编造类别或依据。"
        )
        user = json.dumps(
            {"item_name": item_name, "dept_name": dept_name, "item_code": item_code},
            ensure_ascii=False,
        )
        return {
            "model": self.settings.model_name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "category_assignment", "strict": True, "schema": schema},
            },
            "max_tokens": 256,
            "temperature": 0,
        }

    def classify(
        self,
        *,
        item_id: str,
        item_name: str,
        dept_name: str = "",
        item_code: str = "",
    ) -> GatewayResponse:
        """对一条残差记录调用模型，产出受约束的结构化归属建议。"""
        started = time.perf_counter()
        call_id = uuid.uuid4().hex[:12]
        request = self._build_request(item_name=item_name, dept_name=dept_name, item_code=item_code)
        prompt_hash = hashlib.sha256(
            json.dumps(request, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]

        def audit(code: str, payload: dict[str, Any] | None) -> AuditRecord:
            record = AuditRecord(
                call_id=call_id,
                model=self.settings.model_name,
                prompt_hash=prompt_hash,
                latency_ms=int((time.perf_counter() - started) * 1000),
                input_item_id=item_id,
                output_category=(payload or {}).get("category_code"),
                degraded=bool(code),
                error_code=code,
            )
            self._audits.append(record)
            return record

        # 凭据不齐 → 直接降级，不发起网络调用
        if not self.available:
            return GatewayResponse(
                ok=False, degraded=True, error_code=E_CONNECT,
                error_message="模型凭据未配置（MODEL_BASE_URL / MODEL_API_KEY / MODEL_NAME）",
                audit=audit(E_CONNECT, None),
            )

        url = self.settings.model_base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.model_api_key}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(
                timeout=self.settings.model_timeout,
                transport=self._transport,
            ) as client:
                response = client.post(url, headers=headers, json=request)
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError, httpx.RequestError) as exc:
            code = E_TIMEOUT if isinstance(exc, httpx.TimeoutException) else E_CONNECT
            return GatewayResponse(
                ok=False, degraded=True, error_code=code,
                error_message=f"模型不可达：{type(exc).__name__}",
                audit=audit(code, None),
            )

        if response.status_code >= 500:
            return GatewayResponse(ok=False, degraded=True, error_code=E_HTTP5XX,
                                   error_message=f"模型服务错误 HTTP {response.status_code}",
                                   audit=audit(E_HTTP5XX, None))
        if response.status_code >= 400:
            return GatewayResponse(ok=False, degraded=True, error_code=E_HTTP4XX,
                                   error_message=f"模型请求被拒 HTTP {response.status_code}",
                                   audit=audit(E_HTTP4XX, None))

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            if isinstance(content, str):
                payload = json.loads(content)
            else:
                payload = content
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            return GatewayResponse(ok=False, degraded=True, error_code=E_SCHEMA,
                                   error_message=f"响应解析失败：{exc}",
                                   audit=audit(E_SCHEMA, None))

        # 拒答检测
        if not isinstance(payload, dict) or payload.get("refusal"):
            return GatewayResponse(ok=False, degraded=True, error_code=E_REFUSAL,
                                   error_message="模型拒答", audit=audit(E_REFUSAL, None))

        ok, reason = validate_response(payload, item_name=item_name)
        if not ok:
            return GatewayResponse(ok=False, degraded=True, error_code=E_SCHEMA,
                                   error_message=reason, audit=audit(E_SCHEMA, payload))
        return GatewayResponse(ok=True, payload=payload, audit=audit("", payload), degraded=False)


__all__ = [
    "E_CONNECT", "E_HTTP4XX", "E_HTTP5XX", "E_REFUSAL", "E_SCHEMA", "E_TIMEOUT",
    "AuditRecord", "GatewayResponse", "ModelGateway",
]
