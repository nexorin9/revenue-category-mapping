# 收入费用归类系统

> 财务处收入会计把某月 HIS 收入流水投进一条批处理命令，十分钟后拿到一张逐条归到
> 《医疗保障基金结算清单》14 类费用、每条都带判定依据与原文片段的收入费用还原表，
> 外加一份归属歧义清单——人工只裁定歧义，确认后一次写回院内财务系统，月报直接读这张表。

财务月报里那 14 类费用（床位 / 诊察 / 检查 / 化验 / 治疗 / 手术 / 护理 / 卫生材料 /
西药 / 中药饮片 / 中成药 / 一般诊疗 / 挂号 / 其他），过去靠一个人维护的那张 Excel 对照表。
表一改口径、一个人请假，归类结果就说不清是哪张表、哪个版本、哪一条依据说了算。

本系统把这件事变成一条可复现的批处理：**口径字典树带版本号 → 逐条流水归类并留下原文依据 →
歧义进清单等人裁定 → 确认后幂等写回院内财务系统**。每条结论都能回答两个问题：
「归到哪一类」和「凭什么归这一类」。

---

## 适用场景 / 目标岗位

| 岗位 | 什么时候用 | 得到什么 |
|------|------------|----------|
| 财务处收入会计（经办） | 月结后第 2 个工作日，把 HIS 收入流水导出文件投进批处理 | 一个账期目录：逐条归属明细、待确认清单、勾稽报告、批次凭据 |
| 财务主管（裁定） | 待确认清单出来当天，在清单上逐条裁定归哪一类或拒判 | 裁定后重生成的还原表，未裁定的条目一个也不会被写回 |
| 经营管理部经营分析岗（复核） | 拿到还原表当天，核对 14 类占比与环比是否漂移 | 逐类金额与占比，以及「哪些行还没归上、差多少钱」的说明 |
| 信息科（运维） | 换收费项目字典、口径换版、怀疑结果不可信时 | 带口径版本号的批次凭据，可按账期回查、可按原版本复算 |

---

## 能力要点

- **每条流水都带依据片段**：归到「床位」这一条，会同时给出「普通床位费」这几个字和它在原项目名
  里的位置——财务主管不必回查原始流水就知道系统凭什么这么判。
- **口径先框住候选，再谈归类**：类别只能在官方 14 类闭集里选，闭集外一律拒判；
  判不出来宁可进歧义清单等人工裁定，也不塞一个「其他」糊弄过去。
- **口径有版本号，结论跟着版本走**：每条结论都记着自己是在哪个口径版本下判的，
  口径换版后历史账期可以按旧版本复算，跨月对得上。
- **脏数据不吞行**：金额写成 `1,200.00`、写成 `(45.00)`、写成「待补」，项目名里有生僻字，
  科室列空着——能读的就读，读不动的单独立一份脏行清单，不静默丢。
- **歧义清单是可以直接裁定的表**：每行都有项目名、科室、金额和可点回的行号，
  裁定人不用回原始流水就能判断。
- **只有人工确认过的才写回**：未确认条目的写回条数恒为 0，重复提交靠幂等键去重，
  同一份账单不会被写两遍。

---

## 快速开始

### 依赖

- Python **3.11** 或更高
- 依赖包：`openpyxl`、`pydantic`、`pydantic-settings`、`httpx`、`rich`、`jsonschema`
  （测试另需 `pytest`）
- 全部为纯 Python 包，无需 GPU；模型端点（若启用残差语义消歧）可走院内 OpenAI 兼容服务

### 安装

```bash
cd revenue-category-mapping

# 方式一：虚拟环境 + pip
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .

# 方式二：uv（院内机器更常见）
uv venv && uv pip install -r requirements.txt && uv pip install -e .
```

### 配置

竖切阶段（`run`）**不需要任何凭据**：读本地导出文件、落本地导出包即可跑通。
接院内真实系统时，凭据一律从环境变量读，仓库内提供 `.env.example` 样例：

```bash
# 出站写回院内财务系统（确认后写回归属结论时用）
export FINANCE_BASE_URL="https://finance.intra.example"
export FINANCE_API_TOKEN="<由信息科发放>"

# 入站取数（三种形态各一组，凭据不落盘）
export HIS_DB_HOST="<只读视图所在主机>"
export HIS_DB_USER="<只读账号>"
export HIS_INTEGRATION_BASE_URL="https://his-gateway.intra.example"
export HIS_API_TOKEN="<接口令牌>"

# 残差语义消歧用的模型端点（OpenAI 兼容）
export MODEL_BASE_URL="http://vllm.intra.example/v1"
export MODEL_API_KEY="<端点令牌>"
export MODEL_NAME="<院内部署的模型名>"
```

