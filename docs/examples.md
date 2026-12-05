# 真实运行示例

本文所有回显与片段都来自真实命令执行，采集方式见 `docs/screenshots/MANIFEST.md`。
批处理形态无 GUI，实测证据即真实终端回显与真实产物片段。

---

## 满数据跑批

命令：

```bash
python -m revenue_category run --period 2026-10 --input tests/samples/his-revenue-2026-10.xlsx
```

真实终端摘要（节选，完整版见 `docs/screenshots/cli-run-summary.txt`）：

```
收入费用归类 · 批次 2026-10（口径版本 b9a59bbe64a2334d）
  读入流水    36 行（脏行 4 行已登记，不静默丢弃）
  已归入14类  31 行 · 6992.50 元 · 覆盖 14 个类目
  待人工裁定  5 行 · 3705.00 元
  未归属差额  0.00 元（总额 − 已归入 − 待裁定）
首条归属 case_id 2026-10-00001 · 普通床位费 → 床位（BED）· 命中 item_code_exact
  原文依据「普通床位费」（项目名第 1-5 字）· 可回指 row:00001
```

## 加载态 / 空态 / 错态

- 加载态：`8,214/12,438 (66%)` 单行进度，不刷屏、不清屏（见 `cli-progress.txt`）。
- 空态：`[空态] 本期无流水` + 下一步动作（见 `cli-empty-and-error.txt`）。
- 错态：`[错误] E_FILE_COLUMNS` + 说明 + 影响范围 + 下一步（同上文件）。

## 自检

命令 `python -m revenue_category doctor` 的真实输出（见 `cli-doctor.txt`）：

```
凭据位：
  finance  缺失 FINANCE_BASE_URL, FINANCE_API_TOKEN
  ...
字典版本：b9a59bbe64a2334d（闭集 14 类，自校验通过）
模型端点：未配置（将降级到确定性路径，残差进待确认桶，不写回）
```

## 导出产物片段

### 收入费用还原表.xlsx（4 sheet）

真实结构见 `docs/screenshots/xlsx-restore-table.txt`，四个 sheet：
`14 类汇总` / `逐条明细` / `归属歧义` / `口径反查`。金额列启用 `#,##0.00;(#,##0.00)`
格式与右对齐，待确认行整行琥珀底色，勾稽不平行整行红底色（走 `tokens/xlsx_tokens.py`）。

### 待确认清单 + 勾稽报告

真实片段见 `docs/screenshots/ambiguity-and-reconciliation.txt`。逐类金额、占比与差额
如实报出，不平不做摊派抹平。

### manifest.json

```json
{
  "period": "2026-10",
  "batch_id": "6410cc38a07f",
  "dictionary_version": "b9a59bbe64a2334d",
  "model_degraded": false,
  "rows": { "total": 36, "confirmed": 31, "ambiguous": 5, "dirty": 4 }
}
```

---

## 可复现验收

```bash
python -m pytest tests/ -q          # 全量回归
python -m revenue_category run --period 2026-10 --input tests/samples/his-revenue-2026-10.xlsx
python scripts/evaluate_gold.py      # 金标准对拍 → reports/gold-matrix.md / .json
python scripts/compare_baseline.py   # 基线对拍 → reports/baseline-vs-product.md
python scripts/write_conformance_report.py  # 三形态一致 → reports/adapter-conformance.md
python scripts/harden_data_shapes.py # 脏形态与解析内存 → reports/data-shape-hardening.md
python -m revenue_category.judge.benchmark  # 1.2 万行规模实测 → reports/benchmark.md
```
