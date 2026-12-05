"""取数形态二 · 文件投递适配器（xlsx / csv / GB18030 / 合并表头）。

财务处从 HIS / 收费系统导出文件投进批处理，是最常见的一条路。
本模块只负责「把文件的一行取出来」；字段映射、金额精度、账期与弱键统一走
``adapters.common``，因此与视图 / 接口路线产出同一个 ``ChargeRecord``。

读不懂的行显式进脏行清单并保留原值，既不静默丢弃，也不因一条脏行让整批中断。
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from openpyxl import load_workbook

from revenue_category.adapters.base import AdapterError, AdapterSchemaError, RowIssue
from revenue_category.adapters.common import AdapterResult, check_schema, collect_row, text_of
from revenue_category.adapters.fieldmap import get_mapping

MAPPING = get_mapping("file")
HEADER_SCAN_ROWS = 10

#: 兼容旧调用方：DirtyRow / FileDropResult 现在就是三形态共用的结构。
DirtyRow = RowIssue
FileDropResult = AdapterResult


def _header_score(cells: list[object], external_names: set[str]) -> int:
    return sum(1 for cell in cells if text_of(cell) in external_names)


def _fill_merged_header(
    rows: list[list[object]], merged_ranges: list[tuple[int, int, int, int]], header_index: int
) -> None:
    """把横跨多列的合并表头值铺到本行，避免合并单元格造成假缺列。"""
    for min_row, min_col, max_row, max_col in merged_ranges:
        if min_row <= header_index + 1 <= max_row:
            value = rows[min_row - 1][min_col - 1] if min_row - 1 < len(rows) else ""
            for col in range(min_col - 1, min(max_col, len(rows[header_index]))):
                if not text_of(rows[header_index][col]):
                    rows[header_index][col] = value


def _detect_header(
    rows: list[list[object]],
    merged_ranges: list[tuple[int, int, int, int]],
) -> tuple[int, list[str]]:
    """探测真正的字段名行；多行 / 合并表头告警但不静默错列。"""
    external_names = set(MAPPING.external_to_internal)
    limit = min(HEADER_SCAN_ROWS, len(rows))
    scores = [_header_score(rows[i], external_names) for i in range(limit)]
    if not scores or max(scores) < 3:
        raise AdapterSchemaError(
            "前 10 行内未找到可识别表头；实际首行为 "
            + "、".join(text_of(c) for c in rows[0] if text_of(c)),
            affected="表头",
        )
    header_index = scores.index(max(scores))
    _fill_merged_header(rows, merged_ranges, header_index)
    warnings: list[str] = []
    if header_index > 0:
        warnings.append(f"多行表头：第 {header_index + 1} 行为字段名行，已按其列名映射")
    spanning = [
        f"{min_row}-{max_row}行/{min_col}-{max_col}列"
        for min_row, min_col, max_row, max_col in merged_ranges
        if min_row != max_row and min_row <= header_index + 2
    ]
    if spanning:
        warnings.append("合并表头：" + "、".join(spanning) + "，已按展开后的列名映射")
    return header_index, warnings


def _read_xlsx(path: Path) -> tuple[list[list[object]], list[tuple[int, int, int, int]], list[str]]:
    workbook = load_workbook(filename=path, read_only=False, data_only=True)
    try:
        sheet = workbook.active
        merged = [
            (r.min_row, r.min_col, r.max_row, r.max_col)
            for r in sheet.merged_cells.ranges
        ]
        return [list(row) for row in sheet.iter_rows(values_only=True)], merged, []
    finally:
        workbook.close()


def _read_csv(path: Path) -> tuple[list[list[object]], list[tuple[int, int, int, int]], list[str]]:
    raw = path.read_bytes()
    warnings: list[str] = []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gb18030")
        warnings.append("E_FILE_ENCODING 文件非 UTF-8，已按 GB18030 兜底解码，生僻字原样保留")
    return [list(row) for row in csv.reader(io.StringIO(text))], [], warnings


def read_charge_records(path: str | Path, period: str) -> FileDropResult:
    """读一份院内收入流水导出文件（xlsx / csv），产出统一结构与脏行清单。"""
    file_path = Path(path)
    if not file_path.exists():
        raise AdapterError(f"输入文件不存在：{file_path}", code="E_FILE_NOT_FOUND", affected=str(file_path))

    suffix = file_path.suffix.lower()
    if suffix == ".xlsx":
        rows, merged, warnings = _read_xlsx(file_path)
    elif suffix in (".csv", ".txt"):
        rows, merged, warnings = _read_csv(file_path)
    else:
        raise AdapterError(
            f"不支持的文件类型 {suffix or '(无扩展名)'}，仅接受 xlsx / csv",
            code="E_FILE_FORMAT",
            affected=file_path.name,
        )

    result = AdapterResult(warnings=warnings)
    if not rows:
        return result

    header_index, header_warnings = _detect_header(rows, merged)
    result.warnings.extend(header_warnings)
    header = [text_of(cell) for cell in rows[header_index]]
    check_schema(set(header), MAPPING, affected=file_path.name)

    header_end = header_index
    for min_row, _min_col, max_row, _max_col in merged:
        if min_row <= header_index + 1 <= max_row:
            header_end = max(header_end, max_row - 1)
    data_rows = rows[header_end + 1 :]
    external_names = set(MAPPING.external_to_internal)
    for index, cells in enumerate(data_rows, start=1):
        # 合并 / 多行表头的第二行若被探测漏掉，显式登记为表头残留，不误当流水。
        if _header_score(cells, external_names) >= 3:
            result.dirty_rows.append(
                RowIssue(
                    source_ref=f"row:{index:05d}",
                    reason="表头残留行：重复出现字段名，未计入流水",
                    raw={name: text_of(cell) for name, cell in zip(header, cells)},
                    code="E_HEADER_REPEAT",
                )
            )
            continue
        item = {name: cells[pos] if pos < len(cells) else "" for pos, name in enumerate(header)}
        if all(not text_of(value) for value in item.values()):
            result.dirty_rows.append(
                RowIssue(
                    source_ref=f"row:{index:05d}",
                    reason="整行空值",
                    raw={},
                    code="E_ROW_EMPTY",
                )
            )
            continue
        collect_row(result, item, index=index, period=period, mapping=MAPPING)

    result.total_rows = len(data_rows)
    return result


def write_dirty_rows_csv(path: str | Path, dirty_rows: list[RowIssue]) -> None:
    """把脏行清单落成 csv，保留原值供财务处回查。"""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    known_headers = [
        "账期", "科室编码", "科室名称", "收费项目编码", "收费项目名称",
        "金额", "方向", "收费时间", "source_ref", "原始行标识",
    ]
    extra_headers = sorted(
        {key for row in dirty_rows for key in row.raw if key not in known_headers}
    )
    fields = ["source_ref", "code", "reason", *known_headers, *extra_headers]
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        for row in dirty_rows:
            writer.writerow(
                [row.source_ref, row.code, row.reason]
                + [row.raw.get(name, "") for name in known_headers]
                + [row.raw.get(name, "") for name in extra_headers]
            )


__all__ = [
    "DirtyRow",
    "FileDropResult",
    "read_charge_records",
    "write_dirty_rows_csv",
]