### 构建与验证

```bash
# 跑一遍自带样例（真实形态导出文件：含生僻字、千分位金额、括号负数、空值脏行）
python -m revenue_category run --period 2026-10 --input tests/samples/his-revenue-2026-10.xlsx

# 跑测试
pytest tests/ -q
```

预期：终端打印「已归入14类 31 行 · 待人工裁定 5 行 · 未归属差额 0.00 元」，
`out/2026-10/` 下落下 5 个产物文件，`pytest` 全绿。

### 主命令速查

```bash
# 1. run：跑一个账期批次，产出可核对的导出包
python -m revenue_category run --period 2026-10 --input ./exports/his-2026-10.xlsx

# 2. confirm：财务主管在待确认清单上裁定后回填
python -m revenue_category confirm --period 2026-10 --confirm-file out/2026-10/待确认清单.csv

# 3. submit：把 confirmed 条目幂等写回院内财务系统
python -m revenue_category submit --period 2026-10

# 4. report：14 类汇总与环比（上期不存在时报错，不按零算）
python -m revenue_category report --period 2026-10 --previous 2026-09

# 5. replay：按字典版本复算 / 段级重跑
python -m revenue_category replay --period 2026-10 --stage locate

# 6. doctor：自检环境变量、数据源、字典版本、模型端点
python -m revenue_category doctor

# 完整参数表见 docs/cli.md；生成 / 重建样例：
python scripts/make_sample.py --out tests/samples/his-revenue-2026-10.xlsx
```

---

## 命令 / API / 配置说明

### 关键配置项

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `--period` | 必填 | 账期，格式 `YYYY-MM`。**账期口径不等于自然月**，以院内财务账期为准 |
| `--input` | 三选一 | 院内收入流水导出文件（xlsx / csv，csv 自动识别 UTF-8 与 GB18030） |
| `--db-view` | 三选一 | 从 HIS 只读视图取数，凭据走 `HIS_DB_*`，视图名走 `--view` |
| `--api` | 三选一 | 从院内正式接口取数，凭据走 `HIS_INTEGRATION_BASE_URL` / `HIS_API_TOKEN` |
| `--resume-state` | 空 | 接口断点续跑状态文件；中断后重跑从已取页码继续，不重复取数 |
| `--out-dir` | `out` | 导出包根目录，产物落在 `<out-dir>/<账期>/` |
| `--hospital-map` | 随包口径表 | 院内「收费项目 → 14 类」对照表路径；默认为包内 `dictionary/hospital_map.csv` |
| `FINANCE_BASE_URL` | 空 | 院内财务系统映射接口根地址 |
| `FINANCE_API_TOKEN` | 空 | 财务系统接口令牌，走 `Authorization: Bearer` |
| `HIS_DB_*` | 空 | 只读视图 / 只读 SQL 取数凭据 |
| `HIS_INTEGRATION_BASE_URL` / `HIS_API_TOKEN` | 空 | 院内接口引擎取数凭据 |
| `MODEL_BASE_URL` / `MODEL_API_KEY` / `MODEL_NAME` | 空 | OpenAI 兼容模型端点配置面 |

### CLI 子命令 / 接口端点

| 命令或路径 | 用途 | 关键参数 |
|------------|------|----------|
| `python -m revenue_category run` | 跑一个账期批次，读入流水 → 逐条归类 → 落导出包 | `--period`、三选一取数源、`--out-dir`、`--hospital-map` |
| `python -m revenue_category confirm` | 解析待确认清单的人工裁定，回填并重生成还原表 | `--period`、`--confirm-file` |
| `python -m revenue_category submit` | 把已确认归属幂等写回院内财务系统 | `--period` |
| `python -m revenue_category report` | 按账期出 14 类占比与环比报表 | `--period`、`--previous`、`--drift-threshold` |
| `python -m revenue_category replay` | 按口径版本复算历史批次，支持段级重跑 | `--period`、`--version`、`--stage` |
| `python -m revenue_category doctor` | 自检环境变量、数据源连通性与口径版本 | — |
| `POST {FINANCE_BASE_URL}/api/v1/revenue-structure/mappings` | 出站写回映射 | Bearer 头 + `Idempotency-Key` 头 |
| `GET {FINANCE_BASE_URL}/api/v1/revenue-structure/mappings?period=` | 拉历史映射做增量 | `period` |

