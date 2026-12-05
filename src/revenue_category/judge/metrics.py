"""指标与混淆矩阵（task 25）：金标准对拍 + 阈值门槛。

源证据 ``github_ref/codeseeker/src/frontend/app.py::evaluation_metrics``
（recall_precision / exact_match / positive_ratio / negative_ratio）。融合后保留
precision / recall / exact_match，把正负样本率换成歧义率 / 拒判率 / 勾稽平率。

阈值写死：**precision ≥ 0.90、recall ≥ 0.85、拒判率 ≤ 0.10**（spec.md §6）。

指标口径（在报告里写清楚，避免自说自话）：

- **正例** = 金标准里 expected_state=confirmed 且 is_negative=false 的条目；
- **TP** = 期望 confirmed 且类别正确，实判 confirmed 且类别正确；
- **FP** = 实判 confirmed 但类别错误（含朴素兜底到「其他」、错归语义残差）；
- **FN** = 期望 confirmed 但未判对（判成 ambiguous / rejected / 错类）；
- **precision** = TP / (TP + FP)：判为归属的结论里有多少是真的对；
- **recall** = TP / (TP + FN)：应归属的条目里有多少被正确归属；
- **拒判率** = 实判 rejected 且期望不是 rejected 的条数 / 全集：硬伤率，越低越好；
- **exact_match** = 三态（confirmed/ambiguous/rejected）+ 类别全对的条数 / 全集。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from revenue_category.dictionary.catalog import DICTIONARY_VERSION
from revenue_category.judge.engine import (
    Judgement,
    STATE_AMBIGUOUS,
    STATE_CONFIRMED,
    STATE_REJECTED,
    judge_batch,
)
from revenue_category.pipeline.vertical import HospitalMap

PRECISION_THRESHOLD = 0.90
RECALL_THRESHOLD = 0.85
REJECT_RATE_THRESHOLD = 0.10


def load_gold(path: str | Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


@dataclass
class Matrix:
    """混淆矩阵 + 各项指标。"""

    total: int = 0
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    precision: float = 0.0
    recall: float = 0.0
    reject_rate: float = 0.0
    exact_match: float = 0.0
    ambiguous_rate: float = 0.0
    per_case: list[dict[str, Any]] = field(default_factory=list)
    errors_by_rule: dict[str, int] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return (
            self.precision >= PRECISION_THRESHOLD
            and self.recall >= RECALL_THRESHOLD
            and self.reject_rate <= REJECT_RATE_THRESHOLD
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "tn": self.tn,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "reject_rate": round(self.reject_rate, 4),
            "exact_match": round(self.exact_match, 4),
            "ambiguous_rate": round(self.ambiguous_rate, 4),
            "thresholds": {
                "precision": PRECISION_THRESHOLD,
                "recall": RECALL_THRESHOLD,
                "reject_rate": REJECT_RATE_THRESHOLD,
            },
            "passed": self.passed,
            "errors_by_rule": self.errors_by_rule,
            "per_case": self.per_case,
        }


def build_matrix(
    gold_cases: list[dict[str, Any]],
    judgements: list[Judgement],
    *,
    hospital_map: HospitalMap | None = None,
) -> Matrix:
    """在金标准上对拍判定结果，算混淆矩阵。"""
    matrix = Matrix(total=len(gold_cases))
    exact = 0
    rejected_wrong = 0
    ambiguous_count = 0

    for case, judgement in zip(gold_cases, judgements):
        expected_state = case["expected_state"]
        expected_cat = case.get("expected_category")
        is_negative = case.get("is_negative", False)

        state_ok = expected_state == judgement.state
        if expected_state == STATE_CONFIRMED:
            cat_ok = judgement.state == STATE_CONFIRMED and judgement.category_code == expected_cat
            if cat_ok and not is_negative:
                matrix.tp += 1
            elif judgement.state == STATE_CONFIRMED and judgement.category_code != expected_cat:
                matrix.fp += 1
                _bump(matrix.errors_by_rule, "wrong_category")
            else:
                matrix.fn += 1
                _bump(matrix.errors_by_rule, judgement.rejected_reason or judgement.state)
        else:
            if state_ok:
                matrix.tn += 1
            else:
                if expected_state == STATE_CONFIRMED:
                    matrix.fn += 1
                # 归类：实判与期望不符，按实判原因归因
                rule = judgement.rejected_reason or f"expected_{expected_state}_got_{judgement.state}"
                _bump(matrix.errors_by_rule, rule)
                if judgement.state == STATE_CONFIRMED:
                    matrix.fp += 1

        # 拒判率：实判 rejected 但期望不是 rejected
        if judgement.state == STATE_REJECTED and expected_state != STATE_REJECTED:
            rejected_wrong += 1
        if judgement.state == STATE_AMBIGUOUS:
            ambiguous_count += 1

        if state_ok and (expected_state != STATE_CONFIRMED or judgement.category_code == expected_cat):
            exact += 1

        matrix.per_case.append(
            {
                "case_id": case["case_id"],
                "expected_state": expected_state,
                "expected_category": expected_cat,
                "actual_state": judgement.state,
                "actual_category": judgement.category_code,
                "correct": state_ok and (expected_state != STATE_CONFIRMED or judgement.category_code == expected_cat),
                "rejected_reason": judgement.rejected_reason,
                "reason": judgement.reason,
            }
        )

    denom_precision = matrix.tp + matrix.fp
    denom_recall = matrix.tp + matrix.fn
    matrix.precision = matrix.tp / denom_precision if denom_precision else 0.0
    matrix.recall = matrix.tp / denom_recall if denom_recall else 0.0
    matrix.reject_rate = rejected_wrong / matrix.total if matrix.total else 0.0
    matrix.exact_match = exact / matrix.total if matrix.total else 0.0
    matrix.ambiguous_rate = ambiguous_count / matrix.total if matrix.total else 0.0
    return matrix


def _bump(counter: dict[str, int], key: str) -> None:
    counter[key] = counter.get(key, 0) + 1


def default_hospital_by_code() -> dict[str, list[dict[str, str]]]:
    """加载随包院内对照表，索引成 judge_case 需要的形态。"""
    from pathlib import Path

    default_map = Path(__file__).resolve().parent.parent / "dictionary" / "hospital_map.csv"
    hm = HospitalMap.load(default_map)
    return {
        row.item_code: [{"category_code": row.category_code, "dept_code": row.dept_code}]
        for row in hm.rows
    }


def evaluate_gold(
    gold_path: str | Path,
    *,
    version: str | None = None,
    hospital_map: HospitalMap | None = None,
) -> Matrix:
    """端到端：读金标准 → 判定内核 → 混淆矩阵。默认加载随包院内对照表。"""
    cases = load_gold(gold_path)
    version = version or DICTIONARY_VERSION
    rows = [(c["case_id"], c["input"]) for c in cases]
    judgements = judge_batch(rows, current_version=version, hospital_by_code=default_hospital_by_code())
    return build_matrix(cases, judgements, hospital_map=hospital_map)


def write_matrix_report(matrix: Matrix, md_path: str | Path, json_path: str | Path) -> None:
    """落 reports/gold-matrix.md 与 .json。"""
    md_path = Path(md_path)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# 金标准对拍 · 混淆矩阵")
    lines.append("")
    lines.append(f"- 样本总数：{matrix.total}")
    lines.append(f"- 口径版本：{DICTIONARY_VERSION}")
    lines.append("")
    lines.append("## 指标")
    lines.append("")
    lines.append("| 指标 | 实测 | 门槛 | 结论 |")
    lines.append("| --- | ---: | ---: | --- |")
    lines.append(f"| precision | {matrix.precision:.4f} | ≥ {PRECISION_THRESHOLD:.2f} | {'通过' if matrix.precision >= PRECISION_THRESHOLD else '未过'} |")
    lines.append(f"| recall | {matrix.recall:.4f} | ≥ {RECALL_THRESHOLD:.2f} | {'通过' if matrix.recall >= RECALL_THRESHOLD else '未过'} |")
    lines.append(f"| 拒判率 | {matrix.reject_rate:.4f} | ≤ {REJECT_RATE_THRESHOLD:.2f} | {'通过' if matrix.reject_rate <= REJECT_RATE_THRESHOLD else '未过'} |")
    lines.append(f"| exact_match | {matrix.exact_match:.4f} | — | — |")
    lines.append("")
    lines.append(f"- TP={matrix.tp} / FP={matrix.fp} / FN={matrix.fn} / TN={matrix.tn}")
    lines.append(f"- 歧义率：{matrix.ambiguous_rate:.4f}")
    lines.append("")
    lines.append("## 按规则归因（误判分组）")
    lines.append("")
    if matrix.errors_by_rule:
        lines.append("| 归因规则 | 误判条数 |")
        lines.append("| --- | ---: |")
        for rule, count in sorted(matrix.errors_by_rule.items(), key=lambda x: -x[1]):
            lines.append(f"| {rule} | {count} |")
    else:
        lines.append("无误判。")
    lines.append("")
    lines.append("## 逐条明细")
    lines.append("")
    lines.append("| case_id | 期望 | 实判 | 类别(期望/实判) | 正确 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for case in matrix.per_case:
        mark = "是" if case["correct"] else "否"
        lines.append(
            f"| {case['case_id']} | {case['expected_state']} | {case['actual_state']} | "
            f"{case['expected_category'] or '-'} / {case['actual_category'] or '-'} | {mark} |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    json_path = Path(json_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(matrix.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


__all__ = [
    "PRECISION_THRESHOLD",
    "RECALL_THRESHOLD",
    "REJECT_RATE_THRESHOLD",
    "Matrix",
    "build_matrix",
    "evaluate_gold",
    "load_gold",
    "write_matrix_report",
]
