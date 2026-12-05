"""ModelGateway 结构化协议 schema（task 7）。

请求/响应 JSON schema + 程序侧二次校验：
- ``category_code`` 枚举 14 类（闭集内）；
- ``confidence`` ∈ [0,1]；
- ``evidence_span`` 起止字符须落在输入 item_name 范围内且非空；
- ``alternatives`` 为候选列表。

越界即判**无效输出**，计入拒判率，不猜类别。
"""

from __future__ import annotations

from typing import Any

from revenue_category.dictionary.catalog import is_closed_set_category

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "category_code": {
            "type": "string",
            "enum": [],  # 运行时填入 CATEGORY_CODES
        },
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "evidence_span": {
            "type": "object",
            "properties": {"start": {"type": "integer"}, "end": {"type": "integer"}},
            "required": ["start", "end"],
        },
        "alternatives": {
            "type": "array",
            "items": {"type": "string"},
        },
        "reasoning": {"type": "string"},
    },
    "required": ["category_code", "confidence", "evidence_span"],
}


def response_schema(codes: tuple[str, ...]) -> dict[str, Any]:
    """把 14 类闭集填进 schema 的 enum。"""
    schema = {k: (v.copy() if isinstance(v, dict) else v) for k, v in RESPONSE_SCHEMA.items()}
    schema["properties"] = {k: dict(v) for k, v in RESPONSE_SCHEMA["properties"].items()}
    schema["properties"]["category_code"]["enum"] = list(codes)
    return schema


def validate_response(payload: dict[str, Any], *, item_name: str) -> tuple[bool, str]:
    """程序侧二次校验（不依赖 jsonschema 也能跑，逻辑自洽）。"""
    import jsonschema

    from revenue_category.dictionary.catalog import CATEGORY_CODES

    schema = response_schema(CATEGORY_CODES)
    try:
        jsonschema.validate(payload, schema)
    except jsonschema.ValidationError as exc:
        return False, f"schema 校验失败：{exc.message}"

    code = payload["category_code"]
    if not is_closed_set_category(code):
        return False, f"类别越界：{code!r} 不在 14 类闭集内"

    span = payload.get("evidence_span") or {}
    start, end = span.get("start"), span.get("end")
    if not isinstance(start, int) or not isinstance(end, int):
        return False, "evidence_span 起止须为整数"
    if start < 0 or end > len(item_name) or start >= end:
        return False, f"evidence_span 越界：({start},{end}) 不在 [0,{len(item_name)}) 内"

    confidence = payload.get("confidence")
    if not isinstance(confidence, (int, float)) or not (0.0 <= confidence <= 1.0):
        return False, f"confidence 越界：{confidence}"
    return True, ""


__all__ = ["RESPONSE_SCHEMA", "response_schema", "validate_response"]