### 错误与降级

| 场景 | 表现 | 处理方式 |
|------|------|----------|
| 输入文件不存在 | 报错点名文件路径 | 修正路径后重跑，不产出半份产物 |
| 导出文件 / 视图 / 接口缺必需字段 | 报错点名缺哪几列，并回显实际字段 | 换正确导出模板或更新字段映射表，**不静默跳列** |
| 视图连不上 / 只读账号无权限 | `E_DB_CONNECT` / `E_DB_PERMISSION`，错误含主机与视图名 | 检查网络，或请 DBA 授予该视图 SELECT 权限 |
| 接口超时 | `E_API_TIMEOUT`，最多退避重试 2 次；续跑状态保留已取页码 | 检查前置机；用 `--resume-state` 续跑，不重取 |
| 接口 401 / 403 | `E_API_AUTH`，命令返回码 2 | 检查令牌；不重试、不写任何半成品 |
| 金额写成 `1,200.00` / `(45.00)` | 正常解析为 `1200.00` / `-45.00` | 千分位与会计括号负数都被接受 |
| 金额为空或写成「待补」 | 该行进**脏行清单**，保留原值 | 其余行照常处理；脏行清单可回查导出文件 |
| 项目名为空 | 该行进脏行清单 | 同上，不静默丢弃 |
| 账期与批次不一致 | 该行进脏行清单并注明两个账期 | 提示确认取数区间 |
| 名称与编码均未命中 | 该行进**待确认清单**，不猜类别 | 等人工裁定；写回条数保持为 0 |
| 生僻字项目名 | 原样保留在明细与待确认清单里 | UTF-8 失败后按 GB18030 兜底并告警，不删不可映射字符 |
| 字典版本不匹配 | `E_DICT_VERSION`，拒绝该批次 | 按提示版本确认后重跑，**不自动换版本** |
| 勾稽不平 | `E_RECON_UNBALANCED`，差额如实报出 | 不摊派抹平，回查明细或脏行清单 |
| 模型端点不可达 | `manifest.model_degraded=true` | 只跑确定性路径，残差全部进待确认桶，**不写回**任何未确认归属 |

### 对接现有系统

- **入站（只读）**：三种形态都已落地并共用 `ChargeRecord`：
  - 文件投递：`run --input <xlsx|csv>`，支持 GB18030、千分位、括号负数、合并表头；
  - 只读视图：`run --db-view [--view 视图名]`，凭据走 `HIS_DB_*`；
  - 正式接口：`run --api [--api-page-mode page|cursor] [--resume-state 状态文件]`，凭据走 `HIS_*`。
  三形态逐字段相等的一致性证据见 `reports/adapter-conformance.md`。
- **出站（写回）**：`POST {FINANCE_BASE_URL}/api/v1/revenue-structure/mappings`，
  请求头带 `Authorization: Bearer $FINANCE_API_TOKEN` 与
  `Idempotency-Key: sha256(period|item_code|dept_code|dictionary_version)`，
  请求字段规范落 `docs/contracts/finance-mappings-v1.md`。
- **凭据**：一律来自环境变量，仓库内**不含任何真实凭据**，`.env` 已在 `.gitignore` 中排除。
- **脱敏替身的位置**：仓库里的样例文件位于 `tests/samples/`，**只作单测与演示的数据层**，
  不是最终对接方式；院内真实接入以 `docs/contracts/` 下的接口规范为准。

---

## 典型场景

### 场景 1：财务处收入会计月结后跑一个批次

1. 从 HIS 导出本月收入流水（xlsx），放到 `exports/` 目录。
2. 跑一条命令，`--period` 填本月账期。
3. 终端打印行数与金额口径，`out/<账期>/` 落下一个账期目录。

```bash
cd revenue-category-mapping
python -m revenue_category run --period 2026-10 --input ./exports/his-2026-10.xlsx
# 收入费用归类 · 批次 2026-10（口径版本 b9a59bbe64a2334d）
#   已归入14类  31 行 · 6992.50 元 · 覆盖 14 个类目
#   待人工裁定  5 行 · 3705.00 元
#   未归属差额  0.00 元（总额 − 已归入 − 待裁定）
```

