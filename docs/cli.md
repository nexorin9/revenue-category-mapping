# CLI 全命令与参数

交付形态：`python -m revenue_category <子命令>`（批处理作业，内网机器 + 计划任务）。
所有凭据来自环境变量（见 `.env.example`），业务层不直连厂商 SDK。

---

## run — 跑一个账期批次

```bash
python -m revenue_category run --period 2026-10 --input ./exports/his-2026-10.xlsx
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--period` | 是 | 账期 `YYYY-MM`（非自然月，以院内财务账期为准） |
| `--input` | 三选一 | 院内收入流水导出文件（xlsx / csv；GB18030 自动兜底） |
| `--db-view` | 三选一 | 从 HIS 只读视图取数（凭据走 `HIS_DB_*`） |
| `--api` | 三选一 | 从正式接口取数（凭据走 `HIS_INTEGRATION_BASE_URL` / `HIS_API_TOKEN`） |
| `--view` | 否 | 只读视图名，缺省用 `HIS_DB_VIEW`；仅 `--db-view` 时有效 |
| `--api-page-mode` | 否 | 接口分页模式 `page`（默认）/ `cursor`；仅 `--api` 时有效 |
| `--resume-state` | 否 | 接口断点续跑状态文件；中断后重跑不重复取已取页 |
| `--out-dir` | 否 | 导出包根目录，默认 `out` |
| `--hospital-map` | 否 | 院内对照表路径，默认随包 `dictionary/hospital_map.csv` |
| `--dictionary-version` | 否 | 声明口径版本；与实际不一致则**拒绝该批次**，不自动换版本 |

`--input` / `--db-view` / `--api` 三者互斥且必选其一。三形态先完整取数成功，再落任何产物；
视图缺列点名列名与视图名，接口 401/403 直接返回码 2 且不写半成品。产出 `out/<period>/`：
`收入费用还原表.xlsx`（4 sheet）/ `归属明细.csv` / `待确认清单.csv` / `勾稽报告.md` /
`manifest.json` / `脏行清单.csv`。

示例：

```bash
# 只读视图
python -m revenue_category run --period 2026-10 --db-view --view v_his_revenue_detail

# 正式接口，页码分页 + 断点续跑
python -m revenue_category run --period 2026-10 --api \
  --api-page-mode page --resume-state out/api-state/2026-10.json
```

## confirm — 裁定回填并重生成

```bash
python -m revenue_category confirm --period 2026-10 --confirm-file out/2026-10/待确认清单.csv
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--period` | 是 | 账期 |
| `--confirm-file` | 是 | 填好裁定的 `待确认清单.csv` |
| `--out-dir` | 否 | 导出包根目录 |

裁定列：`case_id` / `action`（confirm\|reject）/ `category_code` / `reviewer` / `reviewed_at`。
坏行显式报错并列出行号，末尾汇总「已采纳 N 条 / 拒收 M 条」。

## submit — 写回 confirmed 条目

```bash
python -m revenue_category submit --period 2026-10
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--period` | 是 | 账期 |
| `--out-dir` | 否 | 导出包根目录 |

只提交 `confirmed` 条目；未确认条目写回计数为 0。请求头带 Bearer + Idempotency-Key；
凭据不齐 / 无已确认条目时不会发起外发调用。字段规范见
`docs/contracts/finance-mappings-v1.md`。

## report — 14 类汇总与环比

```bash
python -m revenue_category report --period 2026-10 --previous 2026-09
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--period` | 是 | 本期账期 |
| `--previous` | 否 | 上期账期；缺省只出本期汇总 |
| `--drift-threshold` | 否 | 占比漂移阈值（百分点），默认 1.0 |
| `--out-dir` | 否 | 导出包根目录 |

上期批次不存在时报错点名可用批次，不按零计算。

## replay — 按字典版本复算

```bash
python -m revenue_category replay --period 2026-10 --stage locate
```

| 参数 | 必填 | 说明 |
|---|---|---|
| `--period` | 是 | 账期 |
| `--version` | 否 | 口径版本号，缺省用当前版本 |
| `--stage` | 否 | 只重跑指定段：`analyse` / `locate` / `verify` / `assign` |
| `--out-dir` | 否 | 导出包根目录 |

## doctor — 自检

```bash
python -m revenue_category doctor
```

逐项检查：凭据位（点名缺哪个）、字典闭集与版本、模型端点（未配置时提示降级而非失败）。
无参数。

---

## 退出码与错误码

子命令成功返回 0；参数错误（argparse）返回 2。业务失败通过错误码落到终端文案与
`manifest.json`，见 README「错误与降级」表与 `revenue_category.observability.errors`。
