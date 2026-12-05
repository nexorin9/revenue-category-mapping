# 实测截图清单（真实运行产物，非设计稿）

采集时间：2026-11-18T21:06:50+08:00

| 原始证据（TXT） | 图像证据（PNG） | 对应命令 / 来源 | 内容 |
| --- | --- | --- | --- |
| `cli-run-summary.txt` | `cli-run-summary.png` | `python -m revenue_category run --period 2026-10 --input tests/samples/his-revenue-2026-10.xlsx` | 满数据跑批终端摘要 |
| `cli-progress.txt` | `cli-progress.png` | `(render_progress 8214/12438)` | 加载态单行进度 |
| `cli-empty-and-error.txt` | `cli-empty-and-error.png` | `(render_empty + render_error)` | 空态与错态文案 |
| `cli-doctor.txt` | `cli-doctor.png` | `python -m revenue_category doctor` | 自检输出 |
| `ambiguity-and-reconciliation.txt` | `ambiguity-and-reconciliation.png` | `cat out/2026-10/勾稽报告.md + 待确认清单.csv` | 导出产物片段 |
| `xlsx-restore-table.txt` | `xlsx-restore-table.png` | `openpyxl 读 out/2026-10/收入费用还原表.xlsx` | 四 sheet 真实结构 |

> 批处理形态无 GUI，无法截操作系统窗口。TXT 是真实命令回显与真实产物片段的原始证据；
> PNG 由 `scripts/render_screenshots.py` 把这些 TXT **逐字渲染**，是真实回显的转录图，
> 不是设计稿、不是示意图、不是事后补画的效果图。二者一一对应，原始 TXT 优先。