### 场景 2：财务主管在待确认清单上裁定歧义

1. 打开 `out/2026-10/待确认清单.csv`，逐行填 `action`（`confirm` / `reject`）、
   `category_code`、`reviewer`、`reviewed_at`。
2. 跑 `confirm` 把裁定回填并重生成还原表。
3. 跑 `submit` 把已确认归属幂等写回院内财务系统；
   未确认条目的写回条数恒为 0。

```bash
# 裁定回填后重生成还原表
python -m revenue_category confirm --period 2026-10 \
  --confirm-file out/2026-10/待确认清单.csv
# 只把已确认条目写回，重投不产生第二条映射
python -m revenue_category submit --period 2026-10
```

### 场景 3：经营分析岗核对 14 类占比与环比

1. 打开 `out/2026-10/勾稽报告.md` 看逐类金额、占比与差额。
2. 跑 `report` 出本期与上期的占比对比与漂移标记。
3. 若某类占比异常，回查 `归属明细.csv` 的「命中方式」与「原文依据」两列，
   拿 `source_ref` 点回原始流水。

```bash
# 逐类金额与占比（勾稽报告已含）
cat out/2026-10/勾稽报告.md
# 按账期出占比与环比；上期缺失时报错，不按零计算
python -m revenue_category report --period 2026-10 --previous 2026-09
```

---

## 输出样例

产物落在 `out/<账期>/` 目录：4 sheet 还原表 xlsx + 归属明细 / 待确认清单 / 脏行清单三个 csv +
勾稽报告 md + manifest.json；有脏行时脏行清单必落。

### 终端运行摘要

```text
收入费用归类 · 批次 2026-10（口径版本 b9a59bbe64a2334d）
  输入文件    tests/samples/his-revenue-2026-10.xlsx
  读入流水    36 行（脏行 4 行已登记，不静默丢弃）
  已归入14类  31 行 · 6992.50 元 · 覆盖 14 个类目
  待人工裁定  5 行 · 3705.00 元
  未归属差额  0.00 元（总额 − 已归入 − 待裁定）
  模型降级    否（本次只走确定性路径，未调用模型）

首条归属
  case_id     2026-10-00001
  项目        普通床位费（心血管内科 / 01010100）
  归入        床位（BED）
  命中方式    item_code_exact
  原文依据    「普通床位费」（项目名第 1-5 字）
  口径依据    domain/dictionaries/医保结算清单字段规范.md §1 医疗收费信息（转引 医保办发〔2021〕34 号…）
  可回指      row:00001
```

### 归属明细（`out/2026-10/归属明细.csv`）

```csv
case_id,source_ref,账期,科室编码,科室名称,收费项目编码,收费项目名称,金额,冲红方向,归属状态,归属类目,类目编码,命中方式,原文依据,依据字符区间,口径依据,口径版本号,弱键,说明
2026-10-00001,row:00001,2026-10,0101,心血管内科,01010100,普通床位费,1200.00,收入,confirmed,床位,BED,item_code_exact,普通床位费,0-5,domain/dictionaries/…（医保办发〔2021〕34 号）,b9a59bbe64a2334d,否,编码 01010100 命中院内对照表
2026-10-00002,row:00002,2026-10,0102,呼吸内科,01020100,副主任医师查房费,45.00,收入,confirmed,诊察,DIAG,item_code_exact,查房费,5-8,domain/dictionaries/…（医保办发〔2021〕34 号）,b9a59bbe64a2334d,否,编码 01020100 命中院内对照表
```

### 待确认清单（`out/2026-10/待确认清单.csv`）

歧义条目逐行列出，留给财务主管裁定；`候选类别 / action / category_code / reviewer / reviewed_at`
五列由裁定人填写。

```csv
case_id,source_ref,收费项目名称,科室名称,金额,候选类别,action,category_code,reviewer,reviewed_at
2026-10-00028,row:00028,肺㿗瘵复查检查费,感染科,210.00,,,,,
2026-10-00030,row:00030,一次性材料（加收）,骨科,35.00,,,,,
2026-10-00031,row:00031,床位费（单间）,心血管内科,1500.00,,,,,
```

### 勾稽报告（`out/2026-10/勾稽报告.md`）

逐类金额、占比与差额；**不平如实报出，不做比例摊派抹平**。

