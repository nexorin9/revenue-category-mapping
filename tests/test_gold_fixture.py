"""金标准夹具的完整性回归。

这份测试只回答一个问题：**夹具本身合不合格**（规模、构成、字段、唯一性、覆盖度、来源）。
准确率门槛（precision / recall / 拒判率）由 id 25 的指标任务在本夹具上对拍后单独断言，
这里不重复、也不提前替它下结论。

三条纪律在这里被机器守住：

1. 夹具规模够大（≥50 例）且负样本过半（≥50%）——只喂正例等于自己给自己判卷。
2. 夹具**不得**来自规则生成器——生成器造的样例只能进 ``tests/stress/``。
3. 夹具里**不得**出现患者标识——本产品的导出包与依据片段都要能直接给人看。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from revenue_category.adapters.base import ChargeRecord
from revenue_category.dictionary.catalog import CATEGORY_CODES, DICTIONARY_VERSION

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GOLD_DIR = PROJECT_ROOT / "tests" / "gold"
GOLD_FILE = GOLD_DIR / "gold_cases.jsonl"
GOLD_README = GOLD_DIR / "README.md"

#: 任务与 spec.md §6 点名的六类负样本覆盖形态
REQUIRED_NEGATIVE_COVERAGE = (
    "同名跨科室异义",
    "无编码名称含糊",
    "加收项与扩展项",
    "冲红负数行",
    "金额为零",
    "字典版本不匹配",
)

#: 三类负样本：应判不出 / 应拒绝 / 应判错
NEGATIVE_KINDS = ("undecidable", "reject", "wrong_target")

#: 合法状态机取值
VALID_STATES = ("confirmed", "ambiguous", "rejected")

#: 必填字段
REQUIRED_FIELDS = (
    "case_id",
    "input",
    "expected_category",
    "expected_basis",
    "expected_state",
    "is_negative",
    "source",
)

#: 输入结构必填字段（与 ChargeRecord 对齐）
REQUIRED_INPUT_FIELDS = (
    "period",
    "dept_code",
    "dept_name",
    "item_code",
    "item_name",
    "amount",
    "direction",
    "charge_time",
    "source_ref",
)

#: 不得出现在夹具里的患者标识字样
PATIENT_IDENTIFIER_MARKERS = ("姓名", "住院号", "证件号", "身份证", "患者名", "门诊号")


@pytest.fixture(scope="module")
def cases() -> list[dict]:
    """逐行读取夹具。"""
    if not GOLD_FILE.exists():
        pytest.fail(f"金标准夹具缺失：{GOLD_FILE}")
    rows: list[dict] = []
    with GOLD_FILE.open("r", encoding="utf-8") as handle:
        for lineno, raw in enumerate(handle, start=1):
            text = raw.strip()
            if not text:
                continue
            try:
                rows.append(json.loads(text))
            except json.JSONDecodeError as exc:  # pragma: no cover - 夹具坏了要立刻报行号
                pytest.fail(f"夹具第 {lineno} 行不是合法 JSON：{exc}")
    return rows


def test_夹具文件与说明都在():
    assert GOLD_FILE.exists(), f"金标准夹具缺失：{GOLD_FILE}"
    assert GOLD_README.exists(), f"金标准标注规范缺失：{GOLD_README}"
    assert GOLD_README.read_text(encoding="utf-8").strip(), "标注规范不得是空壳"


def test_条数不少于50(cases):
    assert len(cases) >= 50, f"金标准只有 {len(cases)} 例，要求 ≥50 例"


def test_负样本占比过半(cases):
    negatives = [c for c in cases if c["is_negative"]]
    ratio = len(negatives) / len(cases)
    assert ratio >= 0.50, f"负样本占比 {ratio:.1%}，要求 ≥50%（只喂正例等于自己给自己判卷）"
    assert len(negatives) >= 25, f"负样本只有 {len(negatives)} 例，要求 ≥25 例"


def test_三类负样本各若干(cases):
    counts = {kind: 0 for kind in NEGATIVE_KINDS}
    for case in cases:
        kind = case.get("negative_kind")
        if kind in counts:
            counts[kind] += 1
    for kind, count in counts.items():
        assert count >= 3, f"负样本「{kind}」只有 {count} 例，应判不出 / 应拒绝 / 应判错各需若干例"


def test_字段齐全且依据非空(cases):
    for case in cases:
        for field in REQUIRED_FIELDS:
            assert field in case, f"{case.get('case_id')} 缺字段 {field}"
        basis = (case.get("expected_basis") or "").strip()
        assert basis, f"{case['case_id']} 的 expected_basis 为空——每条结论都要有依据"
        assert case["expected_state"] in VALID_STATES, (
            f"{case['case_id']} 的 expected_state 非法：{case['expected_state']}"
        )
        assert isinstance(case["is_negative"], bool), f"{case['case_id']} 的 is_negative 必须是布尔"
        assert (case.get("source") or "").strip(), f"{case['case_id']} 缺标注来源"


def test_case_id与source_ref唯一(cases):
    case_ids = [c["case_id"] for c in cases]
    assert len(case_ids) == len(set(case_ids)), "case_id 必须唯一"
    source_refs = [c["input"]["source_ref"] for c in cases]
    assert len(source_refs) == len(set(source_refs)), "source_ref 必须唯一，否则无法逐条点回原行"


def test_输入字段齐全(cases):
    for case in cases:
        payload = case["input"]
        for field in REQUIRED_INPUT_FIELDS:
            assert field in payload, f"{case['case_id']} 的 input 缺字段 {field}"


def test_类别取值落在14类闭集内(cases):
    for case in cases:
        category = case["expected_category"]
        if category is None:
            continue
        assert category in CATEGORY_CODES, (
            f"{case['case_id']} 的 expected_category={category!r} 不在 14 类闭集内"
        )


def test_正例必有类别且已确认(cases):
    for case in cases:
        if case["is_negative"]:
            continue
        assert case["expected_category"] is not None, f"正例 {case['case_id']} 缺期望类别"
        assert case["expected_state"] == "confirmed", f"正例 {case['case_id']} 状态应为 confirmed"
        assert case.get("negative_kind") is None, f"正例 {case['case_id']} 不应带 negative_kind"


def test_负例必标kind且歧义例必须列候选(cases):
    for case in cases:
        if not case["is_negative"]:
            assert case.get("negative_kind") is None, f"{case['case_id']} 是正例却标了 negative_kind"
            continue
        assert case.get("negative_kind") in NEGATIVE_KINDS, (
            f"{case['case_id']} 的 negative_kind 非法：{case.get('negative_kind')!r}"
        )
        assert (case.get("note") or "").strip(), f"负例 {case['case_id']} 必须写标注理由"
        if case["expected_state"] == "ambiguous":
            candidates = case.get("expected_candidates") or []
            assert candidates, f"歧义样例 {case['case_id']} 必须列出候选类目"
            for code in candidates:
                assert code in CATEGORY_CODES, f"{case['case_id']} 的候选 {code!r} 不在闭集内"
            assert case["expected_category"] is None, f"歧义样例 {case['case_id']} 不应给唯一类别"


def test_应判错样例标出朴素实现的错类(cases):
    for case in cases:
        if case.get("negative_kind") != "wrong_target":
            continue
        wrong = case.get("wrong_target_category")
        assert wrong in CATEGORY_CODES, f"{case['case_id']} 的 wrong_target_category 非法：{wrong!r}"
        assert (case.get("note") or "").strip(), f"{case['case_id']} 必须写清错在哪"


def test_六类现场形态覆盖齐全(cases):
    seen = {tag for case in cases for tag in case.get("tags", [])}
    for tag in REQUIRED_NEGATIVE_COVERAGE:
        assert tag in seen, f"金标准缺少负样本覆盖：{tag}"


def test_14类正例覆盖齐全(cases):
    covered = {c["expected_category"] for c in cases if not c["is_negative"]}
    missing = set(CATEGORY_CODES) - covered
    assert not missing, f"以下 14 类没有正例样例：{sorted(missing)}"


def test_正例输入能被内部结构接受(cases):
    """正例的输入必须是产品真实输入形态：能直接构造成 ChargeRecord。"""
    for case in cases:
        if case["is_negative"]:
            continue
        record = ChargeRecord(**case["input"])
        assert record.period == case["input"]["period"]
        assert record.item_name.strip(), f"{case['case_id']} 的项目名不应为空"


def test_版本不匹配样例声明的版本与当前字典版本不同(cases):
    mismatched = [
        c for c in cases if "字典版本不匹配" in c.get("tags", [])
    ]
    assert mismatched, "金标准应保留字典版本不匹配的负样本"
    for case in mismatched:
        declared = case["input"].get("dictionary_version")
        assert declared, f"{case['case_id']} 须声明口径批次版本"
        assert declared != DICTIONARY_VERSION, (
            f"{case['case_id']} 声明的版本已等于当前字典版本，样例失去意义"
        )


def test_夹具不得来自规则生成器(cases):
    """生成器造的数据只能进 tests/stress/，不得充当 truth。"""
    raw = GOLD_FILE.read_text(encoding="utf-8")
    for marker in ("gen_stress", "生成器", "scripts/"):
        assert marker not in raw, f"金标准里出现 {marker!r}——夹具不得由生成器产出"
    for case in cases:
        assert "手写逐条标注" in case["source"], f"{case['case_id']} 的来源须标明逐条手写标注"


def test_标注来源含标注人与复核人角色(cases):
    for case in cases:
        source = case["source"]
        assert "标注" in source and "复核" in source, f"{case['case_id']} 的 source 须含标注与复核角色"


def test_夹具不含患者标识(cases):
    raw = GOLD_FILE.read_text(encoding="utf-8")
    for marker in PATIENT_IDENTIFIER_MARKERS:
        assert marker not in raw, f"金标准出现患者标识字样 {marker!r}"
    for case in cases:
        for key in case["input"]:
            assert key not in PATIENT_IDENTIFIER_MARKERS, f"{case['case_id']} 的 input 含患者标识字段 {key}"
