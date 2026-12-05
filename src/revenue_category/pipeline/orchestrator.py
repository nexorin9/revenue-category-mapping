"""编排器与段级重跑（task 24）：四段串联 + replay --stage + 按字典版本复算。

源证据 ``github_ref/codeseeker/experiments/benchmark.py::run``（每段产出 task_maker
喂下一段）。融合后编排器按 analyse → locate → verify → assign 串联并逐段落盘留痕，
支持 ``replay --stage <段>`` 只重跑某一段（复用上游段产物），并按字典版本复算历史批次。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from revenue_category.adapters.base import ChargeRecord
from revenue_category.dictionary.matcher import Candidate
from revenue_category.dictionary.model import NodeRule
from revenue_category.pipeline.analyse import AnalyseOutput, AnalyseStage
from revenue_category.pipeline.assign import AssignOutput, AssignStage
from revenue_category.pipeline.base import StageError, StageTrace
from revenue_category.pipeline.locate import LocateOutput, LocateStage
from revenue_category.pipeline.verify import VerifyOutput, VerifyStage

STAGES = ("analyse", "locate", "verify", "assign")


@dataclass
class PipelineResult:
    """一条记录跑完四段的结果。"""

    source_ref: str
    traces: dict[str, StageTrace[Any]] = field(default_factory=dict)
    assign: AssignOutput | None = None
    short_circuited: bool = False

    @property
    def traces_as_dict(self) -> dict[str, Any]:
        return {stage: trace.as_dict() for stage, trace in self.traces.items()}


@dataclass
class StageInputs:
    """跑一段所需的上下文（由上游段产出 + 静态配置组成）。"""

    record: ChargeRecord
    remark: str = ""
    hospital_by_code: dict[str, list[dict[str, str]]] | None = None
    dept_conditions: dict[str, tuple[str, ...]] | None = None
    rules: dict[str, NodeRule] | None = None
    category_code: str | None = None
    confidence: float = 0.6
    evidence_span: tuple[int, int] | None = None
    dictionary_version: str = ""


_ANALYSE = AnalyseStage()
_LOCATE = LocateStage()
_VERIFY = VerifyStage()
_ASSIGN = AssignStage()


def _run_stage(stage: str, inputs: StageInputs, prior: dict[str, StageTrace[Any]], persist_dir: str | Path | None) -> StageTrace[Any]:
    """跑单段。只从 prior 读上游产物，段内不读文件。"""
    dv = inputs.dictionary_version
    if stage == "analyse":
        return _ANALYSE.execute(
            inputs.record.source_ref,
            dictionary_version=dv,
            persist_dir=persist_dir,
            item_name=inputs.record.item_name,
            remark=inputs.remark,
        )
    if stage == "locate":
        analyse_trace = prior["analyse"]
        analyse: AnalyseOutput = analyse_trace.output
        return _LOCATE.execute(
            inputs.record.source_ref,
            dictionary_version=dv,
            persist_dir=persist_dir,
            record=inputs.record,
            analyse=analyse,
            hospital_by_code=inputs.hospital_by_code,
            dept_conditions=inputs.dept_conditions,
        )
    if stage == "verify":
        locate: LocateOutput = prior["locate"].output
        return _VERIFY.execute(
            inputs.record.source_ref,
            dictionary_version=dv,
            persist_dir=persist_dir,
            locate=locate,
            rules=inputs.rules,
        )
    if stage == "assign":
        verify: VerifyOutput = prior["verify"].output
        return _ASSIGN.execute(
            inputs.record.source_ref,
            dictionary_version=dv,
            persist_dir=persist_dir,
            verify=verify,
            item_name=inputs.record.item_name,
            category_code=inputs.category_code,
            confidence=inputs.confidence,
            evidence_span=inputs.evidence_span,
        )
    raise ValueError(f"未知段：{stage}")


def run_pipeline(
    inputs: StageInputs,
    *,
    persist_dir: str | Path | None = None,
    stages: tuple[str, ...] = STAGES,
) -> PipelineResult:
    """四段串联。任一段异常时停止并保留已完成段产物，不产出半份还原表。"""
    result = PipelineResult(source_ref=inputs.record.source_ref)
    for stage in stages:
        try:
            trace = _run_stage(stage, inputs, result.traces, persist_dir)
        except StageError:
            result.short_circuited = True
            break
        result.traces[stage] = trace
    if "assign" in result.traces and result.traces["assign"].success:
        result.assign = result.traces["assign"].output
    return result


def replay_stage(
    inputs: StageInputs,
    *,
    stage: str,
    prior: dict[str, StageTrace[Any]],
    persist_dir: str | Path | None = None,
) -> tuple[dict[str, StageTrace[Any]], int]:
    """段级重跑：只重跑指定段并复用上游产物。返回 (更新后的 traces, 重算段计数=1)。"""
    if stage not in STAGES:
        raise ValueError(f"未知段：{stage}")
    updated = dict(prior)
    trace = _run_stage(stage, inputs, prior, persist_dir)
    updated[stage] = trace
    # 重跑某段后，其下游段产物失效（避免半新半旧），删除之
    stage_index = STAGES.index(stage)
    for downstream in STAGES[stage_index + 1 :]:
        updated.pop(downstream, None)
    return updated, 1


def recompute_by_version(
    record: ChargeRecord,
    inputs: StageInputs,
    *,
    dictionary_version: str,
    persist_dir: str | Path | None = None,
) -> PipelineResult:
    """按字典版本复算一条历史批次，产出可与历史逐行对拍的结果。"""
    from dataclasses import replace

    adjusted = replace(inputs, dictionary_version=dictionary_version)
    return run_pipeline(adjusted, persist_dir=persist_dir)


__all__ = [
    "STAGES",
    "PipelineResult",
    "StageInputs",
    "recompute_by_version",
    "replay_stage",
    "run_pipeline",
]
