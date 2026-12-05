#!/usr/bin/env python3
"""压力集生成器（task 17）：Synthea 式合成 HIS 收入流水。

真实院内 HIS 流水本轮不可得，但规模与鲁棒性必须实测。本脚本按固定种子确定性产出
N 行真实形态收费流水：覆盖 14 类费用、8 个科室、约 8% 脏行（GB18030 生僻字项目名、
千分位金额字符串、括号负数冲红、零金额、缺失科室列、缺失 item_code、重复 source_ref、
超长项目名）。

- 同 seed 两次生成 sha256 一致（可重跑）；
- 生成过程**零网络请求**，断网降级后行为与输出一致；
- tests/samples/ 下的固定小样本只作单测边界样例，**不参与**规模与准确率结论。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import random
from pathlib import Path

# 14 类费用 + 每类的示例项目名（合成集用）
CATEGORY_ITEMS: dict[str, list[str]] = {
    "BED": ["普通床位费", "病房床位费", "监护床位费"],
    "DIAG": ["诊查费", "主任医师查房费", "医事诊察费"],
    "EXAM": ["检查费", "胸部CT平扫费", "心脏彩色多普勒超声"],
    "LAB": ["化验费", "血常规检验费", "生化全套检验"],
    "TREAT": ["治疗费", "雾化吸入治疗费", "动态心电监测"],
    "SURG": ["手术费", "清创缝合术费", "腹腔镜胆囊切除"],
    "NURS": ["护理费", "静脉输液护理费", "一级护理费"],
    "MATL": ["卫生材料费", "医用纱布敷料费", "一次性注射器"],
    "WMD": ["西药费", "注射用头孢曲松钠", "氯化钠注射液"],
    "HMD": ["中药饮片费", "黄芪饮片", "当归饮片"],
    "CPM": ["中成药费", "血塞通注射液", "复方丹参滴丸"],
    "GEN": ["一般诊疗费", "一般诊疗服务费", "门诊诊疗费"],
    "REG": ["挂号费", "专家门诊挂号费", "挂号诊疗费"],
    "OTH": ["其他费用", "救护车使用费", "陪护床使用费"],
}
DEPTS = [
    ("0101", "呼吸内科"), ("0102", "神经内科"), ("0201", "放射科"),
    ("0301", "检验科"), ("0401", "普通外科"), ("0501", "呼吸治疗室"),
    ("0801", "西药房"), ("1201", "急诊科"),
]
RARE_CHARS = "㿗㙻䶮𠮷"  # GB18030 生僻字（四字节区）


def generate_rows(rows: int, seed: int, period: str) -> tuple[list[dict[str, str]], dict[str, int]]:
    """确定性生成 N 行。返回 (行列表, 脏形态计数)。"""
    rng = random.Random(seed)
    codes = list(CATEGORY_ITEMS.keys())
    out: list[dict[str, str]] = []
    dirty = {
        "rare_char": 0, "thousands": 0, "paren_negative": 0, "zero_amount": 0,
        "missing_dept": 0, "missing_item_code": 0, "duplicate_ref": 0, "long_name": 0,
    }
    refs: list[str] = []

    for i in range(1, rows + 1):
        code = codes[rng.randrange(len(codes))]
        name = rng.choice(CATEGORY_ITEMS[code])
        dept_code, dept_name = DEPTS[rng.randrange(len(DEPTS))]
        amount = round(rng.uniform(5, 800), 2)
        amount_text = f"{amount:.2f}"
        direction = "收入"
        ref = f"STRESS-{period}-{i:06d}"

        roll = rng.random()
        # 约 8% 脏行，分散到八类形态
        item_code = f"{code}{i:05d}"
        if roll < 0.01:
            name = name + rng.choice(RARE_CHARS)
            dirty["rare_char"] += 1
        elif roll < 0.02:
            amount_text = f"{amount:,.2f}"
            dirty["thousands"] += 1
        elif roll < 0.03:
            amount_text = f"({amount:.2f})"
            direction = "冲红"
            dirty["paren_negative"] += 1
        elif roll < 0.04:
            amount_text = "0.00"
            dirty["zero_amount"] += 1
        elif roll < 0.05:
            dept_code, dept_name = "", ""
            dirty["missing_dept"] += 1
        elif roll < 0.06:
            item_code = ""
            dirty["missing_item_code"] += 1
        elif roll < 0.07 and refs:
            ref = refs[rng.randrange(len(refs))]
            dirty["duplicate_ref"] += 1
        elif roll < 0.08:
            name = name + "（" + "超长项目名" * 24 + "）"
            dirty["long_name"] += 1
        refs.append(ref)

        out.append({
            "账期": period,
            "科室编码": dept_code,
            "科室名称": dept_name,
            "收费项目编码": item_code,
            "收费项目名称": name,
            "金额": amount_text,
            "方向": direction,
            "收费时间": f"{period}-15 10:00:00",
            "source_ref": ref,
            "_category_hint": code,  # 仅生成器内部标注，导出时剔除，不参与判定
        })
    return out, dirty


def write_csv(rows: list[dict[str, str]], path: str | Path) -> Path:
    """写出 csv（UTF-8 BOM，Excel 可直读；生僻字原样保留）。"""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    headers = ["账期", "科室编码", "科室名称", "收费项目编码", "收费项目名称",
               "金额", "方向", "收费时间", "source_ref"]
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return out


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="确定性合成 HIS 收入流水压力集")
    parser.add_argument("--rows", type=int, default=12000)
    parser.add_argument("--seed", type=int, default=20261001)
    parser.add_argument("--period", default="2026-10")
    parser.add_argument("--out", default=None, help="输出 csv 路径，默认 tests/stress/his-revenue-stress.csv")
    parser.add_argument("--report", default=None, help="证据报告路径，默认 reports/stress-dataset.md")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    out = Path(args.out) if args.out else root / "tests" / "stress" / "his-revenue-stress.csv"
    report = Path(args.report) if args.report else root / "reports" / "stress-dataset.md"

    rows, dirty = generate_rows(args.rows, args.seed, args.period)
    write_csv(rows, out)
    digest = sha256_file(out)
    total_dirty = sum(dirty.values())

    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        "\n".join([
            "# 压力集数据说明",
            "",
            "**合成集，非院内真实数据。** 仅用于规模与鲁棒性验收，不参与准确率结论。",
            "",
            f"- 行数：{args.rows}",
            f"- 种子：{args.seed}（同种子两次生成文件 sha256 一致）",
            f"- 账期：{args.period}",
            f"- 文件：{out.relative_to(root) if out.is_relative_to(root) else out}",
            f"- 文件 sha256：`{digest}`",
            f"- 脏行条数：{total_dirty}（占比 {total_dirty / args.rows * 100:.2f}%）",
            "",
            "## 脏形态分布",
            "",
            "| 形态 | 条数 |",
            "| --- | ---: |",
        ] + [f"| {k} | {v} |" for k, v in dirty.items()])
        + "\n",
        encoding="utf-8",
    )
    print(f"生成 {args.rows} 行 → {out}")
    print(f"sha256={digest} 脏行 {total_dirty}（{total_dirty / args.rows * 100:.2f}%）")
    print(f"证据报告 → {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
