# 院内财务系统映射接口契约 v1

> 本协议是收入费用归类系统出站写回的唯一正式对接方式。脱敏替身只出现在测试数据层，
> 不是最终对接方式。字段名与 `src/revenue_category/outbound/finance_client.py::REQUEST_FIELDS`
> 逐字段一致。

## 写回：POST /api/v1/revenue-structure/mappings

| 项 | 值 |
|---|---|
| URL | `{FINANCE_BASE_URL}/api/v1/revenue-structure/mappings` |
| 鉴权 | `Authorization: Bearer {FINANCE_API_TOKEN}` |
| 幂等 | `Idempotency-Key: sha256(period\|item_code\|dept_code\|dictionary_version)` |
| Content-Type | `application/json` |

### 请求体字段

| 字段 | 类型 | 必填 | 说明 | 示例 |
|---|---|---|---|---|
| period | string | 是 | 账期 `YYYY-MM`（非自然月） | `2026-10` |
| item_code | string | 否* | 院内收费项目编码（权威键） | `01010100` |
| dept_code | string | 否* | 科室编码 | `0101` |
| category_code | string | 是 | 14 类闭集编码 | `BED` |
| basis_ref | string | 是 | 判定依据（文件+文号+条款） | `医保办发〔2021〕34 号 §1` |
| dictionary_version | string | 是 | 口径版本号 | `b9a59bbe64a2334d` |
| source_ref | string | 是 | 原始行标识，供回指 | `row:00001` |

\* `item_code` 与 `dept_code` 至少其一非空（弱键条目用科室+项目名定位）。

### 响应

```json
{ "mapping_id": "MAP-202610-000123", "received_at": "2026-10-11T10:00:00+08:00" }
```

`mapping_id` 写入批次快照的写回回执 ID，可按期间反查。

### 错误码

| HTTP | 本系统错误码 | 处理 |
|---|---|---|
| 401 / 403 | `E_API_AUTH` | 凭据问题，**不重试**，显式失败 |
| 400 / 422 | `E_API_CLIENT` | 字段校验失败，不重试 |
| 5xx | `E_API_5XX` | 指数退避重试 ≤2 次 |
| 超时 | `E_API_TIMEOUT` | 指数退避重试 ≤2 次 |

## 辅助读：GET /api/v1/revenue-structure/mappings?period=

拉历史映射做增量归类。返回分页结构：

```json
{ "items": [ {"item_code":"...", "dept_code":"...", "category_code":"...",
              "dictionary_version":"..."} ], "next_cursor": null }
```

## 提交范围约束

只提交 `confirmed` 条目。未确认条目写回计数必须为 0（spec.md §8 确认回写）。
越权条目在提交前由边界校验（id 35）拦下，整批拒绝并列出违规条目。