```markdown
## 一、金额口径
| 本期收入总额 | 10697.50 | 全部读入流水金额合计 |
| 已归入 14 类 | 6992.50 | 确定性路径已给出归属的金额 |
| 待人工裁定 | 3705.00 | 歧义桶金额，裁定后进入 14 类 |
| 未归属差额 | 0.00 | 总额 − 已归入 − 待裁定，应为 0.00 |
```

### 批次凭据（`out/2026-10/manifest.json`）

批次号、口径版本号、行数、金额口径、模型降级标记，以及首条归属的完整依据链。

```json
{
  "period": "2026-10",
  "batch_id": "6410cc38a07f",
  "dictionary_version": "b9a59bbe64a2334d",
  "model_degraded": false,
  "rows": { "total": 36, "confirmed": 31, "ambiguous": 5, "dirty": 4 },
  "amounts": { "total": "10697.50", "confirmed": "6992.50", "ambiguous": "3705.00", "unaccounted": "0.00" }
}
```

---

## 概念 / 实测对照

### 视觉目标

`docs/concepts/visual-goal.md` 存放本轮的结构化视觉目标卡：三个状态（起始态 / 首个可用瞬间 /
成形态）、终端与导出文件的配色、字体与信息层级，以及「只用现有依赖真能做出来」的约束。

本轮运行环境不具备图像生成能力，因此**不伪造概念图**——该目录只放目标卡本身。

### 实测证据

真实运行证据已从**真实命令**采集到 `docs/screenshots/`，每张对应一条实际执行的命令
（清单见 `docs/screenshots/MANIFEST.md`）。批处理形态无 GUI，实测证据即真实终端回显与
真实产物片段（`.txt`），PNG 由这些 TXT 逐字渲染，是真实回显转录图，**无设计稿、无示意图**：

| 实测证据（TXT / PNG） | 对应命令 | 说明 |
|---|---|---|
| `cli-run-summary.txt` / `.png` | `run --period 2026-10 --input tests/samples/…xlsx` | 满数据跑批终端摘要 |
| `cli-progress.txt` / `.png` | `render_progress(8214,12438)` | 加载态单行进度 |
| `cli-empty-and-error.txt` / `.png` | `render_empty` + `render_error` | 空态与错态文案 |
| `cli-doctor.txt` / `.png` | `doctor` | 真实自检输出 |
| `ambiguity-and-reconciliation.txt` / `.png` | 真实 `勾稽报告.md` + `待确认清单.csv` 片段 | 导出产物 |
| `xlsx-restore-table.txt` / `.png` | openpyxl 读真实 `收入费用还原表.xlsx` | 四 sheet 真实结构 |

判定准确率实测见 `reports/gold-matrix.md`（precision 1.0000 / recall 0.8571 / 拒判率 0.0000），
基线净增益见 `reports/baseline-vs-product.md`，1.2 万行规模实测见 `reports/benchmark.md`，
三形态逐字段相等见 `reports/adapter-conformance.md`，五类脏形态与解析内存见
`reports/data-shape-hardening.md`。对应复现命令集中在 `docs/examples.md`。

> **诚实标注**：`docs/concepts/visual-goal.md` 是视觉目标（起始态 / 首个可用瞬间 / 成形态），
> 上表是同批命令的真实实测。差距在于目标卡里的进度点、状态底色与四 sheet 版式，
> 在实测中已落到终端令牌与 xlsx 令牌（`tokens/`），但批处理没有 GUI 动画与交互悬浮态——
> 这些态在终端以文本标签、在表格以整行底色表达，不是像素级一致。不用「事后效果图」抹平差距。

---

## 架构与数据流

