# 数据质量报告（清洗后）

- 输入：`dirty_demo.csv`（25 行 × 7 列，编码 utf-8-sig，sha256 934d03c329e81905）
- 输出：`cleaned.csv` 23 行 × 9 列（原列 7 + 标记列 2）
- 行数核对：25 输入 − 1 全行重复 − 1 主键重复 = 23 输出（一致）
- 规则：`rules`（缺失/未检测/哨兵/低于检出限/单位/上下限/大小写/分类映射/去重键）；动作明细见 `cleaning_log.json`、`row_changes.csv`

## 1. 字段级问题清单

| 字段 | 缺失数(后) | 缺失% | 缺失原因计数 | 其他动作 | 异常值标记数 | 异常值上下界 | 单位未知 |
|---|---|---|---|---|---|---|---|
| 样品编号 | 0 | 0.00 | — | {"lowercase": 25, "strip_whitespace": 1} | 0 | — | 0 |
| 采样日期 | 0 | 0.00 | — | {"convert_date": 3} | 0 | — | 0 |
| 组别 | 0 | 0.00 | — | {"categorical_map": 18, "strip_whitespace": 1, "lowercase": 1} | 0 | — | 0 |
| 性别 | 0 | 0.00 | — | {"categorical_map": 23} | 0 | — | 0 |
| 浓度(mg/L) | 5 | 21.74 | {"below_lod:<0.5": 1, "not_detected:nd": 1, "sentinel:-999": 1, "out_of_range:[0,1000]": 1, "missing_token:n/a": 1} | {"convert_unit": 1, "set_missing": 5} | 1 | [6.625, 16.03] | 0 |
| pH | 1 | 4.35 | {"out_of_range:[0,14]": 1} | {"set_missing": 1, "strip_whitespace": 1} | 0 | [6.8, 7.6] | 0 |
| 备注 | 2 | 8.70 | {"not_detected:未检测": 1, "missing_token:n/a": 1, "missing_token:-": 1} | {"strip_whitespace": 1, "set_missing": 3} | 0 | — | 0 |

## 2. 重复记录

- 全行重复删除 1 行：[14]
- 主键列 ['样品编号']，主键重复删除 1 行：[11]
  - 组 {"样品编号": "s12"}：保留行 12，删除行 [11]

## 3. 转换记录（汇总）

- 单位换算 1 格；日期转 ISO 3 格；数值文本规范化 0 格；<LOD 取半 0 格
- 动作总计数：{"lowercase": 26, "categorical_map": 41, "strip_whitespace": 4, "convert_date": 3, "convert_unit": 1, "set_missing": 9, "flag_outlier": 1, "drop_row": 2}

## 4. 规则与依据

- 缺失：录入缺失（空/NA/NaN/…）、未检测（ND/未检出）与低于检出限（<x）分别登记原因，不混为 0
- 哨兵：[-9999.0, -999.0, -99.0, 9999.0] → 缺失并记原因（避免 -999 进均值）
- 异常值：Tukey 1.5×IQR（上下界写入标记列与报告），**只标记不删除**，保留原始值供敏感性分析
- 去重：去重键 ['样品编号']，保留策略 most_complete（缺失最少优先，并列取原行号最小）
- 格式：日期统一 ISO 8601；单位按 `units` 映射表换算到目标单位并写 before/after

## 5. 残余问题（需人工确认）

- 无单位未知项
- 请确认：上下限（`limits`）与去重键（`dedup_key`）是否符合本数据的物理/业务口径
- 请确认：被标记的异常值是否剔除（本流程默认保留，建议做剔除/保留敏感性分析）

