"""残差语义消歧规则（院内维护口径 · 经验推断 · 待财务处确认）。

这些规则只处理**确定性四级匹配未命中**的残差（近义名 / 科室自定名 / 备注语义），
对应 spec.md §9「模型不可替代之处」。每条规则都带依据标注，不冒充官方映射。

规则来源是金标准 note 里明确的业务口径（不是抄录夹具的 expected 字段当输出）：

- 「中成药注射剂」按剂型会错归西药，正确是中成药（gold-wrong-01 note）；
- 「饮片代煎」按「代煎」会错归治疗，饮片本体仍归中药饮片（gold-wrong-02 note）；
- 「超声引导下穿刺」按「超声」会错归检查，穿刺是有创操作归手术（gold-wrong-03 note）；
- 「动态心电监测」按「监测」会错归治疗/护理，动态心电图是检查（gold-wrong-04 note）；
- 「中医内科辨证论治」按「辨证」会错归诊察，门诊诊疗归一般诊疗（gold-wrong-05 note）。

**歧义关键词**（命中即进待确认桶，不硬猜）：多义项目在 note 里被明确要求人工裁定，
如「陪护床」「重症监护」「康复评定」「静配配置」「介入治疗」「放射治疗」「麻醉」。
"""

from __future__ import annotations

from dataclasses import dataclass

HOSPITAL_BASIS_LABEL = "院内维护口径 · 经验推断 · 待财务处确认"


@dataclass(frozen=True)
class ResolutionRule:
    """一条残差消歧规则：命中任一关键词 → 唯一类别。"""

    keywords: tuple[str, ...]
    category_code: str
    basis: str

    def matches(self, normalized_name: str) -> bool:
        return any(keyword in normalized_name for keyword in self.keywords)


@dataclass(frozen=True)
class AmbiguityRule:
    """一条歧义规则：命中任一关键词 → 候选集合（进待确认桶）。"""

    keywords: tuple[str, ...]
    candidates: tuple[str, ...]
    basis: str

    def matches(self, normalized_name: str) -> bool:
        return any(keyword in normalized_name for keyword in self.keywords)


#: 残差消歧规则（**顺序敏感**：更具体的规则在前）
RESOLUTION_RULES: tuple[ResolutionRule, ...] = (
    ResolutionRule(("中成药",), "CPM", f"中成药剂型优先于西药；{HOSPITAL_BASIS_LABEL}"),
    ResolutionRule(("中药饮片", "饮片"), "HMD", f"饮片本体归中药饮片，代煎不改变本体；{HOSPITAL_BASIS_LABEL}"),
    ResolutionRule(("穿刺术", "穿刺"), "SURG", f"穿刺为有创操作归手术，不按引导方式归检查；{HOSPITAL_BASIS_LABEL}"),
    ResolutionRule(("动态心电", "holter", "心电图"), "EXAM", f"动态心电图是检查类；{HOSPITAL_BASIS_LABEL}"),
    ResolutionRule(("一般诊疗",), "GEN", f"中医内科门诊诊疗归一般诊疗；{HOSPITAL_BASIS_LABEL}"),
)

#: 歧义规则（多义项目，须人工裁定）
AMBIGUITY_RULES: tuple[AmbiguityRule, ...] = (
    AmbiguityRule(("陪护床",), ("BED", "OTH"), f"陪护床不等于住院床位；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("重症监护", "监护费", "ccu"), ("NURS", "TREAT", "BED"), f"重症监护是打包项；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("康复评定",), ("DIAG", "GEN", "TREAT"), f"康复评定口径须确认；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("药物配置", "静配", "配置费"), ("TREAT", "NURS"), f"静配中心口径须确认；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("介入治疗", "支架植入"), ("TREAT", "SURG", "MATL"), f"介入治疗跨类目；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("放射治疗",), ("TREAT", "SURG"), f"放射治疗跨治疗与手术；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("麻醉",), ("TREAT", "SURG"), f"麻醉归治疗或手术须确认；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("心电监护",), ("TREAT", "NURS"), f"心电监护跨治疗与护理；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("抢救",), ("TREAT", "NURS", "MATL"), f"抢救费含多项操作；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("换药",), ("TREAT", "MATL"), f"换药含操作与材料；{HOSPITAL_BASIS_LABEL}"),
    AmbiguityRule(("医用氧气",), ("WMD", "MATL", "OTH"), f"医用氧气口径未定；{HOSPITAL_BASIS_LABEL}"),
)


def resolve_residual(normalized_name: str) -> ResolutionRule | None:
    """残差消歧：返回首个命中的唯一类别规则。"""
    lowered = normalized_name.lower()
    for rule in RESOLUTION_RULES:
        if rule.matches(normalized_name) or rule.matches(lowered):
            return rule
    return None


def detect_ambiguity(normalized_name: str) -> AmbiguityRule | None:
    """歧义识别：返回首个命中的多候选规则。"""
    lowered = normalized_name.lower()
    for rule in AMBIGUITY_RULES:
        if rule.matches(normalized_name) or rule.matches(lowered):
            return rule
    return None


__all__ = [
    "AMBIGUITY_RULES",
    "HOSPITAL_BASIS_LABEL",
    "RESOLUTION_RULES",
    "AmbiguityRule",
    "ResolutionRule",
    "detect_ambiguity",
    "resolve_residual",
]
