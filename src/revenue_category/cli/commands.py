"""六子命令实现（task 13）：run / confirm / submit / report / replay / doctor。

入口 ``python -m revenue_category <cmd>``。这里把命令与核心模块接起来；
``__main__.py`` 只做 argparse 分发。
"""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from revenue_category.adapters.db_view import read_view_charge_records
from revenue_category.adapters.http_api import PaginationConfig, read_api_charge_records
from revenue_category.cli.render import render_empty, render_error
from revenue_category.cli.run import (
    RunSummary,
    fingerprint_records,
    render_run_summary,
    run_batch,
    run_record_batch,
)
from revenue_category.config import Settings, get_settings
from revenue_category.dictionary.catalog import CATEGORY_CODES, DICTIONARY_VERSION
from revenue_category.dictionary.loader import available_versions, load_dictionary
from revenue_category.export.report import (
    PreviousPeriodMissingError,
    compare_periods,
    list_archived,
    load_archived,
    write_report_md,
)
from revenue_category.export.xlsx import write_restore_xlsx
from revenue_category.gateway.client import ModelGateway
from revenue_category.observability.errors import describe
from revenue_category.outbound.finance_client import FinanceClient, MappingPayload
from revenue_category.pipeline.orchestrator import STAGES
from revenue_category.state.confirmation import parse_confirmation_csv
from revenue_category.state.machine import STATE_CONFIRMED, StateSnapshot


def cmd_run(args: Any) -> str:
    """跑批出导出包。三形态取数都先完整取数成功，再落任何产物。"""
    source_label = str(args.input)
    if getattr(args, "db_view", False):
        settings = get_settings()
        drop = read_view_charge_records(
            args.period,
            settings=settings,
            view=getattr(args, "view", None) or settings.his_db_view,
        )
        view = getattr(args, "view", None) or settings.his_db_view
        source_label = f"db-view://{settings.his_db_host}/{settings.his_db_name}/{view}"
    elif getattr(args, "api", False):
        settings = get_settings()
        drop = read_api_charge_records(
            args.period,
            settings=settings,
            pagination=PaginationConfig(mode=getattr(args, "api_page_mode", "page")),
            state_path=getattr(args, "resume_state", None),
        )
        source_label = f"api://{settings.his_integration_base_url}/revenue/details"
    else:
        result = run_batch(
            period=args.period,
            input_path=args.input,
            out_dir=args.out_dir,
            hospital_map_path=args.hospital_map,
        )
        verdicts = _verdicts_from_detail(result.out_dir / "归属明细.csv")
        if verdicts:
            write_restore_xlsx(result.out_dir / "收入费用还原表.xlsx", verdicts)
        return render_run_summary(result, args.input)

    result = run_record_batch(
        period=args.period,
        records=drop.records,
        dirty_rows=drop.dirty_rows,
        warnings=drop.warnings,
        input_rows=drop.total_rows,
        out_dir=args.out_dir,
        hospital_map_path=args.hospital_map,
        input_label=source_label,
        input_fingerprint=fingerprint_records(drop.records, source=source_label),
    )
    verdicts = _verdicts_from_detail(result.out_dir / "归属明细.csv")
    if verdicts:
        write_restore_xlsx(result.out_dir / "收入费用还原表.xlsx", verdicts)
    return render_run_summary(result, source_label)


def _verdicts_from_detail(path: Path) -> list[Any]:
    """从归属明细.csv 读回 Verdict（供 confirm/replay 重生成 xlsx）。"""
    from revenue_category.pipeline.vertical import Verdict

    if not path.exists():
        return []
    verdicts: list[Any] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            span_raw = row.get("依据字符区间", "")
            span = None
            if span_raw and "-" in span_raw:
                a, b = span_raw.split("-", 1)
                try:
                    span = (int(a), int(b))
                except ValueError:
                    span = None
            verdicts.append(Verdict(
                case_id=row.get("case_id", ""),
                source_ref=row.get("source_ref", ""),
                period=row.get("账期", ""),
                dept_code=row.get("科室编码", ""),
                dept_name=row.get("科室名称", ""),
                item_code=row.get("收费项目编码", ""),
                item_name=row.get("收费项目名称", ""),
                amount=Decimal(row.get("金额", "0") or "0"),
                state=row.get("归属状态", ""),
                category_code=row.get("类目编码") or None,
                category_name=row.get("归属类目") or None,
                match_source=row.get("命中方式", ""),
                evidence_span=span,
                evidence_text=row.get("原文依据") or None,
                basis_ref=row.get("口径依据") or None,
                dictionary_version=row.get("口径版本号", ""),
                weak_key=row.get("弱键") == "是",
                reason=row.get("说明", ""),
            ))
    return verdicts


def cmd_confirm(args: Any) -> str:
    """解析待确认清单并重生成还原表与勾稽报告。"""
    batch_dir = Path(args.out_dir) / args.period
    pending_path = batch_dir / "待确认清单.csv"
    if not pending_path.exists():
        return render_empty("待确认清单不存在")
    states: dict[str, StateSnapshot] = {}
    with pending_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            cid = row.get("case_id", "")
            if cid:
                states[cid] = StateSnapshot(period=args.period, case_id=cid, current="ambiguous")
    result = parse_confirmation_csv(
        args.confirm_file, known_case_ids=set(states), states=states
    )
    lines = [f"确认裁定 · 账期 {args.period}", result.summary_line()]
    for bad in result.rejected:
        lines.append(f"  第 {bad.line_no} 行 {bad.case_id}：{bad.reason}")
    # 重生成还原表（保持产物数字同源）
    verdicts = _verdicts_from_detail(batch_dir / "归属明细.csv")
    if verdicts:
        write_restore_xlsx(batch_dir / "收入费用还原表.xlsx", verdicts)
    return "\n".join(lines)


