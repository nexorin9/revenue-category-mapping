"""取数形态三 · 正式接口适配器（分页 / 超时 / 部分成功 / 401）。

院内 HIS 接口引擎或财务系统收费明细接口通常走前置机 + Bearer。本模块用
单一 HTTP transport 注入点，生产可传 httpx，测试可用假 transport，不需要
院内真实地址。

硬约束：

- 分页支持 ``page`` 与 ``cursor`` 两种模式，参数名可配；
- 超时按指数退避重试，最多 **2 次**（即最多 3 次请求）；
- 中断后把已取页码 / 游标 / 原始行写入续跑状态文件，重跑不重取；
- 401 / 403 显式失败，不写续跑状态、不写任何导出半份还原表。
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from revenue_category.adapters.base import AdapterError
from revenue_category.adapters.common import AdapterResult, check_schema, collect_row
from revenue_category.adapters.fieldmap import FieldMapping, get_mapping
from revenue_category.config import Settings, get_settings

MAPPING: FieldMapping = get_mapping("api")
DEFAULT_ENDPOINT = "/api/v1/revenue/details"


class HttpApiError(AdapterError):
    """接口取数失败。"""

    def __init__(self, message: str, *, code: str, affected: str = "") -> None:
        super().__init__(message, code=code, affected=affected)


class ApiAuthError(HttpApiError):
    """401 / 403：凭据问题不重试，也不产出任何文件。"""

    def __init__(self, message: str, *, affected: str = "") -> None:
        super().__init__(message, code="E_API_AUTH", affected=affected)


class ApiTimeoutError(HttpApiError):
    """超时且已耗尽退避重试。"""

    def __init__(self, message: str, *, affected: str = "") -> None:
        super().__init__(message, code="E_API_TIMEOUT", affected=affected)


class ApiPaginationError(HttpApiError):
    """分页结构不合法 / 游标中断 / 状态文件串期。"""

    def __init__(self, message: str, *, affected: str = "") -> None:
        super().__init__(message, code="E_API_PAGINATION", affected=affected)


@dataclass(frozen=True)
class PaginationConfig:
    """分页参数与响应字段名，全部可配。"""

    mode: str = "page"  # page | cursor
    page_param: str = "page"
    size_param: str = "page_size"
    cursor_param: str = "cursor"
    page_size: int = 500
    items_key: str = "items"
    has_more_key: str = "has_more"
    next_cursor_key: str = "nextCursor"
    total_pages_key: str = "total_pages"

    def __post_init__(self) -> None:
        if self.mode not in ("page", "cursor"):
            raise ValueError(f"未知分页模式 {self.mode!r}，可用 page / cursor")
        if self.page_size <= 0:
            raise ValueError("page_size 必须为正整数")


@dataclass(frozen=True)
class TransportResponse:
    """transport 返回的最小响应契约。"""

    status_code: int
    body: dict[str, Any] = field(default_factory=dict)
    text: str = ""


Transport = Callable[[str, str, dict[str, Any], dict[str, str], float], TransportResponse]
Sleep = Callable[[float], None]


@dataclass
class ResumeState:
    """断点续跑状态。``rows`` 保留已取原始行，重跑时无需重新请求。"""

    period: str
    mode: str
    last_page: int = 0
    next_cursor: str = ""
    fetched_pages: list[int] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ResumeState":
        return cls(
            period=str(payload.get("period", "")),
            mode=str(payload.get("mode", "page")),
            last_page=int(payload.get("last_page", 0)),
            next_cursor=str(payload.get("next_cursor", "")),
            fetched_pages=[int(p) for p in payload.get("fetched_pages", [])],
            rows=[dict(r) for r in payload.get("rows", [])],
        )


def _httpx_transport(
    method: str,
    url: str,
    params: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
) -> TransportResponse:
    """生产 transport：单一 httpx 调用点，不引入厂商 SDK。"""
    import httpx

    response = httpx.request(method, url, params=params, headers=headers, timeout=timeout)
    try:
        body = response.json()
    except ValueError:
        body = {}
    return TransportResponse(status_code=response.status_code, body=body, text=response.text)


def _default_sleep(seconds: float) -> None:
    time.sleep(seconds)


class HttpApiAdapter:
    """正式接口取数器。"""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: Transport | None = None,
        pagination: PaginationConfig | None = None,
        endpoint: str = DEFAULT_ENDPOINT,
        timeout: float | None = None,
        max_retries: int | None = None,
        sleep: Sleep | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.transport = transport or _httpx_transport
        self.pagination = pagination or PaginationConfig()
        self.endpoint = endpoint
        self.timeout = timeout if timeout is not None else 10.0
        self.max_retries = self.settings.model_max_retries if max_retries is None else max_retries
        self.max_retries = max(0, min(self.max_retries, 2))
        self.sleep = sleep or _default_sleep
        self.url = self.settings.his_integration_base_url.rstrip("/") + self.endpoint

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.his_api_token}",
            "Accept": "application/json",
        }

    def _load_state(self, state_path: Path | None, period: str) -> ResumeState:
        if state_path is None or not state_path.exists():
            return ResumeState(period=period, mode=self.pagination.mode)
        state = ResumeState.from_dict(json.loads(state_path.read_text(encoding="utf-8")))
        if state.period != period:
            raise ApiPaginationError(
                f"续跑状态账期 {state.period} 与本次 {period} 不一致，拒绝混期续跑",
                affected=str(state_path),
            )
        if state.mode != self.pagination.mode:
            raise ApiPaginationError(
                f"续跑状态分页模式 {state.mode} 与本次 {self.pagination.mode} 不一致",
                affected=str(state_path),
            )
        return state

    def _save_state(self, state_path: Path | None, state: ResumeState) -> None:
        if state_path is None:
            return
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_path.with_suffix(state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(state.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(state_path)

    def _request(self, params: dict[str, Any], page_label: str) -> dict[str, Any]:
        """单次请求 + 有界退避重试。鉴权失败立即抛，不重试。"""
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self.transport("GET", self.url, params, self._headers(), self.timeout)
            except (TimeoutError, ConnectionError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    self.sleep(0.01 * (2**attempt))
                    continue
                raise ApiTimeoutError(
                    f"接口超时，已退避重试 {self.max_retries} 次仍失败（{exc}）",
                    affected=page_label,
                ) from exc
            except Exception as exc:  # noqa: BLE001 - transport 实现各异
                raise HttpApiError(
                    f"接口调用失败（{type(exc).__name__}: {exc}）",
                    code="E_API_CONNECT",
                    affected=page_label,
                ) from exc

            if response.status_code in (401, 403):
                raise ApiAuthError(f"鉴权失败 HTTP {response.status_code}，凭据问题不重试", affected=page_label)
            if 500 <= response.status_code < 600:
                last_error = RuntimeError(f"HTTP {response.status_code}")
                if attempt < self.max_retries:
                    self.sleep(0.01 * (2**attempt))
                    continue
                raise ApiTimeoutError(
                    f"服务端错误 HTTP {response.status_code}，已退避重试 {self.max_retries} 次",
                    affected=page_label,
                )
            if response.status_code >= 400:
                raise HttpApiError(
                    f"接口返回 HTTP {response.status_code}",
                    code="E_API_HTTP",
                    affected=page_label,
                )
            return response.body
        raise ApiTimeoutError(f"接口重试耗尽：{last_error}", affected=page_label)

    def _params(self, period: str, page: int, cursor: str) -> dict[str, Any]:
        cfg = self.pagination
        params: dict[str, Any] = {"period": period, cfg.size_param: cfg.page_size}
        if cfg.mode == "page":
            params[cfg.page_param] = page
        elif cursor:
            params[cfg.cursor_param] = cursor
        return params

    def _page_rows(self, body: dict[str, Any], page_label: str) -> tuple[list[dict[str, Any]], bool, str]:
        cfg = self.pagination
        items = body.get(cfg.items_key)
        if not isinstance(items, list):
            raise ApiPaginationError(
                f"接口响应缺 {cfg.items_key} 列表，实际字段：{'、'.join(sorted(body))}",
                affected=page_label,
            )
        rows = [dict(item) for item in items if isinstance(item, dict)]
        if cfg.mode == "cursor":
            next_cursor = str(body.get(cfg.next_cursor_key) or "")
            return rows, not next_cursor, next_cursor
        has_more = body.get(cfg.has_more_key)
        if has_more is None:
            total_pages = int(body.get(cfg.total_pages_key, 0) or 0)
            page = int(body.get(cfg.page_param, body.get("page", 0)) or 0)
            has_more = total_pages > page
        return rows, not bool(has_more), ""

    def read(self, period: str, *, state_path: str | Path | None = None) -> AdapterResult:
        """按账期分页取数。任何鉴权失败都不落盘导出产物。"""
        if not self.settings.his_integration_base_url and self.transport is _httpx_transport:
            raise HttpApiError(
                "接口凭据缺失：HIS_INTEGRATION_BASE_URL / HIS_API_TOKEN",
                code="E_API_AUTH",
                affected=self.endpoint,
            )
        path = Path(state_path) if state_path is not None else None
        state = self._load_state(path, period)
        cfg = self.pagination
        page = state.last_page + 1 if cfg.mode == "page" else max(1, state.last_page + 1)
        cursor = state.next_cursor
        max_pages = 10000

        for _ in range(max_pages):
            page_label = f"page={page}" if cfg.mode == "page" else f"cursor={cursor or '(start)'}"
            body = self._request(self._params(period, page, cursor), page_label)
            rows, done, next_cursor = self._page_rows(body, page_label)
            state.rows.extend(rows)
            state.fetched_pages.append(page)
            state.last_page = page
            state.next_cursor = next_cursor
            self._save_state(path, state)
            if done or not rows:
                break
            if cfg.mode == "page":
                page += 1
            else:
                cursor = next_cursor
        else:  # pragma: no cover - 防御性上限
            raise ApiPaginationError("分页超过 10000 页，拒绝继续", affected=self.endpoint)

        result = AdapterResult(total_rows=len(state.rows))
        if not state.rows:
            return result
        columns = set().union(*(row.keys() for row in state.rows))
        check_schema(columns, MAPPING, affected=self.url)
        for index, row in enumerate(state.rows, start=1):
            collect_row(result, row, index=index, period=period, mapping=MAPPING)
        return result


def read_api_charge_records(
    period: str,
    *,
    settings: Settings | None = None,
    transport: Transport | None = None,
    pagination: PaginationConfig | None = None,
    state_path: str | Path | None = None,
    endpoint: str = DEFAULT_ENDPOINT,
    timeout: float | None = None,
    max_retries: int | None = None,
    sleep: Sleep | None = None,
) -> AdapterResult:
    """函数式入口，便于 CLI 与 conformance 测试直接调用。"""
    return HttpApiAdapter(
        settings,
        transport=transport,
        pagination=pagination,
        endpoint=endpoint,
        timeout=timeout,
        max_retries=max_retries,
        sleep=sleep,
    ).read(period, state_path=state_path)


__all__ = [
    "ApiAuthError",
    "ApiPaginationError",
    "ApiTimeoutError",
    "HttpApiAdapter",
    "HttpApiError",
    "PaginationConfig",
    "ResumeState",
    "TransportResponse",
    "read_api_charge_records",
]