```
  院内 HIS 收入流水
        │
        ├── 文件投递（xlsx / csv，GB18030 兜底）
        ├── 数据库视图 / 只读 SQL（只读账号）
        └── 院内接口引擎（page / cursor 分页 + 断点续跑）
        │
        ▼
  ┌──────────────────────────┐
  │ adapters/  取数适配层    │  三形态产出同一个 ChargeRecord
  │  base.py   统一契约      │  账期 / 科室 / 项目编码 / 项目名 / 金额 / 方向 / 行号
  │  fieldmap.py 字段映射    │  视图列名 / 文件表头 / 接口 JSON key
  │  file_drop.py 文件投递   │  千分位、括号负数、合并表头、空值脏行
  │  db_view.py  只读视图    │  缺列点名、权限/连接失败显式报错
  │  http_api.py 正式接口    │  超时有界重试、部分成功续跑、401 不落盘
  └────────────┬─────────────┘
               │
               ▼
  ┌──────────────────────────┐
  │ dictionary/  口径字典树   │  14 类官方名录 + 别名集 + 院内对照表
  │  catalog.py 官方 14 类    │  依据：医保办发〔2021〕34 号
  │  matcher.py 四级匹配      │  编码 → 别名 → 归一 → 模糊
  │  loader.py  版本自校验    │  版本不匹配拒绝，不自动换版本
  └────────────┬─────────────┘
               │  口径版本号 sha256(树内容 + 版本元数据)
               ▼
  ┌──────────────────────────┐
  │ pipeline/  四段链         │  analyse → locate → verify → assign
  │  orchestrator.py 编排     │  段级重跑 / 按版本复算
  │  vertical.py 竖切主路径   │  编码精确 / 名称精确两条确定性路径
  └────────────┬─────────────┘
               │  每段返回 {reasoning, output} 留痕
               ▼
  ┌──────────────────────────┐
  │ judge/  判定与勾稽        │  候选唯一 + 依据有效 + 规则通过 → confirmed
  │  engine.py 三态判定       │  歧义 / 拒判分列；Σ14 类 vs 本期总额
  │  metrics.py 金标准指标    │  precision / recall / 拒判率门槛
  └────────────┬─────────────┘
               │
               ▼
  ┌──────────────────────────┐
  │ export/  导出包           │  out/<账期>/
  │  收入费用还原表.xlsx       │  4 sheet：汇总 / 明细 / 歧义 / 口径反查
  │  归属明细.csv（逐条+依据）│  人工裁定发生在这个目录里
  │  待确认清单.csv（歧义）   │
  │  脏行清单.csv / 勾稽报告  │
  │  manifest.json（批次凭据）│
  └────────────┬─────────────┘
               │  人工裁定 → 状态机 → 只写 confirmed
               ▼
  ┌──────────────────────────┐
  │ outbound/  写回财务系统   │  POST /api/v1/revenue-structure/mappings
  │  retry.py  幂等键         │  Bearer + Idempotency-Key；未确认写回数 = 0
  └──────────────────────────┘
```

### 关键不变量

- **口径版本随结论走**：每条结论都带 `dictionary_version`，同内容同版本号，
  口径换版后历史账期可按旧版本复算对拍。
- **判不出来就不判**：编码与别名都不命中时进歧义桶，**不猜类别、不用「其他」兜底**；
  闭集外的类别一律拒判。
- **写回只认人工确认**：只有 `confirmed` 条目可写回，未确认条目写回计数恒为 0。
- **失败不静默改数据**：读不进来的行进脏行清单并保留原值；勾稽不平**如实报差额**，
  不做比例摊派抹平。
- **导出零患者标识**：导出包只含收费口径字段，不含姓名 / 住院号 / 证件号。
- **批次幂等**：批次号 = `sha256(账期 + 口径版本 + 输入文件指纹)`，同输入重跑不会产生第二份结论。

---

## 安全与合规边界

- 本系统只做**收入费用口径归类与写回**，**不出诊断、不出治疗建议、不涉及任何患者诊疗决策**。
- 人工确认是**硬闸门**：模型或规则给出的归属只是建议，只有财务主管在待确认清单上裁定后
  才允许写回院内财务系统。
- 留痕按《医疗保障基金使用监督管理条例》（国务院令第 735 号）第十六条要求组织：
  每条结论可回指输入原文片段，批次快照可按账期反查，导出包完整传送。
- 取数**只读**：本系统不写 HIS；出站写入仅限院内财务系统的映射接口一处。

---

## 验收与自检

