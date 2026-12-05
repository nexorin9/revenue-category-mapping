"""四段链的段基类与留痕契约（task 6）。

源产品主路径底座：analyse → locate → verify → assign，每段返回 ``{reasoning, output}``
留痕（github_ref/codeseeker/src/agents/base.py 与 analyse/locate agent 的 parser）。
本模块立**契约与留痕落盘**：四段各自独立可重跑，段产物落盘后可回指输入行号 source_ref；
四段的具体逻辑由 id 20–24 承担。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Generic, TypeVar

OutputT = TypeVar("OutputT")


class StageError(RuntimeError):
    """段执行失败。上层编排器据此短路后续段。"""

    def __init__(self, stage: str, reason: str) -> None:
        self.stage = stage
        self.reason = reason
        super().__init__(f"段 {stage} 执行失败：{reason}")


@dataclass(frozen=True)
class StageTrace(Generic[OutputT]):
    """一段的留痕：{reasoning, output} + 回指信息。"""

    stage: str
    source_ref: str
    reasoning: str
    output: OutputT
    dictionary_version: str = ""
    success: bool = True
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "source_ref": self.source_ref,
            "reasoning": self.reasoning,
            "output": _jsonable(self.output),
            "dictionary_version": self.dictionary_version,
            "success": self.success,
            "error": self.error,
        }


def _jsonable(value: Any) -> Any:
    from decimal import Decimal
    from enum import Enum

    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "__dict__") and not isinstance(value, (str, int, float, bool, type(None))):
        return {k: _jsonable(v) for k, v in vars(value).items()}
    return value


class Stage(Generic[OutputT]):
    """段基类。子类实现 ``name`` 与 ``run``，统一得到留痕契约与落盘能力。"""

    name: str = "base"

    def run(self, source_ref: str, **kwargs: Any) -> OutputT:  # pragma: no cover - 抽象
        raise NotImplementedError

    def execute(
        self,
        source_ref: str,
        *,
        dictionary_version: str = "",
        persist_dir: str | Path | None = None,
        **kwargs: Any,
    ) -> StageTrace[OutputT]:
        """执行一段：产出 {reasoning, output} 留痕并可选落盘。

        段抛错时包成 ``StageError``（短路语义由编排器负责），已完成的段产物不动。
        """
        try:
            result = self.run(source_ref, **kwargs)
            reasoning, output = self._split(result)
            trace = StageTrace(
                stage=self.name,
                source_ref=source_ref,
                reasoning=reasoning,
                output=output,
                dictionary_version=dictionary_version,
                success=True,
            )
        except StageError:
            raise
        except Exception as exc:  # noqa: BLE001 - 统一转成段级错误
            trace = StageTrace(
                stage=self.name,
                source_ref=source_ref,
                reasoning="",
                output=None,  # type: ignore[arg-type]
                dictionary_version=dictionary_version,
                success=False,
                error=str(exc),
            )
            self._persist(trace, persist_dir)
            raise StageError(self.name, str(exc)) from exc
        self._persist(trace, persist_dir)
        return trace

    @staticmethod
    def _split(result: Any) -> tuple[str, Any]:
        """子类 run 可返回 ``(reasoning, output)`` 二元组，或直接返回 output。"""
        if isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], str):
            return result[0], result[1]
        return "", result

    @staticmethod
    def _persist(trace: StageTrace[Any], persist_dir: str | Path | None) -> None:
        if persist_dir is None:
            return
        directory = Path(persist_dir) / trace.stage
        directory.mkdir(parents=True, exist_ok=True)
        safe_ref = trace.source_ref.replace("/", "_").replace(":", "_") or "row"
        (directory / f"{safe_ref}.json").write_text(
            json.dumps(trace.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


__all__ = ["Stage", "StageError", "StageTrace"]
