"""确定性基线（task 27）：编码精确 + 别名 + 归一，未命中即 unresolved。

基线**不走模型、不做语义消歧、不查多义规则**，是本产品的对照下界。
同一批金标准分别跑基线与本产品，产出可复现的净增益 / 回归对比数字。
"""

from __future__ import annotations

from decimal import Decimal

from revenue_category.adapters.base import ChargeRecord
from revenue_category.dictionary.catalog import CATEGORY_BY_CODE, category_of_alias
from revenue_category.dictionary.matcher import MATCH_CODE, normalize


def baseline_classify(
    raw: dict,
    hospital_by_code: dict[str, list[dict[str, str]]],
) -> dict[str, object]:
    """对一条记录跑确定性基线。返回 {state, category_code, match_source}。"""
    item_code = str(raw.get("item_code", "")).strip()
    item_name = str(raw.get("item_name", "")).strip()
    dept_code = str(raw.get("dept_code", "")).strip()

    # 1. 编码精确（院内对照表；同名跨科室不消歧，直接取首个）
    if item_code:
        rows = hospital_by_code.get(item_code, [])
        if rows:
            code = rows[0].get("category_code", "")
            if code in CATEGORY_BY_CODE:
                return {"state": "confirmed", "category_code": code, "match_source": MATCH_CODE}

    # 2. 别名精确
    cat = category_of_alias(item_name)
    if cat is not None:
        return {"state": "confirmed", "category_code": cat.code, "match_source": "alias_exact"}

    # 3. 字符归一后精确 / 前缀
    normalized = normalize(item_name)
    from revenue_category.dictionary.catalog import ALIAS_TO_CATEGORY

    for alias, code in ALIAS_TO_CATEGORY.items():
        if normalized == normalize(alias):
            return {"state": "confirmed", "category_code": code, "match_source": "normalized"}
    for alias, code in ALIAS_TO_CATEGORY.items():
        if normalized.startswith(normalize(alias)) and normalize(alias):
            return {"state": "confirmed", "category_code": code, "match_source": "normalized_prefix"}

    # 未命中即 unresolved：基线不猜类别
    return {"state": "unresolved", "category_code": None, "match_source": "none"}


def _metrics(cases: list[dict], results: list[dict[str, object]]) -> dict[str, object]:
    """与金标准对拍：precision / recall / 覆盖条数。口径与 judge.metrics 一致。"""
    tp = fp = fn = 0
    covered = 0
    for case, res in zip(cases, results):
        expected_state = case["expected_state"]
        expected_cat = case.get("expected_category")
        negative = case.get("is_negative", False)
        state = res["state"]
        code = res["category_code"]
        if state == "confirmed":
            covered += 1
        if expected_state == "confirmed":
            if state == "confirmed" and code == expected_cat and not negative:
                tp += 1
            elif state == "confirmed" and code != expected_cat:
                fp += 1
            else:
                fn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "covered": covered,
        "total": len(cases),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


__all__ = ["baseline_classify"]
