"""取数形态一 · 数据库视图 / 只读 SQL 适配器。

真实院内取数可能是 HIS 或财务侧的只读视图。本模块只有一条 SQL 语义：
``SELECT *`` 从视图读，字段映射走统一的 ``fieldmap``，凭据走 ``HIS_DB_*``。
不写 HIS，不做任何 DML。

失败路径必须可观测：

- 连不上：错误含主机与视图名（``E_DB_CONNECT``）；
- 字段改名 / 缺列：点名缺哪一列与所属视图（``E_DB_COLUMN_MISSING``）；
- 只读账号无权限：明确权限提示（``E_DB_PERMISSION``）；
- 库侧非 UTF-8 文本：按 GB18030 兜底解码并告警，不静默丢字。

生产连接由 ``fetcher`` 注入（默认是轻量 DBAPI 适配），因此测试可以用假取数器
覆盖全部路径，不需要院内数据库真实凭据。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from revenue_category.adapters.base import AdapterError, AdapterSchemaError
from revenue_category.adapters.common import AdapterResult, check_schema, collect_row
from revenue_category.adapters.fieldmap import FieldMapping, get_mapping
from revenue_category.config import Settings, get_settings

MAPPING: FieldMapping = get_mapping("view")

Fetcher = Callable[[str, dict[str, Any], Settings, str], list[Any]]


class DbViewError(AdapterError):
    """视图取数失败（连接 / 权限 / SQL）。"""

    def __init__(self, message: str, *, code: str, affected: str = "") -> None:
        super().__init__(message, code=code, affected=affected)


@dataclass(frozen=True)
class DbViewSource:
    """一次视图取数的来源描述，供文档与错误文案复用。"""

    host: str
    database: str
    view: str

    def label(self) -> str:
        return f"主机 {self.host or '(未配置)'} / 库 {self.database or '(未配置)'} / 视图 {self.view}"


def _quote_identifier(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def build_select_sql(view: str) -> str:
    """构造只读 SQL。视图名只做标识符转义，不拼接任何业务值。"""
    return f"SELECT * FROM {_quote_identifier(view)}"


def _rows_as_dicts(rows: list[Any]) -> list[dict[str, Any]]:
    """兼容 pymysql cursor(DictCursor) / sqlite3 Row / 普通游标行。"""
    from revenue_category.adapters.common import row_as_mapping

    return [row_as_mapping(row) for row in rows]


def _default_fetcher(sql: str, params: dict[str, Any], settings: Settings, view: str) -> list[Any]:
    """默认只读取数：sqlite 走标准库，MySQL 走可选 pymysql，均不写数据。"""
    if settings.his_db_dsn.startswith("sqlite:"):
        db_path = settings.his_db_dsn.split("sqlite:", 1)[1]
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        try:
            return list(connection.execute(sql, params).fetchall())
        finally:
            connection.close()

    try:
        import pymysql  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - 院内环境才装该驱动
        raise DbViewError(
            "缺少 MySQL 只读驱动 pymysql；院内环境请安装，或用 sqlite DSN 做本地验收",
            code="E_DB_CONNECT",
            affected=f"{settings.his_db_host}/{view}",
        ) from exc

    connection = pymysql.connect(
        host=settings.his_db_host,
        port=settings.his_db_port,
        user=settings.his_db_user,
        password=settings.his_db_password,
        database=settings.his_db_name,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=10,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return list(cursor.fetchall())
    finally:
        connection.close()


class DbViewAdapter:
    """只读视图取数器。``fetcher`` 可注入以做无库测试。"""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        fetcher: Fetcher | None = None,
        view: str | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.fetcher = fetcher or _default_fetcher
        self.view = view or self.settings.his_db_view
        self.source = DbViewSource(
            host=self.settings.his_db_host,
            database=self.settings.his_db_name,
            view=self.view,
        )

    def read(self, period: str) -> AdapterResult:
        """按账期从只读视图取数，产出与文件 / 接口同构的结果。"""
        sql = build_select_sql(self.view)
        label = self.source.label()
        missing = self.settings.missing_for("his_db")
        if missing and self.fetcher is _default_fetcher:
            raise DbViewError(
                "只读视图凭据缺失：" + "、".join(missing),
                code="E_DB_CONNECT",
                affected=label,
            )
        try:
            raw_rows = self.fetcher(sql, {"period": period}, self.settings, self.view)
        except AdapterError:
            raise
        except Exception as exc:  # noqa: BLE001 - DB 驱动异常类型各家不同
            text = f"{type(exc).__name__}: {exc}".lower()
            permission = any(
                token in text
                for token in ("denied", "permission", "access refused", "select command", "1142", "1044", "1045")
            )
            code = "E_DB_PERMISSION" if permission else "E_DB_CONNECT"
            hint = "只读账号无权限：请 DBA 授予该视图 SELECT 权限" if permission else "连不上 HIS 只读视图"
            raise DbViewError(f"{hint}（{exc}）", code=code, affected=label) from exc

        rows = _rows_as_dicts(raw_rows)
        result = AdapterResult(total_rows=len(rows))
        if not rows:
            return result

        columns = set().union(*(row.keys() for row in rows))
        try:
            check_schema(columns, MAPPING, affected=label)
        except AdapterSchemaError as exc:
            # 保留三形态一致的异常类型，同时把错误码收口到视图专属码。
            error = AdapterSchemaError(exc.args[0], affected=label)
            error.code = "E_DB_COLUMN_MISSING"
            raise error from exc

        period_external = next(
            (ext for ext, internal in MAPPING.external_to_internal.items() if internal == "period"),
            "账期",
        )
        in_period = [row for row in rows if str(row.get(period_external, "")).strip() == period]
        for index, row in enumerate(in_period, start=1):
            collect_row(result, row, index=index, period=period, mapping=MAPPING)
        return result


def read_view_charge_records(
    period: str,
    *,
    settings: Settings | None = None,
    fetcher: Fetcher | None = None,
    view: str | None = None,
) -> AdapterResult:
    """函数式入口，便于 CLI 与 conformance 测试直接调用。"""
    return DbViewAdapter(settings, fetcher=fetcher, view=view).read(period)


__all__ = [
    "DbViewAdapter",
    "DbViewError",
    "DbViewSource",
    "build_select_sql",
    "read_view_charge_records",
]
