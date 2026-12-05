"""视觉骨架：把「界面长什么样」先定下来，再往里填业务。

批处理形态没有浏览器窗口，交付面只有两处：**终端运行摘要**与**导出还原表**。
这两处的版式、层级、留白与状态底色都是核查型产品的一部分（财务主管要凭它们
逐条复核），所以先落骨架：

- :mod:`revenue_category.design.terminal_skeleton` —— 终端七态骨架
- :mod:`revenue_category.design.xlsx_skeleton` —— 还原表四 sheet 骨架

骨架里的样例数据是**写死的静态样例**，不接业务逻辑；后续功能任务
（``cli/render.py``、``export/xlsx.py``）把真实批次数据接到同一套版式上。
配色与尺寸的真源始终在 :mod:`revenue_category.tokens`。
"""

from __future__ import annotations

from . import terminal_skeleton, xlsx_skeleton

__all__ = ["terminal_skeleton", "xlsx_skeleton"]