| 验收项 | 命令 | 期望结果 |
|--------|------|----------|
| 竖切跑通 | `python -m revenue_category run --period 2026-10 --input tests/samples/his-revenue-2026-10.xlsx` | 终端打印归属行数 / 歧义行数 / 未归属差额 |
| 产物落盘 | `ls out/2026-10/` | 含 `收入费用还原表.xlsx`、`归属明细.csv`、`待确认清单.csv`、`勾稽报告.md`、`manifest.json`、`脏行清单.csv` |
| 批次凭据齐全 | `python -c "import json;m=json.load(open('out/2026-10/manifest.json'));print(m['period'],m['dictionary_version'],m['model_degraded'])"` | 输出 `2026-10 <版本号> False` |
| 首条带原文依据 | `grep -m1 原文依据 out/2026-10/归属明细.csv` | 该行含非空依据片段与字符区间 |
| 口径闭集正确 | `python -c "from revenue_category.dictionary.catalog import CATEGORY_CODES;print(len(CATEGORY_CODES))"` | 输出 `14` |
| 生僻字不丢 | `grep -c '㿗' out/2026-10/待确认清单.csv` | 输出 ≥ 1 |
| 金额解析正确 | `grep -c '\-300.00' out/2026-10/归属明细.csv` | 输出 ≥ 1（冲红行按负金额入账） |
| 金标准门槛 | `python scripts/evaluate_gold.py` | precision 1.0000 / recall 0.8571 / 拒判率 0.0000，三项通过 |
| 三形态一致 | `python scripts/write_conformance_report.py` | `reports/adapter-conformance.md` 结论为「全部相等」 |
| 规模实测 | `python -m revenue_category.judge.benchmark` | `reports/benchmark.md`，1.2 万行整批 ≤ 10 分钟 |
| 测试全绿 | `pytest tests/ -q` | 全部通过 |
| 无真实凭据 | `grep -rn "FINANCE_API_TOKEN=" --include="*.py" --include="*.env*" .` | 无命中（退出码 1）：仓库内只有环境变量名，没有硬编码密钥 |

---

## 项目结构

