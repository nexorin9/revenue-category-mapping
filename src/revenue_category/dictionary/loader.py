"""字典加载器与自校验（task 19）。

源产品证据 ``github_ref/codeseeker/src/trie/connectors/cms.py::download_cms_icd_version``
（按月份更新标记挑最新版）。本轮改写成院内口径字典的版本选择：

- 版本维度 = 统筹区 × 口径批次 × 生效期；
- ``version_id = sha256(树内容 + 版本元数据)``；
- 四类自校验：闭集完整性、别名冲突、版本号稳定、basis_ref 齐全；
- **版本不匹配拒绝**：批次声明的 version_id 与实际不一致时拒绝该批次并列出可用版本，
  不静默换版本（spec.md §6 口径换版风险）。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from revenue_category.dictionary.catalog import (
    CATEGORIES,
    CATEGORY_CODES,
    DICTIONARY_VERSION,
)
from revenue_category.dictionary.catalog_meta import (
    alias_conflicts,
    category_meta,
)
from revenue_category.dictionary.model import CategoryNode, DictionaryVersion, NodeRule

DEFAULT_HOSPITAL_MAP = Path(__file__).resolve().parent / "hospital_map.csv"


class DictionaryValidationError(ValueError):
    """字典自校验失败。"""


class VersionMismatchError(DictionaryValidationError):
    """批次声明版本与加载版本不一致。"""

    def __init__(self, declared: str, actual: str, available: list[str]) -> None:
        self.declared = declared
        self.actual = actual
        self.available = available
        super().__init__(
            f"字典版本不匹配：批次声明 {declared!r}，实际加载 {actual!r}。"
            f"可用版本：{', '.join(available)}。不自动换版本，请财务主管确认口径后重跑。"
        )


@dataclass(frozen=True)
class LoadedDictionary:
    """加载完成的口径字典。"""

    version: DictionaryVersion
    closed_set_version: str  # catalog 固化的 b9a59bbe64a2334d
    hospital_rows: tuple[dict[str, str], ...] = ()

    @property
    def version_id(self) -> str:
        return self.closed_set_version


def _build_nodes() -> tuple[CategoryNode, ...]:
    nodes: list[CategoryNode] = []
    for cat in CATEGORIES:
        meta = category_meta(cat.code)
        nodes.append(
            CategoryNode(
                code=cat.code,
                name=cat.name,
                aliases=cat.aliases,
                effective_from=meta["effective_from"],
                rule=NodeRule(basis_ref=meta["basis_ref"]),
            )
        )
    return tuple(nodes)


def _read_hospital_map(path: str | Path) -> tuple[dict[str, str], ...]:
    rows: list[dict[str, str]] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        for raw in csv.DictReader(handle):
            rows.append({k: (v or "").strip() for k, v in raw.items()})
    return tuple(rows)


def load_dictionary(
    *,
    region: str = "",
    batch: str = "",
    effective_period: str = "",
    hospital_map_path: str | Path | None = None,
) -> LoadedDictionary:
    """加载 catalog + 别名 + 院内对照表，合并为一棵树并算版本号。"""
    nodes = _build_nodes()
    version = DictionaryVersion(
        nodes=nodes,
        region=region,
        batch=batch,
        effective_period=effective_period,
    )
    rows = _read_hospital_map(hospital_map_path or DEFAULT_HOSPITAL_MAP)
    loaded = LoadedDictionary(
        version=version,
        closed_set_version=DICTIONARY_VERSION,
        hospital_rows=rows,
    )
    validate(loaded)
    return loaded


def validate(loaded: LoadedDictionary) -> None:
    """四类自校验，任一不过抛 ``DictionaryValidationError``。"""
    # 1. 闭集完整性：14 类不多不少、无自造类别
    codes = tuple(n.code for n in loaded.version.nodes)
    if set(codes) != set(CATEGORY_CODES) or len(codes) != len(CATEGORY_CODES):
        raise DictionaryValidationError(
            f"14 类闭集不完整：期望 {len(CATEGORY_CODES)} 类，实际 {len(codes)} 类"
        )

    # 2. 别名冲突：同一别名不得映射到两类
    conflicts = alias_conflicts()
    if conflicts:
        raise DictionaryValidationError(f"别名冲突：{conflicts}")

    # 3. 版本号稳定：同内容同版本号、可复算
    if loaded.version.version_id != loaded.version.compute_version():
        raise DictionaryValidationError("版本号不稳定：version_id 与复算结果不一致")

    # 4. basis_ref 齐全：每节点都有依据引用
    missing = [n.code for n in loaded.version.nodes if not n.rule.basis_ref]
    if missing:
        raise DictionaryValidationError(f"节点缺少 basis_ref：{missing}")


def assert_version_compatible(declared: str | None, loaded: LoadedDictionary) -> None:
    """批次版本核对。``declared`` 为空表示不指定（用当前版本）；不一致时拒绝。"""
    if not declared:
        return
    actual = loaded.version_id
    if declared != actual:
        raise VersionMismatchError(declared, actual, available=[actual])


def available_versions(loaded: LoadedDictionary) -> list[str]:
    """返回当前可用版本清单（供报错提示）。"""
    return [loaded.version_id]


__all__ = [
    "DEFAULT_HOSPITAL_MAP",
    "DictionaryValidationError",
    "LoadedDictionary",
    "VersionMismatchError",
    "assert_version_compatible",
    "available_versions",
    "load_dictionary",
    "validate",
]
