"""14 类口径字典树的数据模型（task 4）。

源产品证据 ``github_ref/codeseeker/src/trie/models.py``：

- ``Category``：min/max 区间 + assignable 标记 + 父子路径；
- ``InstructionalNote``：includes/excludes1/excludes2/use_additional_code/code_first/code_also。

本轮把节点语义从「ICD 编码区间」改为「结算清单 14 类费用口径」，把
``InstructionalNote`` 的排除/附加字段改写为院内口径字段：

    applies_to / excludes / requires_dept / tie_break / basis_ref

本模块只做**数据模型与版本号算法**，不加载数据（catalog 由 id 18、加载器由 id 19 承担）。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class NodeRule:
    """节点附带规则：院内口径的排除/附加/消歧条件，每条可挂依据引用。"""

    applies_to: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()
    requires_dept: tuple[str, ...] = ()
    tie_break: str = ""
    basis_ref: str = ""

    def __post_init__(self) -> None:
        # 反序列化往返时 asdict() 会把 tuple 变成 list，这里归一回 tuple，保证往返相等
        object.__setattr__(self, "applies_to", tuple(self.applies_to))
        object.__setattr__(self, "excludes", tuple(self.excludes))
        object.__setattr__(self, "requires_dept", tuple(self.requires_dept))

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CategoryNode:
    """14 类口径树的一个节点。

    ``parent_code`` 为空表示根节点（14 类扁平闭集，每个都是顶层节点；
    保留 parent_code 供院内将来细分二级口径，路径反查走父子遍历）。
    """

    code: str
    name: str
    aliases: tuple[str, ...] = ()
    effective_from: str = ""
    effective_to: str = ""
    rule: NodeRule = field(default_factory=NodeRule)
    parent_code: str = ""

    def __post_init__(self) -> None:
        # 反序列化往返时把 list 归一回 tuple，dict 规则归一回 NodeRule
        object.__setattr__(self, "aliases", tuple(self.aliases))
        if isinstance(self.rule, dict):
            object.__setattr__(self, "rule", NodeRule(**self.rule))

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "aliases": list(self.aliases),
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "rule": self.rule.as_dict(),
            "parent_code": self.parent_code,
        }


@dataclass(frozen=True)
class DictionaryVersion:
    """一棵口径树 + 版本元数据。

    ``version_id = sha256(树内容 + 版本元数据)``，同内容同版本号、可复算。
    版本维度 = 统筹区 × 口径批次 × 生效期。
    """

    nodes: tuple[CategoryNode, ...]
    region: str = ""
    batch: str = ""
    effective_period: str = ""
    version_id: str = ""

    def __post_init__(self) -> None:
        if not self.version_id:
            object.__setattr__(self, "version_id", self.compute_version())

    def _payload(self) -> dict[str, Any]:
        return {
            "nodes": [n.as_dict() for n in self.nodes],
            "region": self.region,
            "batch": self.batch,
            "effective_period": self.effective_period,
        }

    def compute_version(self) -> str:
        blob = json.dumps(self._payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]

    @property
    def by_code(self) -> dict[str, CategoryNode]:
        return {n.code: n for n in self.nodes}

    def path_of(self, code: str) -> tuple[str, ...]:
        """路径反查：从根到该节点的编码路径。只做父子遍历，不做图算法。"""
        index = self.by_code
        if code not in index:
            return ()
        chain: list[str] = []
        seen: set[str] = set()
        current = code
        while current and current in index and current not in seen:
            seen.add(current)
            chain.append(current)
            current = index[current].parent_code
        return tuple(reversed(chain))


__all__ = ["CategoryNode", "DictionaryVersion", "NodeRule"]
