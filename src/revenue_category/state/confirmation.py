"""待确认清单解析（task 36）：人工裁定回填 + 坏行显式报错 + 回填后重生成。

财务主管在《待确认清单.csv》上逐条裁定（action=confirm/reject，category_code，
reviewer，reviewed_at）。坏行**显式报错并列出坏行行号**，不静默跳过——跳过的裁定
等于人工白做，且会让最终数字对不上。部分成功语义：坏行不阻断好行，但清单末尾汇总
「已采纳 N 条 / 拒收 M 条」，被拒的行一条也不生效。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from revenue_category.dictionary.catalog import is_closed_set_category
from revenue_category.state.machine import (
    STATE_AMBIGUOUS,
    STATE_CONFIRMED,
    STATE_REJECTED,
    StateSnapshot,
)

CONFIRM_HEADERS = ("case_id", "action", "category_code", "reviewer", "reviewed_at")


@dataclass
class BadRow:
    """坏裁定行。"""

    line_no: int
    case_id: str
    reason: str

    def as_dict(self):
        return {"line_no": self.line_no, "case_id": self.case_id, "reason": self.reason}


@dataclass
class ConfirmationResult:
    """解析结果。"""

    accepted: list[str] = field(default_factory=list)
    rejected: list[BadRow] = field(default_factory=list)

    @property
    def accepted_count(self) -> int:
        return len(self.accepted)

    @property
    def rejected_count(self) -> int:
        return len(self.rejected)

    def summary_line(self) -> str:
        return f"已采纳 {self.accepted_count} 条 / 拒收 {self.rejected_count} 条"


def _valid_reviewed_at(value: str) -> bool:
    if not value:
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def parse_confirmation_csv(
    path: str | Path,
    *,
    known_case_ids: set[str] | None = None,
    states: dict[str, StateSnapshot] | None = None,
) -> ConfirmationResult:
    """解析裁定文件。未知 case_id / 非法类别 / 缺裁定人 / 非法 action / 时间格式错误
    逐类报错并列出行号；好坏混合时仅好行生效。
    """
    result = ConfirmationResult()
    known = known_case_ids if known_case_ids is not None else set()
    states = states or {}

    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for line_no, row in enumerate(reader, start=2):  # 表头是第 1 行
            case_id = (row.get("case_id") or "").strip()
            action = (row.get("action") or "").strip().lower()
            category = (row.get("category_code") or "").strip()
            reviewer = (row.get("reviewer") or "").strip()
            reviewed_at = (row.get("reviewed_at") or "").strip()

            problems: list[str] = []
            if known and case_id not in known:
                problems.append(f"未知 case_id：{case_id}")
            if action not in ("confirm", "reject"):
                problems.append(f"非法 action：{action!r}")
            if action == "confirm" and not is_closed_set_category(category):
                problems.append(f"非法类别：{category!r} 不在 14 类闭集内")
            if not reviewer:
                problems.append("缺失裁定人 reviewer")
            if not _valid_reviewed_at(reviewed_at):
                problems.append(f"reviewed_at 格式错误：{reviewed_at!r}")

            if problems:
                result.rejected.append(
                    BadRow(line_no=line_no, case_id=case_id, reason="；".join(problems))
                )
                continue

            # 好行生效：推进状态机
            snapshot = states.get(case_id)
            if snapshot is not None:
                if action == "confirm":
                    if snapshot.current == STATE_AMBIGUOUS or snapshot.current == "pending":
                        snapshot.transition(
                            STATE_CONFIRMED, actor=reviewer, reason=f"人工裁定归 {category}"
                        )
                        snapshot.category_code = category
                else:
                    if snapshot.current in (STATE_AMBIGUOUS, "pending"):
                        snapshot.transition(STATE_REJECTED, actor=reviewer, reason="人工裁定拒判")
            result.accepted.append(case_id)

    return result


def apply_confirmations(
    states: dict[str, StateSnapshot],
    result: ConfirmationResult,
) -> dict[str, StateSnapshot]:
    """把已采纳的裁定回填到状态字典（parse 已更新 states，这里返回便于链式调用）。"""
    return states


__all__ = [
    "CONFIRM_HEADERS",
    "BadRow",
    "ConfirmationResult",
    "apply_confirmations",
    "parse_confirmation_csv",
]
