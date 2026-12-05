"""``run`` 子命令：跑一个批次，产出可核对的导出包。

这是财务处月结后第 2 个工作日的那一条命令：

    python -m revenue_category run --period 2026-10 --input ./exports/his-2026-10.xlsx

输入一份院内收入流水导出，输出 ``out/<period>/`` 下的归属明细、待确认清单、
勾稽报告与 manifest，并在终端打印行数、金额口径与首条带原文依据的归属结论。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from revenue_category.adapters.base import ChargeRecord, RowIssue
from revenue_category.adapters.file_drop import read_charge_records, write_dirty_rows_csv
from revenue_category.dictionary.catalog import DICTIONARY_VERSION
from revenue_category.export.csv_md import (
    write_detail_csv,
    write_pending_csv,
    write_reconciliation_report,
)
from revenue_category.export.manifest import (
    build_manifest,
    compute_batch_id,
    fingerprint_file,
    write_manifest,
)
from revenue_category.pipeline.vertical import HospitalMap, Verdict, classify_all, summarise

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HOSPITAL_MAP = PACKAGE_ROOT / "dictionary" / "hospital_map.csv"

DETAIL_FILENAME = "归属明细.csv"
PENDING_FILENAME = "待确认清单.csv"
RECONCILIATION_FILENAME = "勾稽报告.md"
MANIFEST_FILENAME = "manifest.json"
DIRTY_FILENAME = "脏行清单.csv"


@dataclass
class RunSummary:
    """一次跑批的结果摘要。"""

    period: str
    batch_id: str
    dictionary_version: str
    out_dir: Path
    summary: dict[str, object]
    dirty_rows: int
    warnings: list[str]
    first_verdict: Verdict | None
    artifacts: list[Path]


def fingerprint_records(records: list[ChargeRecord], *, source: str) -> str:
    """非文件来源的批次指纹：由统一结构逐字段序列化后计算。"""
    import hashlib

    payload = [
        {
            "period": r.period,
            "dept_code": r.dept_code,
            "dept_name": r.dept_name,
            "item_code": r.item_code,
            "item_name": r.item_name,
            "amount": f"{r.amount:.2f}",
            "direction": r.direction,
            "charge_time": r.charge_time,
            "source_ref": r.source_ref,
        }
        for r in records
    ]
    blob = source + "|" + json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def run_batch(
    period: str,
    input_path: str | Path,
    out_dir: str | Path = "out",
    hospital_map_path: str | Path | None = None,
) -> RunSummary:
    """跑一个批次（文件投递）：读入 → 归类 → 落盘导出包。"""
    drop = read_charge_records(input_path, period)
    return run_record_batch(
        period=period,
        records=drop.records,
        dirty_rows=drop.dirty_rows,
        warnings=drop.warnings,
        input_rows=drop.total_rows,
        out_dir=out_dir,
        hospital_map_path=hospital_map_path,
        input_label=str(input_path),
        input_fingerprint=fingerprint_file(input_path),
    )


def run_record_batch(
    *,
    period: str,
    records: list[ChargeRecord],
    dirty_rows: list[RowIssue],
    warnings: list[str],
    input_rows: int,
    out_dir: str | Path,
    hospital_map_path: str | Path | None = None,
    input_label: str,
    input_fingerprint: str,
) -> RunSummary:
    """三条取数路线共用的导出流程。取数失败时不会被调用，故无半份产物。"""
    map_file = Path(hospital_map_path) if hospital_map_path else DEFAULT_HOSPITAL_MAP
    hospital_map = HospitalMap.load(map_file)
    total_amount = sum((r.amount for r in records), Decimal("0.00"))

    verdicts = classify_all(records, hospital_map)
    stats = summarise(verdicts, total_amount)
    first_verdict = next((v for v in verdicts if v.is_confirmed), None)
    batch_id = compute_batch_id(period, DICTIONARY_VERSION, input_fingerprint)

    batch_dir = Path(out_dir) / period
    batch_dir.mkdir(parents=True, exist_ok=True)

    detail_path = batch_dir / DETAIL_FILENAME
    pending_path = batch_dir / PENDING_FILENAME
    recon_path = batch_dir / RECONCILIATION_FILENAME
    manifest_path = batch_dir / MANIFEST_FILENAME
    dirty_path = batch_dir / DIRTY_FILENAME

    write_detail_csv(detail_path, verdicts)
    write_pending_csv(pending_path, verdicts)
    write_dirty_rows_csv(dirty_path, dirty_rows)
    write_reconciliation_report(
        recon_path,
        period=period,
        dictionary_version=DICTIONARY_VERSION,
        batch_id=batch_id,
        total_amount=stats["total_amount"],
        confirmed_amount=stats["confirmed_amount"],
        ambiguous_amount=stats["ambiguous_amount"],
        unaccounted=stats["unaccounted_amount"],
        verdicts=verdicts,
    )

    manifest = build_manifest(
        period=period,
        batch_id=batch_id,
        dictionary_version=DICTIONARY_VERSION,
        input_path=input_label,
        input_fingerprint=input_fingerprint,
        input_rows=input_rows,
        summary=stats,
        dirty_rows=len(dirty_rows),
        model_degraded=False,
        first_verdict=first_verdict,
    )
    write_manifest(manifest_path, manifest)

    artifacts = [detail_path, pending_path, recon_path, manifest_path]
    if dirty_rows:
        artifacts.append(dirty_path)

    return RunSummary(
        period=period,
        batch_id=batch_id,
        dictionary_version=DICTIONARY_VERSION,
        out_dir=batch_dir,
        summary=stats,
        dirty_rows=len(dirty_rows),
        warnings=list(warnings),
        first_verdict=first_verdict,
        artifacts=artifacts,
    )


def render_run_summary(result: RunSummary, input_path: str | Path) -> str:
    """渲染终端运行摘要。"""
    stats = result.summary
    lines: list[str] = []
    lines.append(f"收入费用归类 · 批次 {result.period}（口径版本 {result.dictionary_version}）")
    lines.append(f"  输入文件    {input_path}")
    lines.append(
        f"  读入流水    {stats['total_rows']} 行（脏行 {result.dirty_rows} 行已登记，不静默丢弃）"
    )
    lines.append(
        f"  已归入14类  {stats['confirmed_rows']} 行 · {stats['confirmed_amount']:.2f} 元"
        f" · 覆盖 {len(stats['categories'])} 个类目"
    )
    lines.append(
        f"  待人工裁定  {stats['ambiguous_rows']} 行 · {stats['ambiguous_amount']:.2f} 元"
    )
    lines.append(
        f"  未归属差额  {stats['unaccounted_amount']:.2f} 元（总额 − 已归入 − 待裁定）"
    )
    lines.append("  模型降级    否（本次只走确定性路径，未调用模型）")

    verdict = result.first_verdict
    if verdict is not None:
        span = ""
        if verdict.evidence_span:
            span = f"（项目名第 {verdict.evidence_span[0] + 1}-{verdict.evidence_span[1]} 字）"
        lines.append("")
        lines.append("首条归属")
        lines.append(f"  case_id     {verdict.case_id}")
        lines.append(
            f"  项目        {verdict.item_name}"
            f"（{verdict.dept_name or '科室缺失'} / {verdict.item_code or '无编码'}）"
        )
        lines.append(f"  归入        {verdict.category_name}（{verdict.category_code}）")
        lines.append(f"  命中方式    {verdict.match_source}")
        lines.append(f"  原文依据    「{verdict.evidence_text}」{span}")
        lines.append(f"  口径依据    {verdict.basis_ref}")
        lines.append(f"  可回指      {verdict.source_ref}")

    lines.append("")
    lines.append("产物")
    for artifact in result.artifacts:
        lines.append(f"  {artifact}")
    return "\n".join(lines)
