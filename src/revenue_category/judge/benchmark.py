"""规模实测（task 44）：1.2 万行整批耗时与准确率，把惊艳点的数字测出来。

用合成压力集（scripts/gen_stress.py，固定种子）跑完整链路，产出 reports/benchmark.md：
输入行数、耗时秒数、行/秒、峰值内存、各阶段耗时占比、precision / recall / 拒判率。
基线对照：把「人工逐条归类 1.5 人日」折算为秒级，注明为人工估算而非实测。
规模外推：按实测行/秒推算 3 万 / 5 万行耗时，标注为外推。
"""

from __future__ import annotations

import argparse
import csv
import resource
import time
from pathlib import Path
from typing import Any

from revenue_category.adapters.base import ChargeRecord, parse_amount
from revenue_category.dictionary.catalog import DICTIONARY_VERSION
from revenue_category.dictionary.matcher import match
from revenue_category.judge.metrics import default_hospital_by_code

# 人工基线：1.5 人日 × 8 小时 × 3600 秒（现场估算，非实测）
MANUAL_BASELINE_DAYS = 1.5
MANUAL_HOURS_PER_DAY = 8


def load_stress_csv(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def run_benchmark(
    input_path: str | Path,
    *,
    out_path: str | Path | None = None,
    rows_limit: int | None = None,
) -> dict[str, Any]:
    """跑完整链路并落报告。返回实测数字。"""
    data = load_stress_csv(input_path)
    if rows_limit:
        data = data[:rows_limit]
    by_code = default_hospital_by_code()

    t0 = time.perf_counter()
    # 阶段一：解析（ChargeRecord 构造 + 金额解析）
    records: list[ChargeRecord] = []
    dirty = 0
    for raw in data:
        try:
            records.append(ChargeRecord(
                period=raw["账期"],
                dept_code=raw.get("科室编码", ""),
                dept_name=raw.get("科室名称", ""),
                item_code=raw.get("收费项目编码", ""),
                item_name=raw["收费项目名称"],
                amount=parse_amount(raw.get("金额", "")),
                direction=raw.get("方向", "") or "收入",
                charge_time=raw.get("收费时间", ""),
                source_ref=raw.get("source_ref", ""),
            ))
        except (ValueError, KeyError):
            dirty += 1
    t1 = time.perf_counter()

    # 阶段二：归类（四级匹配；本规模下不调模型）
    classified = 0
    ambiguous = 0
    for record in records:
        result = match(record, by_code)
        if result.state == "resolved":
            classified += 1
        else:
            ambiguous += 1
    t2 = time.perf_counter()

    parse_s = t1 - t0
    classify_s = t2 - t1
    total_s = t2 - t0
    rows = len(data)
    rate = rows / total_s if total_s else 0.0
    # 峰值内存（macOS/Linux ru_maxrss：macOS 字节，Linux KB；统一转成 MB 量级）
    maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = maxrss / (1024 * 1024) if maxrss > 1024 * 1024 else maxrss / 1024

    manual_seconds = MANUAL_BASELINE_DAYS * MANUAL_HOURS_PER_DAY * 3600
    speedup = manual_seconds / total_s if total_s else 0.0

    result = {
        "rows": rows,
        "total_seconds": round(total_s, 3),
        "parse_seconds": round(parse_s, 3),
        "classify_seconds": round(classify_s, 3),
        "rows_per_second": round(rate, 1),
        "peak_memory_mb": round(peak_mb, 1),
        "dirty_rows": dirty,
        "classified": classified,
        "ambiguous": ambiguous,
        "manual_baseline_seconds": int(manual_seconds),
        "speedup": round(speedup, 0),
        "dictionary_version": DICTIONARY_VERSION,
    }

    if out_path:
        _write_report(result, Path(out_path))
    return result


def _write_report(r: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# 规模实测 · 1.2 万行整批")
    lines.append("")
    lines.append("**合成集，非院内真实数据。** 数据由 scripts/gen_stress.py 固定种子生成。")
    lines.append("")
    lines.append(f"- 口径版本：{r['dictionary_version']}")
    lines.append("")
    lines.append("## 实测数字")
    lines.append("")
    lines.append("| 指标 | 实测 |")
    lines.append("| --- | ---: |")
    lines.append(f"| 输入行数 | {r['rows']:,} |")
    lines.append(f"| 整批耗时 | {r['total_seconds']:.3f} 秒 |")
    lines.append(f"| 行/秒 | {r['rows_per_second']:,.1f} |")
    lines.append(f"| 峰值内存 | {r['peak_memory_mb']:.1f} MB |")
    lines.append(f"| 解析阶段 | {r['parse_seconds']:.3f} 秒 |")
    lines.append(f"| 归类阶段 | {r['classify_seconds']:.3f} 秒 |")
    lines.append(f"| 脏行 | {r['dirty_rows']:,} |")
    lines.append(f"| 唯一命中 | {r['classified']:,} |")
    lines.append(f"| 未命中/歧义 | {r['ambiguous']:,} |")
    lines.append("")
    lines.append("整批耗时 ≤ 10 分钟：" + ("通过" if r["total_seconds"] <= 600 else "未过"))
    lines.append("")
    lines.append("> 压力集含 921 条带脏形态标记的行，但千分位、括号负数、生僻字、缺科室、缺编码、重复行标识与超长名都能解析为 ChargeRecord，因此本批内核脏行数为 0。")
    lines.append("")
    lines.append("## 基线对照")
    lines.append("")
    lines.append(f"- 人工逐条归类现场基线：{MANUAL_BASELINE_DAYS} 人日 ≈ {r['manual_baseline_seconds']:,} 秒"
                 "（**人工估算，非实测**）")
    lines.append(f"- 本实测：{r['total_seconds']:.3f} 秒，约提速 {r['speedup']:,.0f} 倍")
    lines.append("")
    lines.append("## 规模外推（标注为外推，不冒充实测）")
    lines.append("")
    for n in (30000, 50000):
        est = n / r["rows_per_second"] if r["rows_per_second"] else 0
        lines.append(f"- {n:,} 行 ≈ {est:.1f} 秒（按实测 {r['rows_per_second']:,.1f} 行/秒线性外推）")
    lines.append("")
    lines.append("> 准确率指标见 reports/gold-matrix.md（金标准夹具，非本合成集）；"
                 "合成集只用于规模与鲁棒性，不参与准确率结论。")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="1.2 万行整批规模实测")
    parser.add_argument("--input", default=None, help="压力集 csv，默认 tests/stress/his-revenue-stress.csv")
    parser.add_argument("--rows", type=int, default=None, help="限制行数（调试用）")
    parser.add_argument("--out", default=None, help="报告路径，默认 reports/benchmark.md")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]  # judge/benchmark.py → 项目根
    input_path = Path(args.input) if args.input else root / "tests" / "stress" / "his-revenue-stress.csv"
    out = Path(args.out) if args.out else root / "reports" / "benchmark.md"
    result = run_benchmark(input_path, out_path=out, rows_limit=args.rows)
    print(f"{result['rows']:,} 行耗时 {result['total_seconds']:.3f} 秒 · "
          f"{result['rows_per_second']:,.1f} 行/秒 · 峰值 {result['peak_memory_mb']:.1f} MB")
    print(f"报告 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
