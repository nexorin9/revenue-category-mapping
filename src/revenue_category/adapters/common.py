"""三形态共用的行构造器。

视图 / 文件 / 接口只负责「把外部一行取出来」，字段命名、金额精度、账期校验、
弱键标记和脏行原因统一在这里收口。这样 conformance 才是同一套逻辑的逐一比对，
而不是三条各自实现后碰巧字段相等。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from revenue_category.adapters.base import (
    AdapterRowError,
    AdapterSchemaError,
    ChargeRecord,
    DIRECTION_REVERSAL,
    DIRECTION_REVENUE,
    RowIssue,
    parse_amount,
)
from revenue_category.adapters.fieldmap import FieldMapping, INTERNAL_FIELDS, REQUIRED_FIELDS

#: 超长项目名：完整原文保留在 ChargeRecord / source_ref 指向的原始行，
#: 判定依据片段只取前 N 字，避免一行脏名把整份依据栏撑爆。
EVIDENCE_MAX_CHARS = 120


@dataclass
class AdapterResult:
    """任一取数形态读取后的统一结果。"""

    records: list[ChargeRecord] = field(default_factory=list)
    dirty_rows: list[RowIssue] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    total_rows: int = 0


def text_of(value: Any, *, warnings: list[str] | None = None, source_ref: str = "") -> str:
    """把外部单元格转成文本；bytes 按 UTF-8 → GB18030 兜底并告警。"""
    if value is None:
        return ""
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8").strip()
        except UnicodeDecodeError:
            try:
                text = value.decode("gb18030").strip()
            except UnicodeDecodeError as exc:  # pragma: no cover - 双编码都失败极罕见
                raise AdapterRowError(f"文本既非 UTF-8 也非 GB18030：{value!r}", affected=source_ref) from exc
            if warnings is not None:
                warnings.append(f"{source_ref} 非 UTF-8 文本已按 GB18030 兜底解码，生僻字原样保留")
            return text
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def row_as_mapping(row: Any) -> dict[str, Any]:
    """接受 dict、带 keys() 的游标行、具名对象三类外部行。"""
    if isinstance(row, Mapping):
        return dict(row)
    keys = getattr(row, "keys", None)
    if callable(keys):
        return {key: row[key] for key in keys()}
    if hasattr(row, "__dict__"):
        return dict(vars(row))
    raise AdapterRowError(f"无法识别的行结构：{type(row).__name__}")


def check_schema(columns: set[str] | list[str], mapping: FieldMapping, *, affected: str) -> None:
    """结构性校验：缺必需外列直接报错并点名，不静默跳列。"""
    available = set(columns)
    missing_external = [
        external
        for internal in REQUIRED_FIELDS
        for external, target in mapping.external_to_internal.items()
        if target == internal and external not in available
    ]
    if missing_external:
        raise AdapterSchemaError(
            f"缺少必需字段 {'、'.join(missing_external)}（形态 {mapping.source}，实际字段 {'、'.join(sorted(available))}）",
            affected=affected,
        )


def map_row(mapping: FieldMapping, row: Any) -> dict[str, Any]:
    """外部行 → 内部字段字典。未在映射表里的字段一律不进内部契约。"""
    raw = row_as_mapping(row)
    mapped: dict[str, Any] = {}
    for external, internal in mapping.external_to_internal.items():
        if internal in INTERNAL_FIELDS and internal not in mapped and external in raw:
            mapped[internal] = raw[external]
    for name in INTERNAL_FIELDS:
        mapped.setdefault(name, None)
    return mapped


def build_charge_record(
    mapped: Mapping[str, Any],
    *,
    index: int,
    period: str,
    mapping: FieldMapping,
    warnings: list[str] | None = None,
    check_period: bool = True,
) -> ChargeRecord:
    """内部字段字典 → ``ChargeRecord``。单行失败抛 ``AdapterRowError``。"""
    warn = warnings if warnings is not None else []
    ref_raw = mapped.get("source_ref")
    source_ref = text_of(ref_raw, warnings=warn, source_ref=f"row:{index:05d}") or f"row:{index:05d}"

    values = {
        field_name: text_of(mapped.get(field_name), warnings=warn, source_ref=source_ref)
        for field_name in INTERNAL_FIELDS
        if field_name != "amount"
    }

    missing: list[str] = []
    for internal in REQUIRED_FIELDS:
        if internal == "amount":
            if mapped.get("amount") is None or str(mapped.get("amount")).strip() == "":
                missing.append(next(
                    (ext for ext, tgt in mapping.external_to_internal.items() if tgt == "amount"),
                    "amount",
                ))
        elif not values.get(internal):
            missing.append(next(
                (ext for ext, tgt in mapping.external_to_internal.items() if tgt == internal),
                internal,
            ))
    if missing:
        raise AdapterRowError(f"缺少必填值 {'、'.join(missing)}", affected=source_ref)

    row_period = values["period"]
    if check_period and row_period != period:
        raise AdapterRowError(
            f"账期不符：数据为 {row_period}，批次为 {period}", affected=source_ref
        )

    try:
        amount = parse_amount(mapped.get("amount"))
    except (ValueError, ArithmeticError) as exc:
        raise AdapterRowError(str(exc), affected=source_ref) from exc
    direction = values.get("direction") or (
        DIRECTION_REVERSAL if amount < 0 else DIRECTION_REVENUE
    )

    try:
        record = ChargeRecord(
            period=row_period,
            dept_code=values.get("dept_code", ""),
            dept_name=values.get("dept_name", ""),
            item_code=values.get("item_code", ""),
            item_name=values.get("item_name", ""),
            amount=amount,
            direction=direction,
            charge_time=values.get("charge_time", ""),
            source_ref=source_ref,
        )
    except (ValidationError, ValueError) as exc:
        raise AdapterRowError(str(exc), affected=source_ref) from exc

    if record.weak_key:
        warn.append(f"{record.source_ref} 缺收费项目编码：按科室 + 项目名弱键处理")
    if not record.dept_code and not record.dept_name:
        warn.append(f"{record.source_ref} 缺科室信息：同名跨科室消歧对本行不可用")
    if len(record.item_name) > EVIDENCE_MAX_CHARS:
        warn.append(
            f"{record.source_ref} 项目名超长（{len(record.item_name)} 字）：完整原文保留，判定依据只取前 {EVIDENCE_MAX_CHARS} 字"
        )
    return record


def collect_row(
    result: AdapterResult,
    row: Any,
    *,
    index: int,
    period: str,
    mapping: FieldMapping,
    check_period: bool = True,
) -> None:
    """把一行归入 records 或 dirty_rows，保证输入行数守恒。"""
    raw = row_as_mapping(row)
    mapped = map_row(mapping, raw)
    fallback_ref = text_of(mapped.get("source_ref")) or f"row:{index:05d}"
    try:
        result.records.append(
            build_charge_record(
                mapped,
                index=index,
                period=period,
                mapping=mapping,
                warnings=result.warnings,
                check_period=check_period,
            )
        )
    except AdapterRowError as exc:
        result.dirty_rows.append(
            RowIssue(
                source_ref=exc.affected or fallback_ref,
                reason=str(exc),
                raw={k: text_of(v) for k, v in raw.items()},
                code=exc.code,
            )
        )


__all__ = [
    "EVIDENCE_MAX_CHARS",
    "AdapterResult",
    "build_charge_record",
    "check_schema",
    "collect_row",
    "map_row",
    "row_as_mapping",
    "text_of",
]
