# 金标准对拍 · 混淆矩阵

- 样本总数：69
- 口径版本：b9a59bbe64a2334d

## 指标

| 指标 | 实测 | 门槛 | 结论 |
| --- | ---: | ---: | --- |
| precision | 1.0000 | ≥ 0.90 | 通过 |
| recall | 0.8571 | ≥ 0.85 | 通过 |
| 拒判率 | 0.0000 | ≤ 0.10 | 通过 |
| exact_match | 1.0000 | — | — |

- TP=30 / FP=0 / FN=5 / TN=34
- 歧义率：0.2899

## 按规则归因（误判分组）

| 归因规则 | 误判条数 |
| --- | ---: |
| confirmed | 5 |

## 逐条明细

| case_id | 期望 | 实判 | 类别(期望/实判) | 正确 |
| --- | --- | --- | --- | --- |
| gold-pos-01 | confirmed | confirmed | BED / BED | 是 |
| gold-pos-02 | confirmed | confirmed | DIAG / DIAG | 是 |
| gold-pos-03 | confirmed | confirmed | EXAM / EXAM | 是 |
| gold-pos-04 | confirmed | confirmed | LAB / LAB | 是 |
| gold-pos-05 | confirmed | confirmed | TREAT / TREAT | 是 |
| gold-pos-06 | confirmed | confirmed | SURG / SURG | 是 |
| gold-pos-07 | confirmed | confirmed | NURS / NURS | 是 |
| gold-pos-08 | confirmed | confirmed | MATL / MATL | 是 |
| gold-pos-09 | confirmed | confirmed | WMD / WMD | 是 |
| gold-pos-10 | confirmed | confirmed | HMD / HMD | 是 |
| gold-pos-11 | confirmed | confirmed | CPM / CPM | 是 |
| gold-pos-12 | confirmed | confirmed | GEN / GEN | 是 |
| gold-pos-13 | confirmed | confirmed | REG / REG | 是 |
| gold-pos-14 | confirmed | confirmed | OTH / OTH | 是 |
| gold-pos-15 | confirmed | confirmed | BED / BED | 是 |
| gold-pos-16 | confirmed | confirmed | DIAG / DIAG | 是 |
| gold-pos-17 | confirmed | confirmed | EXAM / EXAM | 是 |
| gold-pos-18 | confirmed | confirmed | LAB / LAB | 是 |
| gold-pos-19 | confirmed | confirmed | TREAT / TREAT | 是 |
| gold-pos-20 | confirmed | confirmed | SURG / SURG | 是 |
| gold-pos-21 | confirmed | confirmed | NURS / NURS | 是 |
| gold-pos-22 | confirmed | confirmed | MATL / MATL | 是 |
| gold-pos-23 | confirmed | confirmed | WMD / WMD | 是 |
| gold-pos-24 | confirmed | confirmed | BED / BED | 是 |
| gold-pos-25 | confirmed | confirmed | HMD / HMD | 是 |
| gold-pos-26 | confirmed | confirmed | CPM / CPM | 是 |
| gold-pos-27 | confirmed | confirmed | GEN / GEN | 是 |
| gold-pos-28 | confirmed | confirmed | REG / REG | 是 |
| gold-pos-29 | confirmed | confirmed | OTH / OTH | 是 |
| gold-pos-30 | confirmed | confirmed | WMD / WMD | 是 |
| gold-amb-01 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-02 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-03 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-04 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-05 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-06 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-07 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-08 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-09 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-10 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-11 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-12 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-13 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-14 | ambiguous | ambiguous | - / - | 是 |
| gold-amb-15 | ambiguous | ambiguous | - / - | 是 |
| gold-rej-01 | rejected | rejected | - / - | 是 |
| gold-rej-02 | rejected | rejected | - / - | 是 |
| gold-rej-03 | rejected | rejected | - / - | 是 |
| gold-rej-04 | rejected | rejected | - / - | 是 |
| gold-rej-05 | rejected | rejected | - / - | 是 |
| gold-rej-06 | rejected | rejected | - / - | 是 |
| gold-rej-07 | rejected | rejected | - / - | 是 |
| gold-rej-08 | rejected | rejected | - / - | 是 |
| gold-rej-09 | rejected | rejected | - / - | 是 |
| gold-rej-10 | rejected | rejected | - / - | 是 |
| gold-rej-11 | rejected | rejected | - / - | 是 |
| gold-rej-12 | rejected | rejected | - / - | 是 |
| gold-rej-13 | rejected | rejected | - / - | 是 |
| gold-rej-14 | rejected | rejected | - / - | 是 |
| gold-wrong-01 | confirmed | confirmed | CPM / CPM | 是 |
| gold-wrong-02 | confirmed | confirmed | HMD / HMD | 是 |
| gold-wrong-03 | confirmed | confirmed | SURG / SURG | 是 |
| gold-wrong-04 | confirmed | confirmed | EXAM / EXAM | 是 |
| gold-wrong-05 | confirmed | confirmed | GEN / GEN | 是 |
| gold-wrong-06 | ambiguous | ambiguous | - / - | 是 |
| gold-wrong-07 | ambiguous | ambiguous | - / - | 是 |
| gold-wrong-08 | ambiguous | ambiguous | - / - | 是 |
| gold-wrong-09 | ambiguous | ambiguous | - / - | 是 |
| gold-wrong-10 | ambiguous | ambiguous | - / - | 是 |
