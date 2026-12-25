# 清洗规则字段说明（rules.json）

默认值见 `assets/default_rules.json`；`clean.py` 会把 `--rules` 里的键覆盖到默认值上（字典类键做合并，列表类键整体替换）。
v3 默认：`sentinels=[]`、`dedup_key=[]`、`dedup_enabled=false`、`outlier_iqr_k=null`、`impute_policy=none`、`lod_policy=keep`、`date_convert=auto`；
只有 `case_rules.py` 从 workorder/字典读到显式规则时才会启用单位/上下限/去重/IQR/填补类动作。

| 字段 | 类型 | 含义 | 例 |
|---|---|---|---|
| `missing_tokens` | list[str] | 视为「录入缺失」的文本（v3 默认收窄：`""`/na/n/a/nan/null/missing；其余仅显式配置） | `["", "na", "n/a", "nan", "null", "missing"]` |
| `not_detected_tokens` | list[str] | 「未检测 / ND / 未检出」，与真值 0 区分；v3 默认空 | `[]`（显式时才配） |
| `missing_tokens_by_field` / `not_detected_tokens_by_field` / `sentinels_by_field` | dict | 字典指标级规则，只作用于该列（备注等文本列不被污染） | `{"missing_tokens_by_field":{"note":["nd"]},"sentinels_by_field":{"value":[-999]}}` |
| `sentinels` | list[number] | 数值哨兵；**v3 默认空**，只有字典/workorder 标明含义时才启用 | `[-999]`（来自字典） |
| `lod_policy` | `"keep"` / `"missing"` / `"half"` | v3 默认 `keep`：`<x` 原样保留；`missing` 置空记 `below_lod:`；`half` 取 LOD/2 记 `impute_lod_half`（必须显式） | `"keep"` |
| `date_convert` | `"auto"` / `"always"` / `"never"` | 默认 `auto`：只有同列混用多种日期形态才转 ISO；显式 `always`/`never` 覆盖 | `"auto"` |
| `date_convert_by_field` | dict | 字典/workorder 对某列的日期显式规则 | `{"日期": "always"}` |
| `units` | `{列: {target, factors}}` | 单位换算表：`factors[单位]` 为乘到 `target` 的倍率；未列出的单位 → `unit_unknown` 进 `residual_issues` | `{"浓度(mg/L)": {"target": "mg/L", "factors": {"mg/L": 1.0, "μg/L": 0.001, "g/L": 1000.0}}}` |
| `limits` | `{列: [lo, hi]}` | 物理/业务上下限（`null` 表示不限）；越界 → 置缺失记 `out_of_range` | `{"pH": [0, 14]}` |
| `lowercase` | list[str] | 这些列文本转小写（统一大小写口径，如编号/组别） | `["样品编号", "组别"]` |
| `categorical_map` | `{列: {规范值: [别名…]}}` | 分类口径映射（比较时忽略大小写） | `{"性别": {"male": ["m", "male", "男"], "female": ["f", "female", "女"]}}` |
| `dedup_key` | list[str] | 主键列；v3 默认空。只有 workorder/字典显式要求去重时才执行（先全行重复、再主键） | `["样品编号", "采样日期"]` |
| `dedup_enabled` | bool | v3 默认 `false`；显式去重才 `true` | `false` |
| `dedup_keep` | `"most_complete"` / `"first"` | 主键重复组里保留哪一行：缺失最少（并列取原行号最小）或第一行 | `"most_complete"` |
| `outlier_iqr_k` | number/null | **v3 默认 null**；只有显式要求才做 Tukey IQR，只写 `flag_outlier_<列>`，不删行 | `1.5`（来自 workorder） |
| `round` | `{列: 小数位}` | 换算后保留小数位（`round(val, d)`） | `{"浓度(mg/L)": 2}` |
| `impute_policy` | `"none"`（v3 默认） | 不做均值/中位数/众数填补；低于检出限取半是单独显式规则 | `"none"` |
| `rule_sources` | dict | 规则来源（字典行 / workorder / 默认值），写入 dq_report/cleaning_log | 见生成文件 |

## 处理顺序（每格）

1. 文本归一（去零宽、trim、压缩空白）→ `strip_whitespace`
2. 空 / `missing_tokens` → `set_missing` reason `missing_token:…`
3. `not_detected_tokens` → `set_missing` reason `not_detected:…`
4. `<x`（`<`/`＜`/`<=`）→ `below_lod`（按 `lod_policy`）
5. **日期**：默认只有同列混格式（或显式日期规则）才转 ISO；统一格式保留原串；已授权时 `%Y/%m/%d` 等 → `convert_date`
6. 数值（含 `1.2e1`、`12.5 mg/L`）；**未命中规则的数值格原样保留**（`2.0`/`001`/`-3.0` 等）：
   - 命中 `sentinels` → 置缺失 `sentinel:…`
   - 带单位：只有真正换算才改并记 `convert_unit`；未知单位 → 原串保留（含单位），`unit_unknown` 按列汇总进 `residual_issues_by_field`
   - 越 `limits` → 置缺失 `out_of_range:[lo,hi]`
   - `round[列]` → 显式小数位；只在数值确实变化时记 `round`
7. 文本：`lowercase` → `categorical_map`（未命中保留原值）

每个动作都写 `row/field/before/after/action/reason/rule_source`。
**rule_source 必须非空**（无显式来源时写 `default:<action>`）；`verify_clean` V11 逐格检查 before→after 日志链。

## 行级动作

| 动作 | 何时 | 记在哪 |
|---|---|---|
| `flag_outlier` | **仅显式** `outlier_iqr_k` 时：数值列 n≥8 且 IQR>0，Tukey 之外的格 | `flag_outlier_<列>` = 1；边界写 `dq_report.fields.<列>.outlier_bounds` |
| `drop_row` (exact_duplicate_of_row_N) | **仅显式启用去重**时：清洗后整行与更早一行完全相同 | 行号进 `dq_report.dedup.exact_duplicate_rows` |
| `drop_row` (key_duplicate_kept_row_N) | **仅显式启用去重**时：主键重复组里非保留行 | 组信息进 `dq_report.dedup.key_groups` |

## 报告口径

- 字段缺失数 = cleaned.csv 中该列为空的格数；缺失率 = 缺失数 / 输出行数。
- 缺失原因计数来自 `set_missing` 动作的 `reason`（按字段聚合）。
- 异常值数 = `flag_outlier_<列>` 求和（与 `flag_outlier` 动作数一致）；未启用时无该列。
- 行数核对：`in − removed_exact_duplicate − removed_key_duplicate == out`。
- v3 的 `verify_clean` V9 只在 `dedup_enabled=true` 时要求 cleaned 无重复；否则保留原始重复行是合法的。
- v3 的 `verify_clean` V11：保留行上有差异无日志、日志链不吻合、空 `rule_source` 均判失败；`clean_check.stats` 记录 `changed_cells_checked`/`changed_without_log`/`empty_rule_source_actions`/`log_chain_mismatch`。
