"""任务 25/26/27 回归：混淆矩阵阈值、勾稽复算、基线对拍。"""

from decimal import Decimal

from revenue_category.judge import metrics
from revenue_category.judge.baseline import baseline_classify
from revenue_category.judge.metrics import evaluate_gold
from revenue_category.judge.reconciliation import reconcile


# ---- 指标与混淆矩阵（25）----
def test_金标准达标():
    m = evaluate_gold('tests/gold/gold_cases.jsonl')
    assert m.precision >= metrics.PRECISION_THRESHOLD, m.precision
    assert m.recall >= metrics.RECALL_THRESHOLD, m.recall
    assert m.reject_rate <= metrics.REJECT_RATE_THRESHOLD, m.reject_rate
    assert m.passed


def test_阈值不达标时判失败():
    m = metrics.Matrix(precision=0.8, recall=0.9, reject_rate=0.0)
    assert not m.passed


def test_报告落盘(tmp_path):
    m = evaluate_gold('tests/gold/gold_cases.jsonl')
    md = tmp_path / 'gold-matrix.md'
    js = tmp_path / 'gold-matrix.json'
    metrics.write_matrix_report(m, md, js)
    text = md.read_text(encoding='utf-8')
    assert 'precision' in text and 'recall' in text and '拒判率' in text
    assert '按规则归因' in text
    assert js.exists()


# ---- 勾稽复算（26）----
def test_平账():
    r = reconcile(Decimal('100.00'), {'BED': Decimal('60.00'), 'DIAG': Decimal('40.00')})
    assert r.balanced and r.difference == Decimal('0.00')


def test_容差内():
    r = reconcile(Decimal('100.00'), {'BED': Decimal('99.995')})
    assert r.balanced


def test_超容差不平():
    r = reconcile(Decimal('100.00'), {'BED': Decimal('90.00')})
    assert not r.balanced
    assert r.difference == Decimal('10.00')
    assert r.unbalanced_items  # 不平条目报出，不抹平


def test_一归多标记():
    r = reconcile(Decimal('100.00'), {'BED': Decimal('100.00')},
                  multi_map={'row:1': ['BED', 'DIAG']})
    assert r.multi_map_items


# ---- 基线对拍（27）----
def test_基线编码命中():
    by = {'BED001': [{'category_code': 'BED', 'dept_code': '0101'}]}
    r = baseline_classify({'item_code': 'BED001', 'item_name': '床位费'}, by)
    assert r['state'] == 'confirmed' and r['category_code'] == 'BED'


def test_基线语义样例unresolved():
    r = baseline_classify({'item_code': '', 'item_name': '动态心电监测（Holter）'}, {})
    assert r['state'] == 'unresolved'


def test_对比脚本两次一致(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    import compare_baseline
    gold = Path(__file__).resolve().parent / 'gold' / 'gold_cases.jsonl'
    a = compare_baseline.compare(gold, tmp_path / 'a.md')
    b = compare_baseline.compare(gold, tmp_path / 'b.md')
    assert a['base'] == b['base'] and a['prod'] == b['prod']
    assert (tmp_path / 'a.md').read_text(encoding='utf-8') == (tmp_path / 'b.md').read_text(encoding='utf-8')
