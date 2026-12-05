# 压力集数据说明

**合成集，非院内真实数据。** 仅用于规模与鲁棒性验收，不参与准确率结论。

- 行数：12000
- 种子：20261001（同种子两次生成文件 sha256 一致）
- 账期：2026-10
- 文件：tests/stress/his-revenue-stress.csv
- 文件 sha256：`37dd56e37f0557f1f7810b7401c766e02ad67cd476bbab00de0454f7cfe00292`
- 脏行条数：921（占比 7.67%）

## 脏形态分布

| 形态 | 条数 |
| --- | ---: |
| rare_char | 123 |
| thousands | 125 |
| paren_negative | 125 |
| zero_amount | 98 |
| missing_dept | 111 |
| missing_item_code | 129 |
| duplicate_ref | 111 |
| long_name | 99 |
