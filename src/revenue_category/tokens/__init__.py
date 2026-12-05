"""令牌层：颜色、字号、列宽、状态标签的唯一来源。

本产品的交付形态是**批处理作业**（终端 CLI + 导出包），没有浏览器界面，
也没有桌面窗口，所以令牌不落成 ``tokens.css`` / ``theme.qss``，
而是落在两个 Python 模块里：

- :mod:`revenue_category.tokens.ansi_tokens` —— 终端着色、状态标签、对齐与金额格式
- :mod:`revenue_category.tokens.xlsx_tokens` —— 导出表格的列宽、行高、数字格式与状态底色

纪律不变：**令牌先行**。业务代码里不出现裸色值、裸 ANSI 转义、裸数字格式，
也不出现 emoji 图标。
"""

from __future__ import annotations

from . import ansi_tokens, xlsx_tokens

__all__ = ["ansi_tokens", "xlsx_tokens"]
