"""批次 manifest：可追溯性的凭据。

manifest.json 记录本批次的账期、批次号、口径版本号、输入行数、归属 / 歧义 / 脏行
行数、金额口径、模型是否降级，以及首条归属的原文依据片段。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from revenue_category.pipeline.vertical import Verdict


def compute_batch_id(period: str, dictionary_version: str, input_fingerprint: str) -> str:
    """批次号 = sha256(账期 + 口径版本 + 输入文件指纹) 的短哈希。

    同账期、同口径、同输入 → 同批次号；这是「重复跑不产生第二份映射」的前提。
    """
    blob = f"{period}|{dictionary_version}|{input_fingerprint}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def fingerprint_file(path: str | Path) -> str:
    """输入文件指纹（sha256 前 16 位）。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def verdict_to_dict(verdict: Verdict) -> dict[str, Any]:
    """把一条归属结论转成可序列化的字典。"""
    data = asdict(verdict)
    data["evidence_span"] = list(verdict.evidence_span) if verdict.evidence_span else None
    return _jsonable(data)


def build_manifest(
    *,
    period: str,
    batch_id: str,
    dictionary_version: str,
    input_path: str,
    input_fingerprint: str,
    input_rows: int,
    summary: dict[str, Any],
    dirty_rows: int,
    model_degraded: bool,
    first_verdict: Verdict | None,
) -> dict[str, Any]:
    """组装 manifest 内容。"""
    manifest: dict[str, Any] = {
        "period": period,
        "batch_id": batch_id,
        "dictionary_version": dictionary_version,
        "model_degraded": model_degraded,
        "input": {
            "path": input_path,
            "fingerprint": input_fingerprint,
            "rows": input_rows,
        },
        "rows": {
            "total": summary["total_rows"],
            "confirmed": summary["confirmed_rows"],
            "ambiguous": summary["ambiguous_rows"],
            "dirty": dirty_rows,
        },
        "amounts": {
            "total": summary["total_amount"],
            "confirmed": summary["confirmed_amount"],
            "ambiguous": summary["ambiguous_amount"],
            "unaccounted": summary["unaccounted_amount"],
        },
        "categories": summary["categories"],
    }
    if first_verdict is not None:
        manifest["first_verdict"] = verdict_to_dict(first_verdict)
    return _jsonable(manifest)


def write_manifest(path: str | Path, manifest: dict[str, Any]) -> None:
    """落盘 manifest.json。"""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
