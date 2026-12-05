"""assign 段（task 23）：受限收敛为唯一归属或显式拒判（越界输出判无效）。

源证据 ``github_ref/codeseeker/src/agents/assign_agent.py::StructuredAssignAgent``
（guided_regex = CODE_LIST，强制只能吐合法编码列表）与 AssignAgent.parser。融合后：
- 候选唯一且规则通过 → confirmed；
- 候选多或规则存疑 → ambiguous；
- 越界或不可判定 → rejected。

结构化输出校验器：category_code 须在 14 类树内；evidence_span 起止须落在 item_name
原文范围内且非空；confidence ∈ [0,1]。校验失败 → 记为无效输出、计入拒判率，
**不猜类别**、不落「其他」兜底。
"""

from __future__ import annotations

from dataclasses import dataclass

from revenue_category.dictionary.catalog import CATEGORY_BY_CODE, is_closed_set_category
from revenue_category.pipeline.base import Stage
from revenue_category.pipeline.verify import VerifyOutput

STATE_CONFIRMED = "confirmed"
STATE_AMBIGUOUS = "ambiguous"
STATE_REJECTED = "rejected"


@dataclass(frozen=True)
class AssignOutput:
    """assign 段结构化产出（受 schema 约束）。"""

    state: str
    category_code: str | None = None
    confidence: float = 0.0
    evidence_span: tuple[int, int] | None = None
    alternatives: tuple[dict[str, object], ...] = ()
    invalid_output: bool = False
    reason: str = ""

    def as_dict(self):
        return {
            "state": self.state,
            "category_code": self.category_code,
            "confidence": self.confidence,
            "evidence_span": list(self.evidence_span) if self.evidence_span else None,
            "alternatives": list(self.alternatives),
            "invalid_output": self.invalid_output,
            "reason": self.reason,
        }


def validate_output(
    *,
    category_code: str | None,
    confidence: float,
    evidence_span: tuple[int, int] | None,
    item_name: str,
) -> tuple[bool, str]:
    """结构化输出二次校验。返回 (是否有效, 失效原因)。"""
    if not category_code or not is_closed_set_category(category_code):
        return False, f"category_code 越界：{category_code!r} 不在 14 类闭集内"
    if not (0.0 <= confidence <= 1.0):
        return False, f"confidence 越界：{confidence} 不在 [0,1]"
    if evidence_span is None:
        return False, "缺依据片段：evidence_span 为空"
    start, end = evidence_span
    if start < 0 or end > len(item_name) or start >= end:
        return False, f"evidence_span 越界：{evidence_span} 不在项目名 [{0},{len(item_name)}) 内"
    return True, ""


class AssignStage(Stage[AssignOutput]):
    name = "assign"

    def run(
        self,
        source_ref: str,
        *,
        verify: VerifyOutput,
        item_name: str = "",
        category_code: str | None = None,
        confidence: float = 0.6,
        evidence_span: tuple[int, int] | None = None,
    ) -> tuple[str, AssignOutput]:
        # 状态分支
        if verify.state == "rejected":
            return "verify 判 rejected，assign 显式拒判", AssignOutput(state=STATE_REJECTED, reason=verify.doubt_reason)
        if verify.state == "ambiguous" and not verify.tie_break_winner:
            alts = tuple(
                {"category_code": v.get("code"), "rule_basis": v.get("basis", "")}
                for v in verify.verdicts
                if v.get("result") == "pass"
            )
            return (
                "多候选，列 alternatives 供人工裁定",
                AssignOutput(state=STATE_AMBIGUOUS, alternatives=alts, reason=verify.doubt_reason or "多候选"),
            )

        # 唯一归属（verify.resolved 或 tie_break_winner）
        code = verify.tie_break_winner or category_code
        if code is None and verify.verdicts:
            passes = [v for v in verify.verdicts if v.get("result") == "pass"]
            if len(passes) == 1:
                code = str(passes[0].get("code"))

        # 越界校验：校验失败 → 无效输出 + 拒判
        ok, reason = validate_output(
            category_code=code,
            confidence=confidence,
            evidence_span=evidence_span,
            item_name=item_name,
        )
        if not ok:
            return (
                f"输出校验失败（{reason}），记无效输出并计入拒判率",
                AssignOutput(state=STATE_REJECTED, invalid_output=True, reason=reason),
            )
        cat = CATEGORY_BY_CODE[code]  # type: ignore[index]
        return (
            f"唯一归属 {code} 且依据有效",
            AssignOutput(
                state=STATE_CONFIRMED,
                category_code=code,  # type: ignore[arg-type]
                confidence=confidence,
                evidence_span=evidence_span,
            ),
        )


__all__ = [
    "STATE_AMBIGUOUS",
    "STATE_CONFIRMED",
    "STATE_REJECTED",
    "AssignOutput",
    "AssignStage",
    "validate_output",
]
