"""统一错误码表（task 32）：每类失败一个稳定错误码 + 中文用户提示 + 处置建议。

错误码必须落到财务人员看得懂的文案上，而不是把堆栈甩给财务会计。
本表是跨模块收口：取数（adapter）、字典（loader）、模型（gateway）、判定（judge）、
写回（outbound）五处失败都归到这张表。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorDef:
    """一个错误码的定义。"""

    code: str
    prompt: str  # 中文用户提示
    advice: str  # 处置建议


ERRORS: dict[str, ErrorDef] = {
    "E_DB_CONNECT": ErrorDef("E_DB_CONNECT", "连不上 HIS 只读视图", "检查 HIS_DB_HOST / 端口 / 网络，确认只读账号可用"),
    "E_DB_COLUMN_MISSING": ErrorDef("E_DB_COLUMN_MISSING", "视图字段改名或缺列", "按报错点名的列名更新字段映射表，不静默跳过"),
    "E_DB_PERMISSION": ErrorDef("E_DB_PERMISSION", "只读账号无权限", "联系 DBA 授予视图 SELECT 权限"),
    "E_FILE_COLUMNS": ErrorDef("E_FILE_COLUMNS", "投递文件缺列", "按报错点名的列名修正导出模板后重投"),
    "E_FILE_ENCODING": ErrorDef("E_FILE_ENCODING", "文件编码非 UTF-8，已按 GB18030 兜底", "生僻字已保留；如仍乱码请导出为 xlsx 重投"),
    "E_API_TIMEOUT": ErrorDef("E_API_TIMEOUT", "接口或模型调用超时", "检查服务是否可达；已按退避重试，超限后本行进待确认桶"),
    "E_API_AUTH": ErrorDef("E_API_AUTH", "凭据无效（401/403）", "检查 API Token；凭据问题不重试，请财务主管确认后重跑"),
    "E_DICT_VERSION": ErrorDef("E_DICT_VERSION", "字典版本不匹配", "批次声明的口径版本与当前不一致；按提示的可用版本确认后重跑，不自动换版本"),
    "E_MODEL_UNREACHABLE": ErrorDef("E_MODEL_UNREACHABLE", "模型端点不可达", "已降级到确定性路径，残差全部进待确认桶，本次不写回"),
    "E_OUTPUT_INVALID": ErrorDef("E_OUTPUT_INVALID", "输出越界", "类别不在 14 类闭集或依据区间越界，已判无效并计入拒判率"),
    "E_RECON_UNBALANCED": ErrorDef("E_RECON_UNBALANCED", "勾稽不平", "Σ14 类与本期总额不符，差额已如实报出，不摊派抹平"),
    "E_STATE_ILLEGAL": ErrorDef("E_STATE_ILLEGAL", "非法状态迁移", "该归属状态不允许推进到目标状态，请按状态机顺序处理"),
}

# gateway 的错误码别名统一到本表
GATEWAY_ALIASES = {
    "E_MODEL_TIMEOUT": "E_API_TIMEOUT",
    "E_MODEL_CONNECT": "E_MODEL_UNREACHABLE",
    "E_MODEL_HTTP_4XX": "E_API_AUTH",
    "E_MODEL_HTTP_5XX": "E_API_TIMEOUT",
    "E_MODEL_REFUSAL": "E_OUTPUT_INVALID",
}


def normalize_code(code: str) -> str:
    """把子模块错误码归一到统一表。未知码原样返回。"""
    return GATEWAY_ALIASES.get(code, code)


def describe(code: str) -> tuple[str, str]:
    """返回 (中文提示, 处置建议)。未知码给通用提示。"""
    code = normalize_code(code)
    definition = ERRORS.get(code)
    if definition:
        return definition.prompt, definition.advice
    return f"发生错误（{code}）", "查看批次日志与 manifest.json，必要时联系信息科"


__all__ = ["ERRORS", "GATEWAY_ALIASES", "ErrorDef", "describe", "normalize_code"]
