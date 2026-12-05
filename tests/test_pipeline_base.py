"""任务 6 回归：{reasoning, output} 契约、段产物回指、上游异常短路。"""

import json

import pytest

from revenue_category.pipeline.base import Stage, StageError, StageTrace


class _Echo(Stage[str]):
    name = "echo"

    def run(self, source_ref: str, *, value: str = "") -> tuple[str, str]:
        return f"处理 {source_ref}", value


class _Boom(Stage[str]):
    name = "boom"

    def run(self, source_ref: str, **kwargs) -> str:
        raise RuntimeError("炸了")


def test_留痕契约字段齐全(tmp_path):
    trace = _Echo().execute("row:00001", value="abc", persist_dir=tmp_path)
    assert trace.stage == "echo"
    assert trace.reasoning == "处理 row:00001"
    assert trace.output == "abc"
    assert trace.success is True
    data = trace.as_dict()
    for key in ("stage", "source_ref", "reasoning", "output", "dictionary_version", "success"):
        assert key in data


def test_段产物可回指source_ref(tmp_path):
    _Echo().execute("row:00007", value="v", persist_dir=tmp_path)
    path = tmp_path / "echo" / "row_00007.json"
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["source_ref"] == "row:00007"


def test_上游段异常时后续段不执行(tmp_path):
    with pytest.raises(StageError) as exc:
        _Boom().execute("row:00002", persist_dir=tmp_path)
    assert exc.value.stage == "boom"
    # 失败段产物也落盘（success=False）
    data = json.loads((tmp_path / "boom" / "row_00002.json").read_text(encoding="utf-8"))
    assert data["success"] is False
    assert "炸了" in data["error"]


def test_直接返回output也算合法():
    class _Plain(Stage[int]):
        name = "plain"

        def run(self, source_ref: str, **kwargs) -> int:
            return 42

    trace = _Plain().execute("r")
    assert trace.output == 42
    assert trace.reasoning == ""
