"""归属状态机（task 11）：pending→ambiguous→confirmed→written_back + 非法迁移拒绝。

依据 spec.md §8 业务状态生命周期与国务院令第 735 号第十六条留痕要求。模型输出只是
建议，**模型不得推进任何业务状态**；只有财务主管在待确认清单上裁定后才允许写回。

迁移表：

    pending ──定位唯一候选──► confirmed
    pending ──多候选/无依据──► ambiguous
    ambiguous ──裁定某类──► confirmed
    ambiguous ──裁定拒判──► rejected
    confirmed ──submit 成功──► written_back

非法迁移（如 ambiguous→written_back）抛错拒绝，不静默推进。written_back / rejected
为终态，重复推进报错。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

STATE_PENDING = "pending"
STATE_AMBIGUOUS = "ambiguous"
STATE_CONFIRMED = "confirmed"
STATE_REJECTED = "rejected"
STATE_WRITTEN_BACK = "written_back"

#: 允许的迁移：from → {to}
TRANSITIONS: dict[str, set[str]] = {
    STATE_PENDING: {STATE_AMBIGUOUS, STATE_CONFIRMED, STATE_REJECTED},
    STATE_AMBIGUOUS: {STATE_CONFIRMED, STATE_REJECTED},
    STATE_CONFIRMED: {STATE_WRITTEN_BACK},
    STATE_REJECTED: set(),
    STATE_WRITTEN_BACK: set(),
}

TERMINAL_STATES = frozenset({STATE_WRITTEN_BACK, STATE_REJECTED})


class IllegalTransitionError(ValueError):
    """非法状态迁移。"""

    def __init__(self, current: str, target: str, reason: str = "") -> None:
        self.current = current
        self.target = target
        super().__init__(
            f"非法状态迁移：{current!r} → {target!r} 不被允许"
            + (f"（{reason}）" if reason else "")
        )


@dataclass(frozen=True)
class Transition:
    """一次迁移的留痕：谁 / 何时 / 依据哪条结论。"""

    from_state: str
    to_state: str
    actor: str
    at: str
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "from_state": self.from_state,
            "to_state": self.to_state,
            "actor": self.actor,
            "at": self.at,
            "reason": self.reason,
        }


@dataclass
class StateSnapshot:
    """一条归属结论的当前状态 + 迁移历史，可落盘按 (period, case_id) 读回。"""

    period: str
    case_id: str
    current: str = STATE_PENDING
    evidence_span: list[int] | None = None
    category_code: str | None = None
    dictionary_version: str = ""
    history: list[Transition] = field(default_factory=list)

    def transition(self, target: str, *, actor: str, reason: str) -> Transition:
        """尝试迁移；非法则抛 ``IllegalTransitionError``。"""
        allowed = TRANSITIONS.get(self.current, set())
        if target not in allowed:
            raise IllegalTransitionError(self.current, target, reason)
        if self.current in TERMINAL_STATES:
            raise IllegalTransitionError(self.current, target, "终态不可再推进")
        transition = Transition(
            from_state=self.current,
            to_state=target,
            actor=actor,
            at=datetime.now().astimezone().isoformat(timespec="seconds"),
            reason=reason,
        )
        self.current = target
        self.history.append(transition)
        return transition

    def as_dict(self) -> dict[str, Any]:
        return {
            "period": self.period,
            "case_id": self.case_id,
            "current": self.current,
            "category_code": self.category_code,
            "dictionary_version": self.dictionary_version,
            "evidence_span": self.evidence_span,
            "history": [t.as_dict() for t in self.history],
        }


class StateStore:
    """状态快照存储：按 period + case_id 落盘，可序列化读回。"""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _path(self, period: str, case_id: str) -> Path:
        return self.root / period / f"{case_id}.json"

    def save(self, snapshot: StateSnapshot) -> Path:
        path = self._path(snapshot.period, snapshot.case_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(snapshot.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return path

    def load(self, period: str, case_id: str) -> StateSnapshot:
        path = self._path(period, case_id)
        data = json.loads(path.read_text(encoding="utf-8"))
        snapshot = StateSnapshot(
            period=data["period"],
            case_id=data["case_id"],
            current=data["current"],
            category_code=data.get("category_code"),
            dictionary_version=data.get("dictionary_version", ""),
            evidence_span=data.get("evidence_span"),
        )
        snapshot.history = [Transition(**t) for t in data.get("history", [])]
        return snapshot

    def exists(self, period: str, case_id: str) -> bool:
        return self._path(period, case_id).exists()


def can_transition(current: str, target: str) -> bool:
    """迁移守卫：目标状态是否在允许集合内。"""
    return target in TRANSITIONS.get(current, set())


__all__ = [
    "STATE_AMBIGUOUS",
    "STATE_CONFIRMED",
    "STATE_PENDING",
    "STATE_REJECTED",
    "STATE_WRITTEN_BACK",
    "TERMINAL_STATES",
    "TRANSITIONS",
    "IllegalTransitionError",
    "StateSnapshot",
    "StateStore",
    "Transition",
    "can_transition",
]
