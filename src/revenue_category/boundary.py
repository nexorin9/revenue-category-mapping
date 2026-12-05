"""边界与校验（task 35）：非法迁移 / 越权写回 / 金额精度 / 跨期拒写。

确保「失败不静默改数据」：
- 写回准入：只写 confirmed、只写本 period、只写本批 case_id；
- 金额一律 Decimal 两位小数，ROUND_HALF_UP，禁止 float 中转；
- period 必须 YYYY-MM，账期口径非自然月。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from revenue_category.adapters.base import MONEY_EXPONENT, PERIOD_PATTERN
from revenue_category.state.machine import STATE_CONFIRMED, StateSnapshot, can_transition


class BoundaryViolation(ValueError):
    """边界校验失败。"""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        super().__init__(f"{code}：{detail}")


def quantize_money(value: Decimal | int | str) -> Decimal:
    """金额精度：显式 ROUND_HALF_UP，禁止 float 中转。"""
    if isinstance(value, float):
        raise BoundaryViolation("E_MONEY_FLOAT", "禁止 float 进入财务口径，请传 Decimal 或字符串")
    return Decimal(str(value)).quantize(MONEY_EXPONENT, rounding=ROUND_HALF_UP)


def validate_period(period: str) -> str:
    """账期口径校验：必须 YYYY-MM。"""
    if not PERIOD_PATTERN.match(str(period).strip()):
        raise BoundaryViolation("E_PERIOD", f"账期 {period!r} 非法，须为 YYYY-MM")
    return str(period).strip()


@dataclass(frozen=True)
class WritebackCandidate:
    """一个待写回条目。"""

    case_id: str
    period: str
    state: str
    amount: Decimal | str | int
    dictionary_version: str = ""


def check_writeback_admission(
    candidates: list[WritebackCandidate],
    *,
    period: str,
    batch_case_ids: set[str],
    states: dict[str, StateSnapshot] | None = None,
) -> tuple[list[WritebackCandidate], list[str]]:
    """写回准入：只写 confirmed / 本 period / 本批 case_id；违规整批拒绝并列出条目。

    返回 (准入通过的条目, 违规说明列表)。违规列表非空时调用方应整批拒绝。
    """
    violations: list[str] = []
    admitted: list[WritebackCandidate] = []
    for c in candidates:
        reasons: list[str] = []
        if c.state != STATE_CONFIRMED:
            reasons.append(f"状态 {c.state} 非 confirmed")
        if c.period != period:
            reasons.append(f"账期 {c.period} 非本批 {period}")
        if c.case_id not in batch_case_ids:
            reasons.append(f"case_id {c.case_id} 非本批")
        if states and c.case_id in states:
            snap = states[c.case_id]
            if not can_transition(snap.current, "written_back"):
                reasons.append(f"状态机不允许 {snap.current} → written_back")
        if reasons:
            violations.append(f"{c.case_id}：{'；'.join(reasons)}")
        else:
            admitted.append(c)
    return admitted, violations


def check_no_cross_period(records: list[dict[str, object]], period: str) -> list[str]:
    """跨期拒写：charge_time 月份 != period 的行点名。"""
    violations: list[str] = []
    for raw in records:
        ref = raw.get("source_ref", "?")
        charge_time = str(raw.get("charge_time", ""))
        if charge_time[:7] and charge_time[:7] != period:
            violations.append(f"{ref}：收费时间 {charge_time[:7]} 跨期，账期为 {period}")
    return violations


__all__ = [
    "BoundaryViolation",
    "WritebackCandidate",
    "check_no_cross_period",
    "check_writeback_admission",
    "quantize_money",
    "validate_period",
]
