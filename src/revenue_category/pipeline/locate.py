"""locate 段（task 21）：术语 + 科室 → 14 类候选子集。

源证据 ``github_ref/codeseeker/src/agents/locate_agent.py``（parser 的 {reasoning, output}
留痕、LocateSplitAgent 批量拆条、code_trie.Category.within 区间包含）。融合后候选空间
被 14 类口径树框定——多候选标 ambiguous，**禁止**用「其他」兜底；候选为空返回
unresolved 交残差路径。

本段复用 dictionary.matcher 的四级匹配，把 ChargeRecord + 院内对照表映射成候选：
- 候选来源优先级：编码精确 → 别名精确 → 归一 → 模糊（matcher 已实现）；
- requires_dept 不满足的候选剔除；剔除后仍 >1 → ambiguous。
"""

from __future__ import annotations

from dataclasses import dataclass

from revenue_category.adapters.base import ChargeRecord
from revenue_category.dictionary import matcher
from revenue_category.pipeline.analyse import AnalyseOutput
from revenue_category.pipeline.base import Stage


@dataclass(frozen=True)
class LocateOutput:
    """locate 段结构化产出。"""

    candidates: tuple[matcher.Candidate, ...]
    state: str  # resolved / ambiguous / unresolved
    weak_key: bool = False
    reason: str = ""

    def as_dict(self):
        return {
            "candidates": [c.as_dict() for c in self.candidates],
            "state": self.state,
            "weak_key": self.weak_key,
            "reason": self.reason,
        }


class LocateStage(Stage[LocateOutput]):
    name = "locate"

    def run(
        self,
        source_ref: str,
        *,
        record: ChargeRecord,
        analyse: AnalyseOutput,
        hospital_by_code: dict[str, list[dict[str, str]]] | None = None,
        dept_conditions: dict[str, tuple[str, ...]] | None = None,
    ) -> tuple[str, LocateOutput]:
        result = matcher.match(
            record,
            hospital_by_code or {},
            dept_conditions=dept_conditions,
        )
        output = LocateOutput(
            candidates=tuple(result.candidates),
            state=result.state,
            weak_key=result.weak_key,
            reason=result.reason,
        )
        reasoning = (
            f"术语 {list(analyse.terms)} + 科室 {record.dept_name or record.dept_code or '缺失'}"
            f" → {len(result.candidates)} 个候选（{result.state}）"
        )
        return reasoning, output


__all__ = ["LocateOutput", "LocateStage"]
