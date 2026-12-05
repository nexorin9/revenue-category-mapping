"""14 类官方口径的元数据补强：生效期、结构化 basis_ref、别名唯一性校验。

task 18 要求每类挂 code / 官方中文名 / 生效期 / basis_ref（文件 + 文号 + 条款），
别名须唯一归属一类。为**不改动** ``catalog.py`` 的 ``CATEGORIES`` 与版本算法
（``b9a59bbe64a2334d`` 已被 task 1/3 的产物与夹具固化），本模块以旁挂字典的方式
提供这些元数据，供加载器（id 19）与测试取用。
"""

from __future__ import annotations

from dataclasses import dataclass

from revenue_category.dictionary.catalog import (
    ALIAS_TO_CATEGORY,
    CATEGORIES,
    CATEGORY_BY_CODE,
    CATEGORY_CODES,
    OFFICIAL_BASIS,
)

#: 官方口径生效期。医保办发〔2021〕34 号修订版自发布起执行；院内对齐到统一账期起点。
OFFICIAL_EFFECTIVE_FROM = "2021-09-06"


@dataclass(frozen=True)
class BasisRef:
    """依据引用三要素：文件 + 文号 + 条款。"""

    file: str
    document_no: str
    clause: str

    def as_text(self) -> str:
        return f"{self.file}（{self.document_no}）{self.clause}"


#: 每类官方依据（官方 14 类同源：结算清单填写规范 + 医保办发〔2021〕34 号）
OFFICIAL_BASIS_REF = BasisRef(
    file="domain/dictionaries/医保结算清单字段规范.md",
    document_no="医保办发〔2021〕34 号",
    clause="§1 医疗收费信息 / 14 类费用",
)

#: 院内对照行的依据标注（不冒充官方映射，spec.md §6 风险表）
HOSPITAL_BASIS_LABEL = "院内维护口径 · 经验推断 · 待财务处确认"


def category_meta(code: str) -> dict[str, str]:
    """返回某类的元数据：code / name / effective_from / basis_ref 及三要素。"""
    cat = CATEGORY_BY_CODE[code]
    return {
        "code": cat.code,
        "name": cat.name,
        "effective_from": OFFICIAL_EFFECTIVE_FROM,
        "effective_to": "",
        "basis_ref": OFFICIAL_BASIS,
        "basis_file": OFFICIAL_BASIS_REF.file,
        "basis_document_no": OFFICIAL_BASIS_REF.document_no,
        "basis_clause": OFFICIAL_BASIS_REF.clause,
    }


def all_category_meta() -> list[dict[str, str]]:
    return [category_meta(code) for code in CATEGORY_CODES]


def alias_conflicts() -> dict[str, list[str]]:
    """返回映射到多个类别的别名（应为空集）。

    ``catalog.ALIAS_TO_CATEGORY`` 是覆盖式写入，这里从 category.aliases 重新统计，
    才能发现两个类目声明同一别名的情况。
    """
    seen: dict[str, set[str]] = {}
    for cat in CATEGORIES:
        for alias in cat.aliases:
            seen.setdefault(alias, set()).add(cat.code)
    return {alias: sorted(codes) for alias, codes in seen.items() if len(codes) > 1}


__all__ = [
    "BasisRef",
    "HOSPITAL_BASIS_LABEL",
    "OFFICIAL_BASIS_REF",
    "OFFICIAL_EFFECTIVE_FROM",
    "all_category_meta",
    "alias_conflicts",
    "category_meta",
]
