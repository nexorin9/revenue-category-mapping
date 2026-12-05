"""结构化日志（task 32）：每批一个 JSON 行事件流。

字段 = ts / stage / event / source_ref / duration_ms / error_code / detail。
日志写 round 根 logs/ 或 --log-dir 指定目录。错误码归一到统一表，异常不裸抛给用户。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from revenue_category.observability.errors import describe, normalize_code


@dataclass(frozen=True)
class LogEvent:
    """一行结构化事件。"""

    ts: str
    stage: str
    event: str
    source_ref: str = ""
    duration_ms: int = 0
    error_code: str = ""
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts, "stage": self.stage, "event": self.event,
            "source_ref": self.source_ref, "duration_ms": self.duration_ms,
            "error_code": self.error_code, "detail": self.detail,
        }

    def user_message(self) -> str:
        """错误码 → 用户看得懂的提示（不甩堆栈）。"""
        if not self.error_code:
            return self.detail
        prompt, advice = describe(self.error_code)
        return f"{prompt}。{advice}"


class JsonlLogger:
    """JSON 行事件流日志器。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.events: list[LogEvent] = []

    def emit(
        self,
        stage: str,
        event: str,
        *,
        source_ref: str = "",
        duration_ms: int = 0,
        error_code: str = "",
        detail: str = "",
    ) -> LogEvent:
        log = LogEvent(
            ts=datetime.now().astimezone().isoformat(timespec="milliseconds"),
            stage=stage,
            event=event,
            source_ref=source_ref,
            duration_ms=duration_ms,
            error_code=normalize_code(error_code),
            detail=detail,
        )
        self.events.append(log)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(log.as_dict(), ensure_ascii=False) + "\n")
        return log

    def error_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for log in self.events:
            if log.error_code:
                counts[log.error_code] = counts.get(log.error_code, 0) + 1
        return counts


def build_run_summary(
    *,
    period: str,
    batch_id: str,
    dictionary_version: str,
    input_rows: int,
    output_rows: int,
    stage_durations: dict[str, int],
    error_counts: dict[str, int],
    model_degraded: bool,
) -> dict[str, Any]:
    """运行摘要字段集（写进 manifest.json）。"""
    return {
        "period": period,
        "batch_id": batch_id,
        "dictionary_version": dictionary_version,
        "input_rows": input_rows,
        "output_rows": output_rows,
        "stage_durations_ms": stage_durations,
        "error_counts": error_counts,
        "model_degraded": model_degraded,
    }


__all__ = ["JsonlLogger", "LogEvent", "build_run_summary"]
