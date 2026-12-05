"""三形态字段映射表：视图列名 / 文件表头 / 接口 JSON key → 内部字段。

三种取数形态（任务 28/29/30）产出同一个 ``ChargeRecord``，靠的就是这三张映射表。
映射表可配置、可版本化：院内改了视图列名或接口字段，只需改映射表，不动适配器代码。

字段规范（spec.md §2）：
    内部字段 = period / dept_code / dept_name / item_code / item_name /
               amount / direction / charge_time / source_ref
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

#: 内部字段全集（唯一契约，与 adapters.base.ChargeRecord 对齐）
INTERNAL_FIELDS: tuple[str, ...] = (
    "period",
    "dept_code",
    "dept_name",
    "item_code",
    "item_name",
    "amount",
    "direction",
    "charge_time",
    "source_ref",
)

#: 必填内部字段（缺一即报错）
REQUIRED_FIELDS: tuple[str, ...] = ("period", "item_name", "amount")

# 三形态各自的外名 → 内部字段
VIEW_COLUMNS: dict[str, str] = {
    "账期": "period",
    "科室编码": "dept_code",
    "科室名称": "dept_name",
    "收费项目编码": "item_code",
    "收费项目名称": "item_name",
    "金额": "amount",
    "方向": "direction",
    "收费时间": "charge_time",
    "原始行标识": "source_ref",
}

FILE_HEADERS: dict[str, str] = {
    "账期": "period",
    "科室编码": "dept_code",
    "科室名称": "dept_name",
    "收费项目编码": "item_code",
    "收费项目名称": "item_name",
    "金额": "amount",
    "方向": "direction",
    "收费时间": "charge_time",
    "source_ref": "source_ref",
    "原始行标识": "source_ref",
}

API_KEYS: dict[str, str] = {
    "period": "period",
    "deptCode": "dept_code",
    "deptName": "dept_name",
    "itemCode": "item_code",
    "itemName": "item_name",
    "amount": "amount",
    "direction": "direction",
    "chargeTime": "charge_time",
    "sourceRef": "source_ref",
}

MAPPINGS: dict[str, dict[str, str]] = {
    "view": VIEW_COLUMNS,
    "file": FILE_HEADERS,
    "api": API_KEYS,
}


def mapping_version() -> str:
    """映射表版本号 = sha256(三张表内容)，可复算。"""
    blob = json.dumps(MAPPINGS, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class FieldMapping:
    """某形态的字段映射。"""

    source: str
    external_to_internal: dict[str, str]

    @property
    def internal_to_external(self) -> dict[str, str]:
        return {internal: external for external, internal in self.external_to_internal.items()}

    def required_external(self) -> list[str]:
        """返回必填字段在该形态下的外名清单。"""
        reverse = self.internal_to_external
        return [reverse[f] for f in REQUIRED_FIELDS if f in reverse]


def get_mapping(source: str) -> FieldMapping:
    """按形态取映射表。``source`` ∈ {view, file, api}，其他值报错。"""
    if source not in MAPPINGS:
        raise ValueError(f"未知取数形态 {source!r}，可用：{sorted(MAPPINGS)}")
    return FieldMapping(source=source, external_to_internal=dict(MAPPINGS[source]))


__all__ = [
    "API_KEYS",
    "FILE_HEADERS",
    "INTERNAL_FIELDS",
    "MAPPINGS",
    "REQUIRED_FIELDS",
    "VIEW_COLUMNS",
    "FieldMapping",
    "get_mapping",
    "mapping_version",
]
