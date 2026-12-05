"""写回侧幂等键 + 指数退避重试 + 错误码映射（task 38）。

幂等键 = sha256(period|item_code|dept_code|dictionary_version)，随请求头
Idempotency-Key 发出；失败按指数退避重试 ≤2 次；401/403 不重试直接失败
（凭据问题重试没有意义）。部分成功时记录已成功条目，重投凭幂等键不重复写。
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from typing import Any, Callable

# 错误码（与 observability 错误码表对齐）
E_API_AUTH = "E_API_AUTH"
E_API_TIMEOUT = "E_API_TIMEOUT"
E_API_5XX = "E_API_5XX"
E_API_CLIENT = "E_API_CLIENT"

NON_RETRYABLE = {E_API_AUTH, E_API_CLIENT}


def idempotency_key(
    *, period: str, item_code: str, dept_code: str, dictionary_version: str
) -> str:
    """幂等键 = sha256(period|item_code|dept_code|dictionary_version)。"""
    blob = f"{period}|{item_code}|{dept_code}|{dictionary_version}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass
class RetryResult:
    """一次带重试的调用结果。"""

    ok: bool
    value: Any = None
    attempts: int = 0
    error_code: str = ""
    error_message: str = ""
    succeeded_keys: set[str] = field(default_factory=set)


def classify_http(status: int) -> str:
    """HTTP 状态码 → 错误码。"""
    if status in (401, 403):
        return E_API_AUTH
    if 400 <= status < 500:
        return E_API_CLIENT
    if 500 <= status < 600:
        return E_API_5XX
    return ""


def with_retry(
    operation: Callable[[], tuple[bool, Any, int | None, str]],
    *,
    max_retries: int = 2,
    base_delay: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
) -> RetryResult:
    """带指数退避的调用包装。

    ``operation`` 返回 ``(ok, value, http_status, error_message)``。
    401/403/4xx 不重试；超时 / 5xx 退避重试 ≤ max_retries 次。
    ``base_delay=0`` 时测试不真的等待。
    """
    attempts = 0
    last_code = ""
    last_msg = ""
    while attempts <= max_retries:
        ok, value, status, message = operation()
        attempts += 1
        if ok:
            return RetryResult(ok=True, value=value, attempts=attempts)
        if status is not None and status < 500:
            code = classify_http(status)
            return RetryResult(
                ok=False, attempts=attempts, error_code=code,
                error_message=message or f"HTTP {status}",
            )
        # 超时（status=None 且 message 标超时）或 5xx → 可重试
        last_code = E_API_TIMEOUT if status is None else E_API_5XX
        last_msg = message
        if attempts > max_retries:
            break
        sleep(base_delay * (2 ** (attempts - 1)))
    return RetryResult(ok=False, attempts=attempts, error_code=last_code, error_message=last_msg)


__all__ = [
    "E_API_5XX",
    "E_API_AUTH",
    "E_API_CLIENT",
    "E_API_TIMEOUT",
    "NON_RETRYABLE",
    "RetryResult",
    "classify_http",
    "idempotency_key",
    "with_retry",
]
