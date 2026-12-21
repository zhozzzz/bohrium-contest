# 清洗规则字段说明（rules.json）

默认值见 `assets/default_rules.json`；`clean.py` 会把 `--rules` 里的键覆盖到默认值上（字典类键做合并，列表类键整体替换）。

| 字段 | 类型 | 含义 | 例 |
|---|---|---|---|
| `missing_tokens` | list[str] | 视为「录入缺失」的文本（比较前转小写、去空白） | `["", "na", "n/a", "nan", "null", "none", "-"]` |
| `not_detected_tokens` | list[str] | 「未检测 / ND / 未检出」，与真值 0 区分 | `["未检测", "nd", "bdl"]` |
| `sentinels` | list[number] | 数值哨兵（仪器/录入习惯），命中即置缺失并记 `sentinel:` | `[-999, -9999, 9999, -99]` |
| `lod_policy` | `"missing"` / `"half"` | `<x` 低于检出限：默认标记为缺失（记 `below_lod:`）；`half` 时取 LOD/2 并记 `impute_lod_half` | `"missing"` |
| `units` | `{列: {target, factors}}` | 单位换算表：`factors[单位]` 为乘到 `target` 的倍率；未列出的单位 → `unit_unknown` 进 `residual_issues` | `{"浓度(mg/L)": {"target": "mg/L", "factors": {"mg/L": 1.0, "μg/L": 0.001, "g/L": 1000.0}}}` |
| `limits` | `{列: [lo, hi]}` | 物理/业务上下限（`null` 表示不限）；越界 → 置缺失记 `out_of_range` | `{"pH": [0, 14]}` |
| `lowercase` | list[str] | 这些列文本转小写（统一大小写口径，如编号/组别） | `["样品编号", "组别"]` |
| `categorical_map` | `{列: {规范值: [别名…]}}` | 分类口径映射（比较时忽略大小写） | `{"性别": {"male": ["m", "male", "男"], "female": ["f", "female", "女"]}}` |
| `dedup_key` | list[str] | 主键列（`[]` 表示只去全行重复）。先删全行重复，再按主键删 | `["样品编号", "采样日期"]` |
| `dedup_keep` | `"most_complete"` / `"first"` | 主键重复组里保留哪一行：缺失最少（并列取原行号最小）或第一行 | `"most_complete"` |
| `outlier_iqr_k` | number | IQR 系数（默认 1.5）；只写 `flag_outlier_<列>`，不删行 | `1.5` |
| `round` | `{列: 小数位}` | 换算后保留小数位（`round(val, d)`） | `{"浓度(mg/L)": 2}` |

## 处理顺序（每格）

1. 文本归一（去零宽、trim、压缩空白）→ `strip_whitespace`
2. 空 / `missing_tokens` → `set_missing` reason `missing_token:…`
3. `not_detected_tokens` → `set_missing` reason `not_detected:…`
4. `<x`（`<`/`＜`/`<=`）→ `below_lod`（按 `lod_policy`）
5. **日期**（含 `%Y年%m月%d日`、`%Y%m%d`（仅日期列名）、`%Y/%m/%d` 等）→ ISO 8601 → `convert_date`
6. 数值（含 `1.2e1`、`12.5 mg/L`）：
   - 命中 `sentinels` → 置缺失 `sentinel:…`
   - 带单位：按 `units[列]` 换算 → `convert_unit`；未知单位 → `unit_unknown`（保留数值，进 `residual_issues`）
   - 越 `limits` → 置缺失 `out_of_range:[lo,hi]`
   - `round[列]` → 保留小数位
7. 文本：`lowercase` → `categorical_map`（未命中保留原值）

## 行级动作

| 动作 | 何时 | 记在哪 |
|---|---|---|
| `flag_outlier` | 数值列 n≥8 且 IQR>0，Tukey 1.5×IQR 之外的格 | `flag_outlier_<列>` = 1；边界写 `dq_report.fields.<列>.outlier_bounds` |
| `drop_row` (exact_duplicate_of_row_N) | 清洗后整行与更早一行完全相同 | 行号进 `dq_report.dedup.exact_duplicate_rows` |
| `drop_row` (key_duplicate_kept_row_N) | 主键重复组里非保留行 | 组信息进 `dq_report.dedup.key_groups` |

## 报告口径

- 字段缺失数 = cleaned.csv 中该列为空的格数；缺失率 = 缺失数 / 输出行数。
- 缺失原因计数来自 `set_missing` 动作的 `reason`（按字段聚合）。
- 异常值数 = `flag_outlier_<列>` 求和（与 `flag_outlier` 动作数一致）。
- 行数核对：`in − removed_exact_duplicate − removed_key_duplicate == out`。
