"""批处理幂等与重放（task 33）：批次幂等键 + 重复跑不产生第二份 + 断点续跑。

批处理会被反复重跑（手滑跑两遍、失败后重跑、修完一条再跑）。本模块保证重跑安全：

- batch_key = sha256(period + dictionary_version + 输入指纹)；
- 重跑前若既有批次已含人工确认（confirmed 条目），只重算未确认部分，**不覆盖**已确认结论；
- 断点续跑：记录已完成阶段与已取页码，重跑从断点继续；
- 产物覆盖保护：既有批次目录非空且未显式 --force 时报错点名批次号。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from revenue_category.export.manifest import compute_batch_id


class BatchExistsError(FileExistsError):
    """既有批次目录非空且未 --force。"""

    def __init__(self, batch_id: str, period: str) -> None:
        self.batch_id = batch_id
        super().__init__(
            f"批次 {batch_id}（账期 {period}）已有产物，未指定 --force 不覆盖；"
            "如确认要重算请加 --force"
        )


@dataclass
class Checkpoint:
    """断点状态：已完成阶段 + 已取页码。与批次产物目录分离，可被审计追溯。"""

    batch_id: str
    completed_stages: list[str] = field(default_factory=list)
    fetched_pages: list[int] = field(default_factory=list)
    confirmed_case_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "completed_stages": self.completed_stages,
            "fetched_pages": self.fetched_pages,
            "confirmed_case_ids": self.confirmed_case_ids,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Checkpoint":
        return cls(
            batch_id=data["batch_id"],
            completed_stages=data.get("completed_stages", []),
            fetched_pages=data.get("fetched_pages", []),
            confirmed_case_ids=data.get("confirmed_case_ids", []),
        )


class CheckpointStore:
    """断点状态存储，放在批次目录之外的 checkpoint/ 下。"""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def _path(self, batch_id: str) -> Path:
        return self.root / "checkpoint" / f"{batch_id}.json"

    def save(self, checkpoint: Checkpoint) -> Path:
        path = self._path(checkpoint.batch_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(checkpoint.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return path

    def load(self, batch_id: str) -> Checkpoint | None:
        path = self._path(batch_id)
        if not path.exists():
            return None
        return Checkpoint.from_dict(json.loads(path.read_text(encoding="utf-8")))


def make_batch_key(period: str, dictionary_version: str, input_fingerprint: str) -> str:
    """批次幂等键（与 manifest.compute_batch_id 同源）。"""
    return compute_batch_id(period, dictionary_version, input_fingerprint)


def guard_existing(batch_dir: str | Path, *, batch_id: str, period: str, force: bool) -> None:
    """产物覆盖保护：目录非空且未 --force → 报错点名批次号。"""
    path = Path(batch_dir)
    if path.exists() and any(path.iterdir()) and not force:
        raise BatchExistsError(batch_id, period)


def merge_preserving_confirmed(
    recomputed: dict[str, Any],
    existing_confirmed: dict[str, Any],
) -> dict[str, Any]:
    """重跑合并：已确认条目的结论以既有为准，不被重算覆盖。"""
    result = dict(recomputed)
    for case_id, verdict in existing_confirmed.items():
        result[case_id] = verdict  # 已确认优先
    return result


def resume_pages(checkpoint: Checkpoint | None, total_pages: int) -> list[int]:
    """从断点续跑：返回尚未取的页码。"""
    done = set(checkpoint.fetched_pages) if checkpoint else set()
    return [p for p in range(1, total_pages + 1) if p not in done]


__all__ = [
    "BatchExistsError",
    "Checkpoint",
    "CheckpointStore",
    "guard_existing",
    "make_batch_key",
    "merge_preserving_confirmed",
    "resume_pages",
]
