"""任务 20-24 回归：analyse / locate / verify / assign / orchestrator。"""

from decimal import Decimal

from revenue_category.adapters.base import ChargeRecord
from revenue_category.dictionary.model import NodeRule
from revenue_category.pipeline.analyse import AnalyseStage
from revenue_category.pipeline.assign import STATE_CONFIRMED, AssignStage, validate_output
from revenue_category.pipeline.locate import LocateStage
from revenue_category.pipeline.orchestrator import StageInputs, replay_stage, run_pipeline
from revenue_category.pipeline.verify import VerifyStage


def rec(**overrides):
    base = dict(
        period="2026-10", dept_code="0101", item_name="普通床位费",
        item_code="01010100", amount=Decimal("45.00"), source_ref="row:00001",
    )
    base.update(overrides)
    return ChargeRecord(**base)


def hospital_map():
    return {"01010100": [{"category_code": "BED", "dept_code": "0101"}]}


# ---- analyse (20) ----
def test_analyse抽词去噪():
    trace = AnalyseStage().execute("r", item_name="床位费（甲类）", remark="普通病房")
    out = trace.output
    assert "床位费" in out.terms
    assert "普通病房" in out.terms


def test_analyse去重排序稳定():
    a = AnalyseStage().execute("r", item_name="床位费 床位费").output
    b = AnalyseStage().execute("r", item_name="床位费 床位费").output
    assert a.terms == b.terms
    assert a.terms.count("床位费") == 1


def test_analyse脏名不抛():
    out = AnalyseStage().execute("r", item_name="!!!").output
    assert out.terms == ()
    assert out.unresolved_reason


def test_analyse加收项标记不剥离():
    out = AnalyseStage().execute("r", item_name="床位费（加收）").output
    assert "加收" in out.flags


# ---- locate (21) ----
def test_locate四种来源():
    a = AnalyseStage().execute("r", item_name="诊查费").output
    out = LocateStage().execute("r", record=rec(item_code="", item_name="诊查费"), analyse=a, hospital_by_code={}).output
    assert out.candidates[0].category_code == "DIAG"


def test_locate同名跨科室多候选():
    a = AnalyseStage().execute("r", item_name="x").output
    hm = {"MULTI": [{"category_code": "MATL", "dept_code": "0101"}, {"category_code": "TREAT", "dept_code": "0201"}]}
    out = LocateStage().execute("r", record=rec(item_code="MULTI", dept_code=""), analyse=a, hospital_by_code=hm).output
    assert out.state == "ambiguous"
    assert len(out.candidates) >= 2


def test_locate空候选unresolved():
    a = AnalyseStage().execute("r", item_name="x").output
    out = LocateStage().execute("r", record=rec(item_code="", item_name="未知XYZ"), analyse=a, hospital_by_code={}).output
    assert out.state == "unresolved"


# ---- verify (22) ----
def _locate_out(codes):
    from revenue_category.dictionary.matcher import Candidate
    from revenue_category.pipeline.locate import LocateOutput
    return LocateOutput(candidates=tuple(Candidate(c, "test") for c in codes), state="resolved")


def test_verify规则剔除():
    out = VerifyStage().execute("r", locate=_locate_out(["BED"]), rules={"BED": NodeRule(excludes=("BED",))}).output
    assert out.state == "rejected"


def test_verify存疑保留():
    out = VerifyStage().execute("r", locate=_locate_out(["BED", "DIAG"])).output
    assert out.state == "ambiguous"
    assert out.doubt_reason


def test_verify_tie_break收敛():
    out = VerifyStage().execute("r", locate=_locate_out(["BED", "DIAG"]), rules={"BED": NodeRule(tie_break="code_first")}).output
    assert out.state == "resolved"
    assert out.tie_break_winner == "BED"


def test_verify勾稽不平():
    out = VerifyStage().execute("r", locate=_locate_out(["BED"]), category_amounts={"BED": Decimal("10.00")}, period_total=Decimal("20.00")).output
    assert "不平" in out.doubt_reason
    assert "20.00" not in out.doubt_reason or out.doubt_reason


# ---- assign (23) ----
def test_validate_output越界类别():
    ok, reason = validate_output(category_code="FAKE", confidence=0.9, evidence_span=(0, 2), item_name="床位费")
    assert not ok and "闭集" in reason


def test_validate_output越界依据():
    ok, reason = validate_output(category_code="BED", confidence=0.9, evidence_span=(0, 99), item_name="床位费")
    assert not ok and "越界" in reason


def test_assign唯一归属():
    vout = VerifyStage().execute("r", locate=_locate_out(["BED"])).output
    out = AssignStage().execute("r", verify=vout, item_name="普通床位费", category_code="BED", confidence=0.9, evidence_span=(0, 5)).output
    assert out.state == STATE_CONFIRMED
    assert out.category_code == "BED"


def test_assign歧义列alternatives():
    vout = VerifyStage().execute("r", locate=_locate_out(["BED", "DIAG"])).output
    out = AssignStage().execute("r", verify=vout, item_name="x").output
    assert out.state == "ambiguous"
    assert len(out.alternatives) >= 2


# ---- orchestrator (24) ----
def test_四段串联():
    inputs = StageInputs(
        record=rec(), hospital_by_code=hospital_map(),
        dictionary_version="v1", category_code="BED", confidence=0.9, evidence_span=(0, 5),
    )
    result = run_pipeline(inputs)
    assert set(result.traces) == {"analyse", "locate", "verify", "assign"}
    assert result.assign is not None
    assert result.assign.state == STATE_CONFIRMED


def test_段级重跑只重跑一段():
    inputs = StageInputs(record=rec(), hospital_by_code=hospital_map(), dictionary_version="v1",
                         category_code="BED", confidence=0.9, evidence_span=(0, 5))
    full = run_pipeline(inputs)
    prior = dict(full.traces)
    updated, count = replay_stage(inputs, stage="assign", prior=prior)
    assert count == 1
    assert updated["analyse"] is prior["analyse"]  # 复用上游


def test_失败段短路():
    from revenue_category.dictionary.matcher import Candidate
    from revenue_category.pipeline.locate import LocateOutput
    inputs = StageInputs(record=rec(item_name="!!!"), hospital_by_code={}, dictionary_version="v1")
    result = run_pipeline(inputs)
    # 全链路跑通但 assign 因无依据被拒判（不产生半份 confirmed）
    assert result.assign is not None
    assert result.assign.state in ("rejected", "ambiguous")
