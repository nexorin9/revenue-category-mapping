"""4 sheet 收入费用还原表（task 10）+ xlsx 三态（task 43）。

财务月报直接读这张表，因此它必须是能被人逐条复核的**核查型表格**：列宽、数字右对齐、
状态底色一律走 tokens/xlsx_tokens.py；导出包零患者标识（白名单列）。

四 sheet：14 类汇总 / 逐条明细 / 归属歧义 / 口径反查。
三态：空批次 sheet 给提示行、待确认行整行底色、勾稽不平行整行底色。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment

from revenue_category.dictionary.catalog import CATEGORY_CODES, CATEGORY_BY_CODE
from revenue_category.pipeline.vertical import STATE_CONFIRMED, Verdict
from revenue_category.tokens import xlsx_tokens as TOK

SHEET_SUMMARY = "14 类汇总"
SHEET_DETAIL = "逐条明细"
SHEET_AMBIGUITY = "归属歧义"
SHEET_LOOKUP = "口径反查"
SHEETS = (SHEET_SUMMARY, SHEET_DETAIL, SHEET_AMBIGUITY, SHEET_LOOKUP)

# 白名单列：禁止任何患者标识字段进入导出
FORBIDDEN_HEADERS = ("姓名", "住院号", "证件号", "身份证", "患者", "bed_no", "patient")


def _assert_no_patient_columns(headers: list[str]) -> None:
    for header in headers:
        for forbidden in FORBIDDEN_HEADERS:
            if forbidden in header:
                raise ValueError(f"导出表含禁用列：{header!r}（零患者标识硬约束）")


def _style_header(ws, headers: list[str], widths: dict[str, float] | None = None) -> None:
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = TOK.header_font()
        cell.fill = TOK.solid_fill(TOK.COLOR_HEADER_FILL)
        cell.alignment = TOK.cell_alignment(TOK.ALIGN_LEFT)
        cell.border = TOK.bottom_border()
        if widths:
            key = str(header).lower()
            width = widths.get(key) or widths.get(header)
            if width:
                ws.column_dimensions[cell.column_letter].width = width
    ws.row_dimensions[1].height = TOK.ROW_HEIGHT_HEADER
    ws.freeze_panes = "A2"


def _empty_notice(ws, message: str, col_span: int = 4) -> None:
    """空态：给提示行，不给一张空白页。"""
    ws.cell(row=2, column=1, value=message)
    ws.cell(row=2, column=1).font = TOK.body_font(color=TOK.COLOR_MUTED_TEXT)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_span)


def _sheet_summary(wb: Workbook, verdicts: list[Verdict]) -> None:
    ws = wb.create_sheet(SHEET_SUMMARY)
    headers = ["类目编码", "类目名称", "条数", "金额（元）", "占比"]
    _assert_no_patient_columns(headers)
    _style_header(ws, headers, TOK.SUMMARY_COLUMN_WIDTHS)

    confirmed = [v for v in verdicts if v.state == STATE_CONFIRMED]
    total = sum((v.amount for v in confirmed), 0)  # type: ignore[arg-type]
    buckets: dict[str, list[Verdict]] = {}
    for v in confirmed:
        if v.category_code:
            buckets.setdefault(v.category_code, []).append(v)

    if not buckets:
        _empty_notice(ws, "本期无已归入 14 类的流水，请检查取数区间或查看待确认清单。", 5)
        return

    from decimal import Decimal

    for row_idx, code in enumerate(CATEGORY_CODES, start=2):
        items = buckets.get(code, [])
        amount = sum((i.amount for i in items), Decimal("0.00"))
        share = (amount / total) if total else Decimal("0.00")  # type: ignore[operator]
        cat = CATEGORY_BY_CODE.get(code)
        values = [code, cat.name if cat else code, len(items), float(amount), float(share)]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.font = TOK.body_font()
            cell.alignment = TOK.cell_alignment(TOK.ALIGN_RIGHT if col >= 3 else TOK.ALIGN_LEFT)
            if col == 4:
                cell.number_format = TOK.NUMBER_FORMAT_MONEY
                if amount < 0:
                    cell.font = TOK.body_font(color=TOK.COLOR_NEGATIVE_TEXT)
            if col == 5:
                cell.number_format = TOK.NUMBER_FORMAT_PERCENT
        ws.row_dimensions[row_idx].height = TOK.ROW_HEIGHT_BODY


def _sheet_detail(wb: Workbook, verdicts: list[Verdict]) -> None:
    ws = wb.create_sheet(SHEET_DETAIL)
    headers = ["case_id", "source_ref", "归属类目", "类目编码", "命中方式", "原文依据",
               "依据区间", "金额", "归属状态", "口径版本号", "弱键"]
    _assert_no_patient_columns(headers)
    _style_header(ws, headers, TOK.DETAIL_COLUMN_WIDTHS)

    if not verdicts:
        _empty_notice(ws, "本期没有取到流水，检查取数区间与视图条件。", 11)
        return

    for row_idx, v in enumerate(verdicts, start=2):
        span = f"{v.evidence_span[0]}-{v.evidence_span[1]}" if v.evidence_span else ""
        values = [
            v.case_id, v.source_ref, v.category_name or "", v.category_code or "",
            v.match_source, v.evidence_text or "", span, float(v.amount), v.state,
            v.dictionary_version, "是" if v.weak_key else "否",
        ]
        fill = TOK.FILL_PENDING if v.state != STATE_CONFIRMED else TOK.FILL_NORMAL
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.font = TOK.body_font()
            cell.alignment = TOK.cell_alignment(TOK.ALIGN_RIGHT if col == 8 else TOK.ALIGN_LEFT)
            if fill:
                cell.fill = TOK.solid_fill(fill)
            if col == 8:
                cell.number_format = TOK.NUMBER_FORMAT_MONEY
                if v.amount < 0:
                    cell.font = TOK.body_font(color=TOK.COLOR_NEGATIVE_TEXT)
        ws.row_dimensions[row_idx].height = TOK.ROW_HEIGHT_BODY


def _sheet_ambiguity(wb: Workbook, verdicts: list[Verdict]) -> None:
    ws = wb.create_sheet(SHEET_AMBIGUITY)
    headers = ["case_id", "source_ref", "项目名称", "科室", "金额", "候选类别",
               "action", "category_code", "reviewer", "reviewed_at"]
    _assert_no_patient_columns(headers)
    _style_header(ws, headers, TOK.AMBIGUITY_COLUMN_WIDTHS)

    pending = [v for v in verdicts if v.state != STATE_CONFIRMED]
    if not pending:
        _empty_notice(ws, "本期无归属歧义，全部流水已确定归属。", 10)
        return

    for row_idx, v in enumerate(pending, start=2):
        candidates = v.category_code or "待裁定"
        values = [v.case_id, v.source_ref, v.item_name, v.dept_name, float(v.amount),
                  candidates, "", "", "", ""]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.font = TOK.body_font()
            cell.alignment = TOK.cell_alignment(TOK.ALIGN_RIGHT if col == 5 else TOK.ALIGN_LEFT)
            cell.fill = TOK.solid_fill(TOK.FILL_PENDING)  # 待确认行整行底色
            if col == 5:
                cell.number_format = TOK.NUMBER_FORMAT_MONEY
        ws.row_dimensions[row_idx].height = TOK.ROW_HEIGHT_BODY


def _sheet_lookup(wb: Workbook, verdicts: list[Verdict]) -> None:
    ws = wb.create_sheet(SHEET_LOOKUP)
    headers = ["收费项目编码", "收费项目名称", "科室编码", "归属类目", "类目编码", "原文依据", "口径版本号"]
    _assert_no_patient_columns(headers)
    _style_header(ws, headers, TOK.LOOKUP_COLUMN_WIDTHS)

    if not verdicts:
        _empty_notice(ws, "本期无可反查的归属记录。", 7)
        return

    seen: set[tuple[str, str]] = set()
    row_idx = 2
    for v in verdicts:
        key = (v.item_code, v.dept_code)
        if key in seen:
            continue
        seen.add(key)
        values = [v.item_code, v.item_name, v.dept_code, v.category_name or "",
                  v.category_code or "", v.evidence_text or "", v.dictionary_version]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.font = TOK.body_font()
            cell.alignment = TOK.cell_alignment(TOK.ALIGN_LEFT)
        ws.row_dimensions[row_idx].height = TOK.ROW_HEIGHT_BODY
        row_idx += 1


def write_restore_xlsx(path: str | Path, verdicts: list[Verdict]) -> Path:
    """落 4 sheet 收入费用还原表。"""
    wb = Workbook()
    wb.remove(wb.active)
    _sheet_summary(wb, verdicts)
    _sheet_detail(wb, verdicts)
    _sheet_ambiguity(wb, verdicts)
    _sheet_lookup(wb, verdicts)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


__all__ = [
    "FORBIDDEN_HEADERS",
    "SHEETS",
    "SHEET_AMBIGUITY",
    "SHEET_DETAIL",
    "SHEET_LOOKUP",
    "SHEET_SUMMARY",
    "write_restore_xlsx",
]
