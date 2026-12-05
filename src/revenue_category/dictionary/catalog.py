"""14 类官方口径名录（《医疗保障基金结算清单填写规范》· 医疗收费信息分区）。

依据
----
``domain/dictionaries/医保结算清单字段规范.md`` §1「数据指标分区」医疗收费信息（98 项）：

    14 类费用（床位/诊察/检查/化验/治疗/手术/护理/卫生材料/西药/中药饮片/
    中成药/一般诊疗/挂号/其他）

该节转引 ``domain/corpus/settlement/settlement_list_34_医疗保障基金结算清单及填写规范修订版.pdf``
（**医保办发〔2021〕34 号**），属官方口径，本模块只做**照抄级**落地：

- 类别名必须与官方 14 类一致，**不得自造**（spec.md R2）。
- 类别集合是**闭集**：不在闭集内的类别一律拒判（R1）。
- 别名集是院内口语到官方类目的桥，**别名必须唯一归属一类**（R1 配套）。

别名集本身是院内约定，不是官方口径；逐条院内「收费项目 → 14 类」对照由
``hospital_map.csv`` 承载，那里每一行都标了「院内维护口径 · 经验推断 · 待财务处确认」。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

#: 官方依据引用（文件 + 文号 + 条款），供每条结论回指
OFFICIAL_BASIS = (
    "domain/dictionaries/医保结算清单字段规范.md §1 医疗收费信息"
    "（转引 医保办发〔2021〕34 号《医疗保障基金结算清单及填写规范修订版》）"
)

#: 官方类目一律以官方 14 类名称为准；「其他」是闭集里的一个真实类目，
#: 但**不得**被当作匹配失败的兜底（见 spec.md R8 与 match 阶段的歧义处理）。
OTHER_CATEGORY_CODE = "OTH"


@dataclass(frozen=True)
class CategoryDef:
    """一个 14 类口径节点的静态定义。"""

    code: str
    name: str
    aliases: tuple[str, ...]
    basis_ref: str = OFFICIAL_BASIS

    def as_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "name": self.name,
            "aliases": list(self.aliases),
            "basis_ref": self.basis_ref,
        }


#: 14 类官方名录，顺序与官方清单一致
CATEGORIES: tuple[CategoryDef, ...] = (
    CategoryDef("BED", "床位", ("床位费", "普通床位费", "病房床位费")),
    CategoryDef("DIAG", "诊察", ("诊察费", "诊查费", "查房费", "医事诊察费")),
    CategoryDef("EXAM", "检查", ("检查费", "影像检查费", "超声检查费")),
    CategoryDef("LAB", "化验", ("化验费", "检验费", "病理检查费")),
    CategoryDef("TREAT", "治疗", ("治疗费", "治疗操作费", "介入治疗费")),
    CategoryDef("SURG", "手术", ("手术费", "手术操作费")),
    CategoryDef("NURS", "护理", ("护理费", "护理操作费")),
    CategoryDef("MATL", "卫生材料", ("卫生材料费", "材料费", "耗材费")),
    CategoryDef("WMD", "西药", ("西药费", "西药费（甲类）", "西药材料费")),
    CategoryDef("HMD", "中药饮片", ("中药饮片费", "饮片费")),
    CategoryDef("CPM", "中成药", ("中成药费", "中成药材料费")),
    CategoryDef("GEN", "一般诊疗", ("一般诊疗费", "一般诊疗服务费")),
    CategoryDef("REG", "挂号", ("挂号费", "挂号诊疗费")),
    CategoryDef(OTHER_CATEGORY_CODE, "其他", ("其他费用",)),
)

CATEGORY_BY_CODE: dict[str, CategoryDef] = {c.code: c for c in CATEGORIES}
CATEGORY_BY_NAME: dict[str, CategoryDef] = {c.name: c for c in CATEGORIES}

#: 别名 → 类别码。别名必须唯一归属一类，别名冲突在字典自校验里会被拒（见 id 19）。
ALIAS_TO_CATEGORY: dict[str, str] = {}
for _cat in CATEGORIES:
    for _alias in _cat.aliases:
        ALIAS_TO_CATEGORY[_alias] = _cat.code

#: 14 类闭集（供 schema / 判定内核做「类别是否在树内」校验）
CATEGORY_CODES: tuple[str, ...] = tuple(c.code for c in CATEGORIES)
CATEGORY_NAMES: tuple[str, ...] = tuple(c.name for c in CATEGORIES)


def _compute_version() -> str:
    """口径版本号 = sha256(树内容 + 版本元数据)。

    同内容同版本号——这是「跨月可复算对拍」的前提（spec.md §8 权威数据源与实体绑定）。
    """
    payload = {
        "categories": [c.as_dict() for c in CATEGORIES],
        "basis_ref": OFFICIAL_BASIS,
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


#: 当前口径版本号（16 位短哈希，便于在 manifest 与报告里肉眼核对）
DICTIONARY_VERSION = _compute_version()[:16]


def category_of_alias(name: str) -> CategoryDef | None:
    """按别名精确查类目；查不到返回 ``None``（**不兜底「其他」**）。"""
    code = ALIAS_TO_CATEGORY.get(name.strip())
    return CATEGORY_BY_CODE.get(code) if code else None


def category_by_code(code: str) -> CategoryDef | None:
    """按类别码查类目。"""
    return CATEGORY_BY_CODE.get(code.strip())


def is_closed_set_category(code: str) -> bool:
    """判断类别码是否落在 14 类闭集内。"""
    return code.strip() in CATEGORY_BY_CODE
