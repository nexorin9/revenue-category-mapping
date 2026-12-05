"""导出表格（收入费用还原表）的**视觉骨架**（灰度）。

这个模块只回答一个问题：**财务主管在 Excel 里打开还原表时，四个 sheet 应该长什么样**——
列宽、数字对齐、状态底色、冻结窗格、哪一行要人管，全部先定下来。

规矩：

- **不接业务逻辑**：样例数据写死在模块里，不读文件、不碰归类内核。
- **只用令牌**：列宽、行高、数字格式、字体、底色全部取自
  :mod:`revenue_category.tokens.xlsx_tokens`，本模块不出现裸色值。
- **零患者标识**：样例行只含收费口径字段，不含姓名 / 住院号 / 证件号。

四个 sheet 与后续 ``export/xlsx.py`` 保持一致：
``14 类汇总`` / ``逐条明细`` / ``归属歧义`` / ``口径反查``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from revenue_category.tokens.xlsx_tokens import (
    ALIGN_CENTER,
    ALIGN_LEFT,
    ALIGN_RIGHT,
    AMBIGUITY_COLUMN_WIDTHS,
    COLOR_MUTED_TEXT,
    COLOR_NEGATIVE_TEXT,
    DETAIL_COLUMN_WIDTHS,
    FILL_ALERT,
    FILL_NEUTRAL,
    FILL_PENDING,
    LOOKUP_COLUMN_WIDTHS,
    NUMBER_FORMAT_MONEY,
    NUMBER_FORMAT_PERCENT,
    ROW_HEIGHT_BODY,
    ROW_HEIGHT_HEADER,
    SUMMARY_COLUMN_WIDTHS,
    body_font,
    bottom_border,
    cell_alignment,
    header_font,
    solid_fill,
)

#: 样例口径版本号（与终端骨架一致）
SAMPLE_DICTIONARY_VERSION = "b9a59bbe64a2334d"


@dataclass(frozen=True)
class SheetSpec:
    """一个 sheet 的骨架定义：表头、列宽、金额列、冻结窗格。"""

    title: str
    headers: tuple[str, ...]
    widths: dict[str, float] = field(default_factory=dict)
    money_columns: tuple[str, ...] = ()
    percent_columns: tuple[str, ...] = ()
    freeze: str = "A2"

    @property
    def column_keys(self) -> tuple[str, ...]:
        """列语义键（与表头一一对应，宽度按语义键取）。"""
        return HEADER_KEYS[self.title]


#: 表头 → 列语义键（宽度表按语义键组织，导出模块换列序也不必改宽度）
HEADER_KEYS: dict[str, tuple[str, ...]] = {
    "14 类汇总": ("category_code", "category_name", "rows", "amount", "share"),
    "逐条明细": (
        "case_id",
        "source_ref",
        "dept_name",
        "item_code",
        "item_name",
        "amount",
        "state",
        "category_name",
        "category_code",
        "match_source",
        "evidence_text",
        "evidence_span",
        "dictionary_version",
    ),
    "归属歧义": (
        "case_id",
        "source_ref",
        "item_name",
        "dept_name",
        "amount",
        "candidates",
        "action",
        "category_code",
        "reviewer",
        "reviewed_at",
    ),
    "口径反查": (
        "item_code",
        "item_name",
        "dept_code",
        "category_name",
        "category_code",
        "evidence_text",
        "dictionary_version",
    ),
}

#: 四个 sheet 的骨架定义（顺序即还原表的阅读顺序）
SHEET_SPECS: tuple[SheetSpec, ...] = (
    SheetSpec(
        title="14 类汇总",
        headers=("类目编码", "类目名称", "条数", "金额（元）", "占比"),
        widths=SUMMARY_COLUMN_WIDTHS,
        money_columns=("amount",),
        percent_columns=("share",),
    ),
    SheetSpec(
        title="逐条明细",
        headers=(
            "case_id",
            "source_ref",
            "科室名称",
            "收费项目编码",
            "收费项目名称",
            "金额",
            "归属状态",
            "归属类目",
            "类目编码",
            "命中方式",
            "原文依据",
            "依据字符区间",
            "口径版本号",
        ),
        widths=DETAIL_COLUMN_WIDTHS,
        money_columns=("amount",),
        freeze="B2",
    ),
    SheetSpec(
        title="归属歧义",
        headers=(
            "case_id",
            "source_ref",
            "收费项目名称",
            "科室名称",
            "金额",
            "候选类别",
            "action",
            "category_code",
            "reviewer",
            "reviewed_at",
        ),
        widths=AMBIGUITY_COLUMN_WIDTHS,
        money_columns=("amount",),
    ),
    SheetSpec(
        title="口径反查",
        headers=(
            "收费项目编码",
            "收费项目名称",
            "科室编码",
            "归属类目",
            "类目编码",
            "依据片段",
            "口径版本号",
        ),
        widths=LOOKUP_COLUMN_WIDTHS,
    ),
)

#: 样例数据：14 类汇总（末行演示「勾稽不平」异常态整行底色）
SUMMARY_ROWS: tuple[tuple[object, ...], ...] = (
    ("BED", "床位", 8, Decimal("3240.00"), Decimal("0.4635")),
    ("DIAG", "诊察", 6, Decimal("1180.00"), Decimal("0.1687")),
    ("EXAM", "检查", 5, Decimal("980.00"), Decimal("0.1401")),
    ("LAB", "化验", 4, Decimal("760.00"), Decimal("0.1087")),
    ("TREAT", "治疗", 3, Decimal("512.00"), Decimal("0.0732")),
    ("未归属差额", "—", 5, Decimal("3705.00"), Decimal("0.0000")),
)

#: 样例数据：逐条明细（含一条负数冲红行，演示负数字色）
DETAIL_ROWS: tuple[tuple[object, ...], ...] = (
    (
        "2026-10-00001",
        "row:00001",
        "心血管内科",
        "01010100",
        "普通床位费",
        Decimal("1200.00"),
        "已确认",
        "床位",
        "BED",
        "item_code_exact",
        "普通床位费",
        "0-5",
        SAMPLE_DICTIONARY_VERSION,
    ),
    (
        "2026-10-00002",
        "row:00002",
        "呼吸内科",
        "01020100",
        "副主任医师查房费",
        Decimal("45.00"),
        "已确认",
        "诊察",
        "DIAG",
        "item_code_exact",
        "查房费",
        "5-8",
        SAMPLE_DICTIONARY_VERSION,
    ),
    (
        "2026-10-00019",
        "row:00019",
        "心血管内科",
        "01010199",
        "床位费退费（冲红）",
        Decimal("-300.00"),
        "已确认",
        "床位",
        "BED",
        "item_code_exact",
        "床位费",
        "0-3",
        SAMPLE_DICTIONARY_VERSION,
    ),
)

#: 样例数据：归属歧义（整行待确认底色）
AMBIGUITY_ROWS: tuple[tuple[object, ...], ...] = (
    ("2026-10-00028", "row:00028", "肺㿗瘵复查检查费", "感染科", Decimal("210.00"), "检查 / 化验", "", "", "", ""),
    ("2026-10-00030", "row:00030", "一次性材料（加收）", "骨科", Decimal("35.00"), "卫生材料", "", "", "", ""),
    ("2026-10-00031", "row:00031", "床位费（单间）", "心血管内科", Decimal("1500.00"), "床位", "", "", "", ""),
)

#: 样例数据：口径反查
LOOKUP_ROWS: tuple[tuple[object, ...], ...] = (
    ("01010100", "普通床位费", "0101", "床位", "BED", "普通床位费", SAMPLE_DICTIONARY_VERSION),
    ("01020100", "副主任医师查房费", "0102", "诊察", "DIAG", "查房费", SAMPLE_DICTIONARY_VERSION),
    ("01050021", "一次性材料（加收）", "0105", "卫生材料", "MATL", "一次性材料", SAMPLE_DICTIONARY_VERSION),
)


def describe_sheets() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """返回四个 sheet 的名字与表头（供 CLI / 测试核对）。"""
    return tuple((spec.title, spec.headers) for spec in SHEET_SPECS)


def _write_header(worksheet, spec: SheetSpec) -> None:
    """写表头：中性底色 + 加粗 + 发丝分隔线 + 冻结窗格 + 自动筛选。"""
    keys = spec.column_keys
    for index, header in enumerate(spec.headers, start=1):
        cell = worksheet.cell(row=1, column=index, value=header)
        cell.font = header_font()
        cell.fill = solid_fill(FILL_NEUTRAL)
        cell.alignment = cell_alignment(ALIGN_CENTER)
        cell.border = bottom_border()
    worksheet.row_dimensions[1].height = ROW_HEIGHT_HEADER

    for index, key in enumerate(keys, start=1):
        letter = get_column_letter(index)
        worksheet.column_dimensions[letter].width = spec.widths.get(key, 14)

    worksheet.freeze_panes = spec.freeze
    worksheet.auto_filter.ref = (
        f"A1:{get_column_letter(len(spec.headers))}{max(1, 1)}"
    )


def _write_row(worksheet, spec: SheetSpec, row_index: int, values: tuple[object, ...], *, fill: str | None = None) -> None:
    """写一行数据：金额右对齐 + 负数字色，状态底色走令牌。"""
    keys = spec.column_keys
    for index, (key, value) in enumerate(zip(keys, values), start=1):
        cell = worksheet.cell(row=row_index, column=index, value=value)
        if key in spec.money_columns:
            cell.alignment = cell_alignment(ALIGN_RIGHT)
            cell.number_format = NUMBER_FORMAT_MONEY
            if isinstance(value, Decimal) and value < 0:
                cell.font = body_font(color=COLOR_NEGATIVE_TEXT)
            else:
                cell.font = body_font()
        elif key in spec.percent_columns:
            cell.alignment = cell_alignment(ALIGN_RIGHT)
            cell.number_format = NUMBER_FORMAT_PERCENT
            cell.font = body_font()
        elif key in ("state", "action"):
            cell.alignment = cell_alignment(ALIGN_CENTER)
            cell.font = body_font()
        elif key in ("evidence_text", "dictionary_version", "candidates"):
            cell.alignment = cell_alignment(ALIGN_LEFT)
            cell.font = body_font(color=COLOR_MUTED_TEXT)
        else:
            cell.alignment = cell_alignment(ALIGN_LEFT)
            cell.font = body_font()
        if fill is not None:
            cell.fill = solid_fill(fill)
    worksheet.row_dimensions[row_index].height = ROW_HEIGHT_BODY


def write_xlsx_skeleton(path: str | Path) -> Path:
    """写出还原表骨架样例（四个 sheet + 样例行），返回落盘路径。"""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    workbook.remove(workbook.active)

    for spec, rows, row_fill in (
        (SHEET_SPECS[0], SUMMARY_ROWS, None),
        (SHEET_SPECS[1], DETAIL_ROWS, None),
        (SHEET_SPECS[2], AMBIGUITY_ROWS, FILL_PENDING),
        (SHEET_SPECS[3], LOOKUP_ROWS, None),
    ):
        worksheet = workbook.create_sheet(title=spec.title)
        _write_header(worksheet, spec)
        for offset, values in enumerate(rows, start=2):
            fill = row_fill
            # 14 类汇总的末行是「未归属差额」，演示勾稽不平的异常态底色
            if spec.title == "14 类汇总" and offset == len(SUMMARY_ROWS) + 1:
                fill = FILL_ALERT
            _write_row(worksheet, spec, offset, values, fill=fill)

    workbook.save(out_path)
    return out_path


__all__ = [
    "AMBIGUITY_ROWS",
    "DETAIL_ROWS",
    "HEADER_KEYS",
    "LOOKUP_ROWS",
    "SAMPLE_DICTIONARY_VERSION",
    "SHEET_SPECS",
    "SUMMARY_ROWS",
    "SheetSpec",
    "describe_sheets",
    "write_xlsx_skeleton",
]