```
revenue-category-mapping/
├── README.md                     ← 本文件：产品说明（面向医院用户）
├── qrcode.jpg                    ← 公众号二维码（关注区块引用）
├── pyproject.toml                ← 打包与 pytest 配置（pythonpath = src）
├── requirements.txt              ← 依赖清单
├── .gitignore                    ← 排除 .env / 缓存 / 运行时产物
├── docs/
│   ├── cli.md                    ← 六子命令与全部参数全表
│   ├── examples.md               ← 真实终端回显与导出片段
│   ├── architecture.md           ← 状态机 / 审计链 / 段级留痕结构
│   ├── DESIGN.md                 ← 设计基线：色彩 / 字体 / 七态 / 令牌清单
│   ├── concepts/visual-goal.md   ← 结构化视觉目标卡（不伪造概念图）
│   ├── screenshots/              ← 真实运行证据（.txt + MANIFEST，非设计稿）
│   └── contracts/
│       └── finance-mappings-v1.md ← 出站写回接口字段规范
├── scripts/
│   ├── make_sample.py            ← 生成真实形态收入流水样例（可重跑）
│   ├── design_preview.py         ← 终端七态 + 还原表四 sheet 骨架预览
│   ├── gen_stress.py             ← 确定性合成 1.2 万行压力集（可重跑 / 断网降级）
│   ├── compare_baseline.py       ← 基线 vs 本产品对拍 → reports/
│   ├── evaluate_gold.py          ← 金标准对拍 → reports/gold-matrix.*
│   ├── write_conformance_report.py ← 三形态一致性 → reports/
│   ├── harden_data_shapes.py     ← 五类脏形态 + 解析内存实测 → reports/
│   ├── capture_screenshots.py    ← 采集真实运行证据 → docs/screenshots/
│   └── render_screenshots.py     ← 真实回显 TXT 逐字渲染为 PNG 证据图
├── src/revenue_category/
│   ├── __main__.py               ← CLI 入口：六子命令 argparse 分发
│   ├── config.py                 ← 环境变量 → 配置对象（零硬编码密钥）
│   ├── boundary.py               ← 边界校验：越权写回 / 金额精度 / 跨期拒写
│   ├── idempotency.py            ← 批次幂等键 / 断点续跑 / 覆盖保护
│   ├── cli/
│   │   ├── run.py                ← run 跑批主流程
│   │   ├── commands.py           ← 六子命令实现
│   │   └── render.py             ← 终端三态渲染（加载 / 空 / 错）
│   ├── adapters/                 ← 三形态取数 → 同一 ChargeRecord
│   │   ├── base.py               ← ChargeRecord 契约 + 金额解析 + 适配异常
│   │   ├── common.py             ← 三形态共用的行构造 / 脏行 / 告警
│   │   ├── fieldmap.py           ← 视图 / 文件 / 接口字段映射表
│   │   ├── file_drop.py          ← 文件投递（xlsx / csv / GB18030）
│   │   ├── db_view.py            ← 只读视图 / 只读 SQL
│   │   └── http_api.py           ← 正式接口（分页 / 超时 / 部分成功）
│   ├── dictionary/               ← 14 类口径字典树（核心）
│   │   ├── model.py              ← CategoryNode / NodeRule / DictionaryVersion
│   │   ├── catalog.py            ← 14 类官方名录 + 别名 + 版本号
│   │   ├── catalog_meta.py       ← 生效期 / 结构化 basis_ref / 别名校验
│   │   ├── loader.py             ← 加载器 + 自校验 + 版本不匹配拒绝
│   │   ├── matcher.py            ← 四级匹配 + 同名跨科室歧义拒绝
│   │   └── hospital_map.csv      ← 院内「收费项目 → 14 类」对照表
│   ├── pipeline/                 ← 四段链（核心）
│   │   ├── base.py               ← 段基类 {reasoning, output} 留痕契约
│   │   ├── analyse.py            ← 项目名 / 备注 → 术语表
│   │   ├── locate.py             ← 术语 + 科室 → 14 类候选子集
│   │   ├── verify.py             ← 节点规则核对 + 勾稽预核对
│   │   ├── assign.py             ← 受限收敛唯一归属 / 显式拒判
│   │   ├── orchestrator.py       ← 四段串联 + 段级重跑 + 版本复算
│   │   └── vertical.py           ← 竖切归类主路径（保留）
│   ├── judge/                    ← 判定与指标（核心）
│   │   ├── engine.py             ← 判定内核：三态 + 依据校验
│   │   ├── semantic.py           ← 残差语义消歧规则（院内经验口径）
│   │   ├── metrics.py            ← 混淆矩阵 + 阈值门槛
│   │   ├── reconciliation.py     ← 勾稽复算（不平不抹平）
│   │   ├── baseline.py           ← 确定性基线
│   │   └── benchmark.py          ← 1.2 万行规模实测
│   ├── gateway/                  ← ModelGateway（OpenAI-compatible）
│   │   ├── schema.py             ← 结构化输出 schema + 二次校验
│   │   └── client.py             ← 调用 / 错误语义 / 审计 / 降级
│   ├── state/                    ← 批次状态与人工确认
│   │   ├── machine.py            ← 状态机 + 迁移守卫 + 终态幂等
│   │   ├── confirmation.py       ← 待确认清单解析（裁定回填）
│   │   └── audit.py              ← 批次快照 + 逐条依据 + 写回回执
│   ├── export/                   ← 导出包 + 报表
│   │   ├── xlsx.py               ← 4 sheet 还原表 + 三态底色
│   │   ├── csv_md.py             ← 归属明细 / 待确认清单 / 勾稽报告
│   │   ├── manifest.py           ← 批次凭据
│   │   ├── report.py             ← 14 类占比与环比
│   │   └── attribution.py        ← 口径反查 + 差异归因
│   ├── outbound/                 ← 出站写回
│   │   ├── finance_client.py     ← 财务系统映射接口 POST/GET
│   │   ├── retry.py              ← 幂等键 + 退避重试 + 错误码
│   │   └── history.py            ← 历史映射增量
│   ├── observability/            ← 结构化日志 + 统一错误码 + 运行摘要
│   ├── tokens/                   ← 令牌层（终端 ANSI + xlsx 样式）
│   └── design/                   ← 视觉骨架（静态样例）
├── reports/                      ← 实测证据（不删除）
│   ├── gold-matrix.*             ← 金标准对拍混淆矩阵
│   ├── benchmark.md              ← 1.2 万行规模实测
│   ├── baseline-vs-product.md    ← 基线净增益 / 回归
│   ├── stress-dataset.md         ← 压力集说明
│   ├── adapter-conformance.md    ← 三形态一致性
│   └── data-shape-hardening.md   ← 脏形态加固实测
└── tests/
    ├── gold/                     ← 金标准夹具（69 例人工标注）
    ├── stress/                   ← 合成压力集（1.2 万行）
    ├── samples/                  ← 单测边界样例（不参与规模结论）
    └── test_*.py                 ← 全量回归
```

完整逐行职责见 `docs/architecture.md` 与 round 根 `plan.md`。

---

## License

MIT

---

## 关注我们

欢迎扫码关注公众号，获取项目更新与交流加群：

![关注我们](qrcode.jpg)