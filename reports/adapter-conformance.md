# 三形态取数一致性

- 账期：2026-10
- 样例条数：3（脱敏固定样例，非院内真实数据）
- 字段映射版本：8bd15adc4e4aff93
- 判定口径：逐条比对 `period / dept_code / dept_name / item_code / item_name / amount / direction / charge_time / source_ref / weak_key`

| 取数形态 | 输入行 | 有效记录 | 脏行 | 告警 |
| --- | ---: | ---: | ---: | ---: |
| 只读视图 | 3 | 3 | 0 | 2 |
| 文件投递 | 3 | 3 | 0 | 2 |
| 正式接口 | 3 | 3 | 0 | 2 |

## 逐字段结论：全部相等

- 金额以 `Decimal` 两位小数逐条比对：['1200.00', '-45.00', '88.60']
- `source_ref` 逐条回指：['ROW-00001', 'ROW-00002', 'ROW-00003']
- 三形态缺同一必填字段时均抛 `AdapterSchemaError`，错误类型一致。
- 导出结构不含患者标识字段。
