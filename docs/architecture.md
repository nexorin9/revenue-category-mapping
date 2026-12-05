# 架构：状态机、审计链与段级留痕

---

## 1. 整体数据流

```
三形态取数（视图 / 文件 / 接口）→ ChargeRecord（唯一内部结构）
        → 14 类口径字典树（四级匹配 + 版本）
        → 四段链 analyse → locate → verify → assign（逐段留痕）
        → 判定内核（confirmed / ambiguous / rejected + 依据片段）
        → 导出包（4 sheet xlsx + csv + md + manifest）
        → 人工在待确认清单裁定（状态机）
        → 幂等写回财务系统（Bearer + Idempotency-Key）
```

## 2. 归属状态机（`state/machine.py`）

```
pending ──定位唯一候选──► confirmed ──submit 写回成功──► written_back
   │
   ├──多候选 / 无依据──► ambiguous ──裁定某类──► confirmed
   │                          └──裁定拒判──► rejected
```

- 非法迁移（`ambiguous → written_back`）抛 `IllegalTransitionError` 拒绝，不静默推进；
- `written_back` / `rejected` 为终态，重复推进报错；
- 每次迁移留痕：谁 / 何时 / 依据哪条结论；
- 快照按 `period + case_id` 落盘可读回（国务院令第 735 号第十六条留痕要求）。

## 3. 审计链（`state/audit.py`）

一个账期的批次快照 `snapshot-<period>.json` 含：

| 字段 | 内容 |
|---|---|
| 输入摘要 | 输入行数、指纹 |
| 字典版本 | `dictionary_version` |
| 逐条依据 | `case_id` + `evidence_text` + `evidence_span` |
| 模型调用审计 | `call_id` / 模型名 / `prompt_hash` / `latency_ms` / 输出类别 / 是否降级 |
| 写回回执 | `writeback_receipt_id`（远端映射 ID） |
| 确认裁定 | 人工裁定记录 |

完整性校验：任一 confirmed 结论缺依据片段 → 快照校验失败并点名缺失条目。按 period
取回该期快照，跨期互不串档。

## 4. 段级留痕（`pipeline/`）

四段各自返回 `{reasoning, output}`，段产物落 `stages/<段名>/<source_ref>.json`：

```
{
  "stage": "locate",
  "source_ref": "row:00001",
  "reasoning": "术语 [...] + 科室 [...] → 1 个候选（resolved）",
  "output": { "candidates": [...], "state": "resolved" },
  "dictionary_version": "b9a59bbe64a2334d",
  "success": true
}
```

- 段与段只通过显式数据结构通信，禁止段内直接读文件绕过上游；
- 上游段异常 → 短路后续段，保留已完成段产物，不产出半份还原表；
- `replay --stage <段>` 只重跑指定段并复用上游产物；
- 按字典版本复算：给定 `period + version_id` 重算，可与历史批次逐行对拍。

## 5. 关键不变量

1. **幂等键**：批次 `sha256(period|版本|输入指纹)`；映射 `sha256(period|item_code|dept_code|版本)`。
2. **状态校验**：所有确认 / 提交 / 复算入口都过状态机守卫，非法迁移即拒绝。
3. **模型不推进状态**：模型输出只是建议归属；无凭据时降级到确定性路径，残差进待确认桶，写回 0 条。
4. **失败不静默改数据**：脏行进清单、勾稽不平报差额、越权写回整批拒绝、版本不匹配不换版本。
5. **导出无患者标识**：白名单列，禁姓名 / 住院号 / 证件号。

## 6. 模块 ↔ 任务映射

见 round 根 `plan.md` §3 与 `task.json`。核心差异化模块为 `pipeline/` + `dictionary/` +
`judge/` + 差异归因，占任务预算约 41%。
