"""出站写回客户端（task 12）：财务系统映射接口真实调用 + 请求字段规范。

闭环终点：把人工确认后的归属写回院内财务系统正式映射接口（写库路径，不是旁路导出）。
源产品只输出本地文件、无写回，本能力为融合后新建。

- POST {FINANCE_BASE_URL}/api/v1/revenue-structure/mappings
- Bearer $FINANCE_API_TOKEN + Idempotency-Key 头
- body = period / item_code / dept_code / category_code / basis_ref /
  dictionary_version / source_ref
- 只提交 confirmed 条目；未确认条目写回计数为 0。

字段规范落 docs/contracts/finance-mappings-v1.md（REQUEST_FIELDS 与代码逐字段一致）。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx

from revenue_category.config import Settings, get_settings
from revenue_category.outbound.retry import (
    idempotency_key,
    with_retry,
)

#: 请求体字段规范（与 docs/contracts/finance-mappings-v1.md 逐字段一致）
REQUEST_FIELDS: tuple[str, ...] = (
    "period", "item_code", "dept_code", "category_code",
    "basis_ref", "dictionary_version", "source_ref",
)


@dataclass(frozen=True)
class MappingPayload:
    """写回请求体。"""

    period: str
    item_code: str
    dept_code: str
    category_code: str
    basis_ref: str
    dictionary_version: str
    source_ref: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class WritebackReceipt:
    """写回回执。"""

    ok: bool
    mapping_id: str = ""
    received_at: str = ""
    error_code: str = ""
    message: str = ""
    attempts: int = 0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class FinanceClient:
    """院内财务系统映射接口客户端。"""

    def __init__(self, settings: Settings | None = None, *, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings or get_settings()
        self._transport = transport

    @property
    def endpoint(self) -> str:
        return self.settings.finance_base_url.rstrip("/") + "/api/v1/revenue-structure/mappings"

    def submit_one(
        self,
        payload: MappingPayload,
        *,
        sleep: Any = None,
    ) -> WritebackReceipt:
        """提交一条 confirmed 映射。成功返回远端映射 ID 与回执时间。"""
        key = idempotency_key(
            period=payload.period,
            item_code=payload.item_code,
            dept_code=payload.dept_code,
            dictionary_version=payload.dictionary_version,
        )
        headers = {
            "Authorization": f"Bearer {self.settings.finance_api_token}",
            "Idempotency-Key": key,
            "Content-Type": "application/json",
        }
        body = payload.as_dict()

        def operation():
            try:
                with httpx.Client(timeout=self.settings.model_timeout, transport=self._transport) as client:
                    response = client.post(self.endpoint, headers=headers, json=body)
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RequestError):
                return False, None, None, "timeout"
            if 200 <= response.status_code < 300:
                try:
                    data = response.json()
                except ValueError:
                    data = {}
                return True, data, response.status_code, ""
            return False, None, response.status_code, response.text[:200]

        retry_kwargs = {"max_retries": self.settings.model_max_retries}
        if sleep is not None:
            retry_kwargs["sleep"] = sleep
        result = with_retry(operation, **retry_kwargs)
        if not result.ok:
            return WritebackReceipt(
                ok=False, error_code=result.error_code,
                message=result.error_message, attempts=result.attempts,
            )
        data = result.value or {}
        return WritebackReceipt(
            ok=True,
            mapping_id=str(data.get("mapping_id") or data.get("id") or ""),
            received_at=str(data.get("received_at") or ""),
            attempts=result.attempts,
        )

    def submit_confirmed(
        self,
        payloads: list[MappingPayload],
        *,
        sleep: Any = None,
    ) -> list[WritebackReceipt]:
        """批量提交。调用方保证只传 confirmed 条目；写回计数 = 成功回执数。"""
        return [self.submit_one(p, sleep=sleep) for p in payloads]


__all__ = [
    "REQUEST_FIELDS",
    "FinanceClient",
    "MappingPayload",
    "WritebackReceipt",
]
