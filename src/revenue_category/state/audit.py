"""审计快照与留痕链（task 37）：批次快照 + 逐条依据 + 写回回执 + 按期间反查。

依据国务院令第 735 号《医疗保障基金使用监督管理条例》第十六条（留痕与完整传送）。
批次快照含：输入摘要与行数、字典版本号、逐条依据片段、模型调用审计引用、写回回执 ID、
确认裁定记录。给定 period 能取回该期快照，跨期互不串档。快照缺任一条结论的依据片段时
校验失败并点名缺失条目。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


class SnapshotIncompleteError(ValueError):
    """审计快照缺依据片段。"""

    def __init__(self, missing: list[str]) -> None:
        self.missing = missing
        super().__init__(f"审计快照缺逐条依据片段：{missing}")


@dataclass
class EvidenceEntry:
    """一条结论的审计条目。"""

    case_id: str
    source_ref: str
    category_code: str | None
    evidence_text: str | None
    evidence_span: list[int] | None
    dictionary_version: str
    model_call_id: str = ""
    writeback_receipt_id: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BatchSnapshot:
    """一个账期的批次审计快照。"""

    period: str
    batch_id: str
    dictionary_version: str
    input_rows: int
    input_fingerprint: str = ""
    entries: list[EvidenceEntry] = field(default_factory=list)
    model_audits: list[dict[str, Any]] = field(default_factory=list)
    confirmation_log: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "period": self.period,
            "batch_id": self.batch_id,
            "dictionary_version": self.dictionary_version,
            "input_rows": self.input_rows,
            "input_fingerprint": self.input_fingerprint,
            "entries": [e.as_dict() for e in self.entries],
            "model_audits": self.model_audits,
            "confirmation_log": self.confirmation_log,
        }


class AuditStore:
    """审计快照存储：按 period 分文件，互不串档。"""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _path(self, period: str) -> Path:
        return self.root / f"snapshot-{period}.json"

    def save(self, snapshot: BatchSnapshot) -> Path:
        validate_snapshot(snapshot)
        self.root.mkdir(parents=True, exist_ok=True)
        path = self._path(snapshot.period)
        path.write_text(
            json.dumps(snapshot.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return path

    def load(self, period: str) -> BatchSnapshot:
        data = json.loads(self._path(period).read_text(encoding="utf-8"))
        return BatchSnapshot(
            period=data["period"],
            batch_id=data["batch_id"],
            dictionary_version=data["dictionary_version"],
            input_rows=data["input_rows"],
            input_fingerprint=data.get("input_fingerprint", ""),
            entries=[EvidenceEntry(**e) for e in data.get("entries", [])],
            model_audits=data.get("model_audits", []),
            confirmation_log=data.get("confirmation_log", []),
        )


def validate_snapshot(snapshot: BatchSnapshot) -> None:
    """快照完整性校验：每条 confirmed 结论都必须有依据片段。"""
    missing = [
        e.case_id
        for e in snapshot.entries
        if e.category_code and (not e.evidence_text or not e.evidence_span)
    ]
    if missing:
        raise SnapshotIncompleteError(missing)


__all__ = ["AuditStore", "BatchSnapshot", "EvidenceEntry", "SnapshotIncompleteError", "validate_snapshot"]