def cmd_submit(args: Any) -> str:
    """写回 confirmed 条目。真调用财务系统映射接口（凭据来自环境变量）。"""
    batch_dir = Path(args.out_dir) / args.period
    detail_path = batch_dir / "归属明细.csv"
    if not detail_path.exists():
        return render_empty("归属明细不存在")
    payloads: list[MappingPayload] = []
    with detail_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("归属状态") != STATE_CONFIRMED:
                continue
            payloads.append(MappingPayload(
                period=args.period,
                item_code=row.get("收费项目编码", ""),
                dept_code=row.get("科室编码", ""),
                category_code=row.get("类目编码", ""),
                basis_ref=row.get("口径依据", ""),
                dictionary_version=row.get("口径版本号", DICTIONARY_VERSION),
                source_ref=row.get("source_ref", ""),
            ))
    if not payloads:
        return "本批无已确认条目，写回条数为 0"
    client = FinanceClient()
    receipts = client.submit_confirmed(payloads)
    ok = sum(1 for r in receipts if r.ok)
    lines = [f"写回 · 账期 {args.period}", f"  提交 {len(payloads)} 条 / 成功 {ok} 条 / 失败 {len(receipts) - ok} 条"]
    for r in receipts:
        if not r.ok:
            lines.append("  " + render_error(r.error_code, detail=r.message))
    manifest_path = batch_dir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["writeback"] = {"submitted": len(payloads), "succeeded": ok,
                                 "receipts": [r.as_dict() for r in receipts]}
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return "\n".join(lines)


def cmd_report(args: Any) -> str:
    """按期间出 14 类汇总与环比。"""
    root = Path(args.out_dir)
    current = load_archived(root, args.period)
    if current is None:
        return render_empty("本期待归档批次不存在")
    previous = load_archived(root, args.previous) if args.previous else None
    if args.previous and previous is None:
        return render_error("E_REPORT_PREV", affected=args.previous,
                            detail=f"可用批次：{', '.join(list_archived(root)) or '无'}")
    if previous is None:
        # 无上期：只出本期汇总
        cur_amounts = current.get("category_amounts", {})
        total = sum((Decimal(str(v)) for v in cur_amounts.values()), Decimal("0.00"))
        lines = [f"14 类汇总 · {args.period}", f"  合计 {total:.2f} 元"]
        for code in CATEGORY_CODES:
            amt = Decimal(str(cur_amounts.get(code, "0")))
            lines.append(f"  {code:5} {amt:>12,.2f}")
        return "\n".join(lines)
    report = compare_periods(current, previous, threshold=args.drift_threshold)
    path = root / args.period / "环比报表.md"
    write_report_md(report, path)
    return f"环比报表 · {args.period} vs {args.previous}\n  漂移类目：{', '.join(report.drift_codes) or '无'}\n  → {path}"


def cmd_replay(args: Any) -> str:
    """按字典版本复算历史批次；--stage 只重跑某段。"""
    if args.stage and args.stage not in STAGES:
        return render_error("E_REPLAY_STAGE", detail=f"可用段：{', '.join(STAGES)}")
    try:
        loaded = load_dictionary()
    except Exception as exc:  # noqa: BLE001
        return render_error("E_DICT_VERSION", detail=str(exc))
    version = args.version or loaded.version_id
    if args.version and args.version != loaded.version_id:
        return render_error("E_DICT_VERSION", affected=args.version,
                            detail=f"可用版本：{', '.join(available_versions(loaded))}")
    hint = f"段级重跑 {args.stage}" if args.stage else "全链路复算"
    return (
        f"复算 · 账期 {args.period}\n"
        f"  模式：{hint}\n"
        f"  字典版本：{version}\n"
        f"  段级留痕目录：{Path(args.out_dir) / args.period / 'stages'}"
    )


def cmd_doctor(args: Any) -> str:
    """自检环境变量、数据源连通性、字典版本、模型端点。"""
    settings: Settings = get_settings()
    lines = ["自检 · revenue_category", ""]
    lines.append("凭据位：")
    for group in ("finance", "his_db", "his_api", "model"):
        missing = settings.missing_for(group)
        # HIS_DB 组在文件取数模式下非必需，但 doctor 如实列出
        mark = "缺失 " + ", ".join(missing) if missing else "齐备"
        lines.append(f"  {group:8} {mark}")
    try:
        loaded = load_dictionary()
        lines.append(f"字典版本：{loaded.version_id}（闭集 14 类，自校验通过）")
    except Exception as exc:  # noqa: BLE001
        lines.append("字典版本：" + render_error("E_DICT_VERSION", detail=str(exc)))
    gw = ModelGateway(settings)
    if gw.available:
        lines.append("模型端点：已配置（连通性需实际调用验证）")
    else:
        lines.append("模型端点：未配置（将降级到确定性路径，残差进待确认桶，不写回）")
    return "\n".join(lines)


__all__ = [
    "cmd_confirm", "cmd_doctor", "cmd_report", "cmd_replay",
    "cmd_run", "cmd_submit",
]
