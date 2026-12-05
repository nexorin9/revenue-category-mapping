#!/usr/bin/env python3
"""生成金标准对拍证据：reports/gold-matrix.md 与 .json。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from revenue_category.judge.metrics import evaluate_gold, write_matrix_report  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="金标准对拍 → reports/gold-matrix.*")
    parser.add_argument("--gold", default=str(ROOT / "tests" / "gold" / "gold_cases.jsonl"))
    parser.add_argument("--md", default=str(ROOT / "reports" / "gold-matrix.md"))
    parser.add_argument("--json", default=str(ROOT / "reports" / "gold-matrix.json"))
    args = parser.parse_args()

    matrix = evaluate_gold(Path(args.gold))
    write_matrix_report(matrix, Path(args.md), Path(args.json))
    print(
        f"金标准 {matrix.total} 例：precision={matrix.precision:.4f} "
        f"recall={matrix.recall:.4f} 拒判率={matrix.reject_rate:.4f} "
        f"结论={'通过' if matrix.passed else '未过'}"
    )
    print(f"报告 → {args.md} / {args.json}")
    return 0 if matrix.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
