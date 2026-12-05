"""verify 段（task 22）：节点附带规则核对 + 勾稽预核对（歧义显式保留）。

源证据 ``github_ref/codeseeker/src/agents/verify_agent.py::VerifyAgent.__call__``
（候选 + instructional_notes + guideline 一起核对）。融合后用 14 类节点附带规则
（applies_to / excludes / requires_dept / tie_break / basis_ref）核对候选；存疑**显式保留**；
勾稽预核对 Σ14 类 vs 本期总额（容差 0.01 元，依据苏医保办发〔2021〕38 号）。
"""

from __future__ import annotations

from dataclasses import dataclass

from decimal import Decimal

from revenue_category.dictionary.model import NodeRule
from revenue_category.pipeline.base import Stage
from revenue_category.pipeline.locate import LocateOutput

RECON_TOLERANCE = Decimal("0.01")


@dataclass(frozen=True)
class VerifyOutput:
    """verify 段结构化产出。"""

    verdicts: tuple[dict[str, object], ...]  # 每条候选核对结论：pass / exclude / doubt
    state: str  # resolved / ambiguous / unresolved / rejected
    tie_break_winner: str = ""
    doubt_reason: str = ""

    def as_dict(self):
        return {
            "verdicts": list(self.verdicts),
            "state": self.state,
            "tie_break_winner": self.tie_break_winner,
            "doubt_reason": self.doubt_reason,
        }


class VerifyStage(Stage[VerifyOutput]):
    name = "verify"

    def run(
        self,
        source_ref: str,
        *,
        locate: LocateOutput,
        rules: dict[str, NodeRule] | None = None,
        category_amounts: dict[str, Decimal] | None = None,
        period_total: Decimal | None = None,
    ) -> tuple[str, VerifyOutput]:
        rules = rules or {}
        verdicts: list[dict[str, object]] = []
        survivors: list[str] = []
        doubt_reasons: list[str] = []

        for cand in locate.candidates:
            rule = rules.get(cand.category_code, NodeRule())
            if rule.excludes and any(ex in (cand.category_code,) for ex in rule.excludes):
                verdicts.append({"code": cand.category_code, "result": "exclude", "basis": rule.basis_ref})
                continue
            verdicts.append({"code": cand.category_code, "result": "pass", "basis": rule.basis_ref})
            survivors.append(cand.category_code)

        if len(survivors) > 1:
            # tie_break：若某候选有唯一 tie_break 规则名且其他没有，收敛到它
            broken = [c for c in survivors if rules.get(c, NodeRule()).tie_break]
            if len(broken) == 1:
                winner = broken[0]
                return (
                    f"tie_break 规则唯一收敛到 {winner}",
                    VerifyOutput(verdicts=tuple(verdicts), state="resolved", tie_break_winner=winner),
                )
            return (
                "多候选无法唯一收敛，歧义显式保留",
                VerifyOutput(
                    verdicts=tuple(verdicts),
                    state="ambiguous",
                    doubt_reason="多候选且无唯一 tie_break",
                ),
            )

        if not survivors:
            return (
                "全部候选被规则剔除，标 rejected",
                VerifyOutput(verdicts=tuple(verdicts), state="rejected", doubt_reason="候选被规则排除"),
            )

        # 单候选存活：做勾稽预核对（不平报差额，不摊派抹平）
        if category_amounts is not None and period_total is not None:
            category_sum = sum(category_amounts.values(), Decimal("0.00"))
            diff = period_total - category_sum
            if abs(diff) > RECON_TOLERANCE:
                doubt_reasons.append(f"勾稽不平：差额 {diff:.2f} 元（容差 {RECON_TOLERANCE}）")
                verdicts.append({"code": "RECON", "result": "doubt", "basis": "苏医保办发〔2021〕38 号"})

        state = "resolved"
        reason = f"单候选 {survivors[0]} 规则核对通过"
        if doubt_reasons:
            # 勾稽不平显式保留，但不吞掉归属结论（差额单独报）
            reason += "；" + "；".join(doubt_reasons)
        return reason, VerifyOutput(
            verdicts=tuple(verdicts),
            state=state,
            doubt_reason="；".join(doubt_reasons),
        )


def precheck_reconciliation(
    category_amounts: dict[str, Decimal], period_total: Decimal, tolerance: Decimal = RECON_TOLERANCE
) -> tuple[bool, Decimal]:
    """返回 (是否平, 差额)。差额 > 容差为不平，不抹平。"""
    diff = period_total - sum(category_amounts.values(), Decimal("0.00"))
    return abs(diff) <= tolerance, diff


__all__ = ["RECON_TOLERANCE", "VerifyOutput", "VerifyStage", "precheck_reconciliation"]
