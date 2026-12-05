"""导出包里的可核对产物：逐条明细、待确认清单与勾稽报告。

- ``归属明细.csv``：逐条流水 + 归属类目 + 原文依据片段 + 口径依据 + 口径版本号。
- ``待确认清单.csv``：歧义条目，财务主管在这张表上逐条裁定（归哪一类 / 拒判）。
- ``勾稽报告.md``：本期金额口径与差额，不平**如实报不平**，不静默抹平。

导出包只含 ChargeRecord 的非患者字段——白名单列，**零患者标识**。
"""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

from revenue_category.pipeline.vertical import STATE_CONFIRMED, Verdict

DETAIL_HEADERS: tuple[str, ...] = (
    "case_id",
    "source_ref",
    "账期",
    "科室编码",
    "科室名称",
    "收费项目编码",
    "收费项目名称",
    "金额",
    "冲红方向",
    "归属状态",
    "归属类目",
    "类目编码",
    "命中方式",
    "原文依据",
    "依据字符区间",
    "口径依据",
    "口径版本号",
    "弱键",
    "说明",
)

PENDING_HEADERS: tuple[str, ...] = (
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
)


def write_detail_csv(path: str | Path, verdicts: list[Verdict]) -> None:
    """落逐条归属明细。"""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(DETAIL_HEADERS)
        for v in verdicts:
            span = f"{v.evidence_span[0]}-{v.evidence_span[1]}" if v.evidence_span else ""
            writer.writerow(
                [
                    v.case_id,
                    v.source_ref,
                    v.period,
                    v.dept_code,
                    v.dept_name,
                    v.item_code,
                    v.item_name,
                    f"{v.amount:.2f}",
                    "冲红" if v.amount < 0 else "收入",
                    v.state,
                    v.category_name or "",
                    v.category_code or "",
                    v.match_source,
                    v.evidence_text or "",
                    span,
                    v.basis_ref or "",
                    v.dictionary_version,
                    "是" if v.weak_key else "否",
                    v.reason,
                ]
            )


def write_pending_csv(path: str | Path, verdicts: list[Verdict]) -> None:
    """落待确认清单：歧义条目，供财务主管逐条裁定。"""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pending = [v for v in verdicts if v.state != STATE_CONFIRMED]
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(PENDING_HEADERS)
        for v in pending:
            writer.writerow(
                [
                    v.case_id,
                    v.source_ref,
                    v.item_name,
                    v.dept_name,
                    f"{v.amount:.2f}",
                    "",  # 候选类别：留给裁定人填写
                    "",  # action: confirm / reject
                    "",  # category_code
                    "",  # reviewer
                    "",  # reviewed_at
                ]
            )


def write_reconciliation_report(
    path: str | Path,
    *,
    period: str,
    dictionary_version: str,
    batch_id: str,
    total_amount: Decimal,
    confirmed_amount: Decimal,
    ambiguous_amount: Decimal,
    unaccounted: Decimal,
    verdicts: list[Verdict],
) -> None:
    """落勾稽报告：逐类金额、占比、差额与不平项清单。"""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    buckets: dict[str, list[Verdict]] = {}
    for v in verdicts:
        if v.state == STATE_CONFIRMED and v.category_code:
            buckets.setdefault(v.category_code, []).append(v)

    lines: list[str] = []
    lines.append(f"# 收入费用勾稽报告 · {period}")
    lines.append("")
    lines.append(f"- 批次号：`{batch_id}`")
    lines.append(f"- 口径版本号：`{dictionary_version}`")
    lines.append("")
    lines.append("## 一、金额口径")
    lines.append("")
    lines.append("| 项 | 金额（元） | 说明 |")
    lines.append("| --- | ---: | --- |")
    lines.append(f"| 本期收入总额 | {total_amount:.2f} | 全部读入流水金额合计 |")
    lines.append(f"| 已归入 14 类 | {confirmed_amount:.2f} | 确定性路径已给出归属的金额 |")
    lines.append(f"| 待人工裁定 | {ambiguous_amount:.2f} | 歧义桶金额，裁定后进入 14 类 |")
    lines.append(f"| 未归属差额 | {unaccounted:.2f} | 总额 − 已归入 − 待裁定，应为 0.00 |")
    lines.append("")
    lines.append("## 二、14 类逐类金额")
    lines.append("")
    lines.append("| 类目 | 条数 | 金额（元） | 占比 |")
    lines.append("| --- | ---: | ---: | ---: |")
    if confirmed_amount > 0:
        for code, items in sorted(buckets.items()):
            amount = sum((i.amount for i in items), Decimal("0.00"))
            share = (amount / confirmed_amount * 100) if confirmed_amount else Decimal("0.00")
            name = items[0].category_name or code
            lines.append(f"| {name} | {len(items)} | {amount:.2f} | {share:.2f}% |")
    else:
        lines.append("| （本期无已归入金额） | 0 | 0.00 | 0.00% |")
    lines.append("")
    lines.append("## 三、勾稽结论")
    lines.append("")
    if unaccounted == Decimal("0.00"):
        lines.append("未归属差额为 0.00 元：本期读入的每一笔金额都已进入「已归入」或「待人工裁定」，没有金额在解析环节丢失。")
    else:
        lines.append(
            f"**未归属差额 {unaccounted:.2f} 元**：存在既未归入 14 类、也未进入歧义桶的金额，"
            "按不平如实报出，不做比例摊派抹平。"
        )
    lines.append("")
    lines.append(
        "> 依据：《医疗保障基金结算清单填写规范》医疗收费信息分区"
        "（医保办发〔2021〕34 号）；勾稽关系见苏医保办发〔2021〕38 号修订要点。"
    )
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
