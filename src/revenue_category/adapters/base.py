"""入站统一内部结构：ChargeRecord。

这是三种取数形态（数据库视图 / 只读 SQL、文件投递、正式接口）唯一的落地契约——
不管数据从哪条路进来，进入判定内核的必须是同一个结构，否则勾稽与写回无从谈起。

字段口径（spec.md §2）：

- ``period``      账期，``YYYY-MM``。**账期口径不等于自然月**，以院内财务账期为准。
- ``dept_code``   科室编码；``dept_name`` 科室名称。同名项目跨科室含义不同时用于消歧。
- ``item_code``   院内收费项目编码，**权威键**。
- ``item_name``   收费项目名称，非空。
- ``amount``      金额（元），两位小数，**允许负数**（冲红行）。
- ``direction``   冲红方向（收入 / 冲红）。
- ``charge_time`` 收费时间。
- ``source_ref``  原始行号 / 主键，供逐条点回原行。

**本结构不含任何患者标识字段**：姓名 / 住院号 / 证件号一律不得进入。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Mapping

from pydantic import BaseModel, ConfigDict, field_validator

PERIOD_PATTERN = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")

#: 冲红方向取值
DIRECTION_REVENUE = "收入"
DIRECTION_REVERSAL = "冲红"
DIRECTIONS = (DIRECTION_REVENUE, DIRECTION_REVERSAL)

#: 金额统一保留两位小数，舍入模式固定（spec.md §8 边界与校验）
MONEY_EXPONENT = Decimal("0.01")
MONEY_ROUNDING = ROUND_HALF_UP


class ChargeRecord(BaseModel):
    """一条收费流水的内部统一结构。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    period: str
    dept_code: str = ""
    dept_name: str = ""
    item_code: str = ""
    item_name: str
    amount: Decimal
    direction: str = DIRECTION_REVENUE
    charge_time: str = ""
    source_ref: str = ""

    @field_validator("period")
    @classmethod
    def _check_period(cls, value: str) -> str:
        value = value.strip()
        if not PERIOD_PATTERN.match(value):
            raise ValueError(f"账期格式非法：{value!r}（应为 YYYY-MM）")
        return value

    @field_validator("item_name")
    @classmethod
    def _check_item_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("收费项目名称不能为空")
        return value

    @field_validator("amount")
    @classmethod
    def _check_amount(cls, value: Decimal) -> Decimal:
        try:
            quantised = Decimal(value).quantize(MONEY_EXPONENT, rounding=MONEY_ROUNDING)
        except (InvalidOperation, ValueError) as exc:  # pragma: no cover - pydantic 已先做类型校验
            raise ValueError(f"金额非法：{value!r}") from exc
        if not quantised.is_finite():
            raise ValueError(f"金额非法：{value!r}")
        return quantised

    @field_validator("direction")
    @classmethod
    def _check_direction(cls, value: str) -> str:
        value = (value or "").strip() or DIRECTION_REVENUE
        if value not in DIRECTIONS:
            raise ValueError(f"冲红方向非法：{value!r}（取值 {DIRECTIONS}）")
        return value

    @property
    def weak_key(self) -> bool:
        """是否弱键条目。

        权威键是院内收费项目编码 ``item_code``；编码缺失时只能用「科室 + 项目名」
        弱键定位，结论必须显式标出弱键，不能冒充权威键结论。
        """
        return not self.item_code

    @property
    def key_basis(self) -> str:
        """本条记录的实体绑定依据说明。"""
        if self.item_code:
            return "item_code"
        if self.dept_code or self.dept_name:
            return "dept+item_name"
        return "item_name"

    @property
    def is_reversal(self) -> bool:
        """是否冲红（负数）行。"""
        return self.direction == DIRECTION_REVERSAL or self.amount < 0


def parse_amount(raw: object) -> Decimal:
    """把导出文件里的金额单元格解析成两位小数的 Decimal。

    院内导出常见三种写法，都要吃得下：

    - ``"1,234.56"`` 千分位字符串
    - ``"(45.00)"`` 会计括号负数
    - ``-45.0`` 普通数字

    解析不出来时抛 ``ValueError``，由调用方把该行登记进脏行清单（**不静默丢弃**）。
    """
    if raw is None:
        raise ValueError("金额为空")
    if isinstance(raw, Decimal):
        return raw.quantize(MONEY_EXPONENT, rounding=MONEY_ROUNDING)
    if isinstance(raw, (int, float)):
        return Decimal(str(raw)).quantize(MONEY_EXPONENT, rounding=MONEY_ROUNDING)

    text = str(raw).strip()
    if not text:
        raise ValueError("金额为空")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    text = text.replace(",", "").replace("，", "").replace("￥", "").replace("¥", "")
    if text.startswith("-"):
        negative = True
        text = text[1:].strip()
    if text.startswith("+"):
        text = text[1:].strip()
    if not text:
        raise ValueError(f"金额无法解析：{raw!r}")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"金额无法解析：{raw!r}") from exc
    if negative:
        value = -value
    return value.quantize(MONEY_EXPONENT, rounding=MONEY_ROUNDING)


class AdapterError(ValueError):
    """取数适配层的统一异常基类。

    ``code`` 对齐 observability/errors.py 的稳定错误码；``affected`` 点名
    视图 / 文件 / 接口中的具体位置，避免只给一句「取数失败」。
    """

    def __init__(self, message: str, *, code: str = "E_ADAPTER", affected: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.affected = affected

    def __str__(self) -> str:
        if self.affected:
            return f"[{self.code}] {self.affected}：{super().__str__()}"
        return f"[{self.code}] {super().__str__()}"


class AdapterSchemaError(AdapterError):
    """字段改名 / 缺列 / 接口 key 变更：结构性错误，不静默跳过。"""

    def __init__(self, message: str, *, affected: str = "") -> None:
        super().__init__(message, code="E_COLUMN_MISSING", affected=affected)


class AdapterRowError(AdapterError):
    """单行读不懂：进脏行清单，保留原值，不影响整批。"""

    def __init__(self, message: str, *, affected: str = "") -> None:
        super().__init__(message, code="E_ROW_INVALID", affected=affected)


@dataclass(frozen=True)
class RowIssue:
    """一条未能进入统一结构的原始行。三形态共用，便于导出同一份脏行清单。"""

    source_ref: str
    reason: str
    raw: dict[str, str]
    code: str = "E_ROW_INVALID"

    def as_dict(self) -> dict[str, str]:
        return {
            "source_ref": self.source_ref,
            "code": self.code,
            "reason": self.reason,
            **{k: v for k, v in self.raw.items() if v},
        }
