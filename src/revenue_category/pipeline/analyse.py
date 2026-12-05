"""analyse 段（task 20）：项目名与备注 → 术语表（去客套、去重、稳定排序）。

源证据 ``github_ref/codeseeker/src/agents/analyse_agent.py``（<answer> 抽取 →
去客套逗号 → JSON 列表恢复 → 去重排序）。融合后从院内收费项目名与备注抽术语，
**不引入向量库**——下游 locate 的候选空间由 14 类口径树框定。

注意（discoveries.md D1）：**「加收 / 扩展」不当纯噪声剥掉**——它们是 spec.md R8
要求进歧义桶的形态，本段只剥「（自费）（甲类）等」这类纯客套标记，遇到加收/扩展
标记时在 terms 里保留并将其标进 ``flags``，交 locate/verify 处理。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from revenue_category.pipeline.base import Stage

#: 纯噪声标记（可安全剥离）
_NOISE_MARKERS = ("（自费）", "(自费)", "（甲类）", "(甲类)", "（乙类）", "(乙类)", "等")
#: 加收 / 扩展标记（**保留并标记**，不剥离）
_SPECIAL_MARKERS = ("加收", "扩展", "加成")


@dataclass(frozen=True)
class AnalyseOutput:
    """analyse 段结构化产出。"""

    terms: tuple[str, ...]
    flags: tuple[str, ...] = ()
    unresolved_reason: str = ""

    def as_dict(self):
        return {"terms": list(self.terms), "flags": list(self.flags), "unresolved_reason": self.unresolved_reason}


class AnalyseStage(Stage[AnalyseOutput]):
    name = "analyse"

    def run(self, source_ref: str, *, item_name: str = "", remark: str = "") -> tuple[str, AnalyseOutput]:
        text = f"{item_name} {remark}".strip()
        flags: list[str] = []
        for marker in _SPECIAL_MARKERS:
            if marker in text:
                flags.append(marker)

        cleaned = text
        for marker in _NOISE_MARKERS:
            cleaned = cleaned.replace(marker, " ")
        # 全角/空白归一后切词：中文按连续汉字块 + 英文数字块
        tokens = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]+", cleaned)

        # 去重 + 稳定排序（按长度降序、再按字典序，保证同输入两次一致）
        unique = sorted(set(tokens), key=lambda t: (-len(t), t))
        terms = tuple(unique)

        if not terms:
            return (
                "项目名为空或全为符号，未抽出术语，标 unresolved 交下游",
                AnalyseOutput(terms=(), flags=tuple(flags), unresolved_reason="空项目名或全符号"),
            )
        reasoning = f"从「{item_name}」抽出 {len(terms)} 个术语" + (
            f"，标记特殊形态 {flags}" if flags else ""
        )
        return reasoning, AnalyseOutput(terms=terms, flags=tuple(flags))


__all__ = ["AnalyseOutput", "AnalyseStage"]
