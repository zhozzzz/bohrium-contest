# 与“默认清洗做法”的对照（本地构造，非官方白板）

> 说明：不是官方“基础 Agent vs 加载 Skill”的对照。用同一份 25 行合成脏表（`dirty_demo.csv`），
> 把常见的“通用脚本”做法与本 Skill 的产物按同一张检查表（V1–V10）和题面点名的失误逐项对照。

| 题面点名的典型表现 | 通用脚本常见做法 | 本 Skill 的处置（示例数字） |
|---|---|---|
| 不读数据字典/字段语义 | 直接 `pd.read_csv(...).dropna()` | 规则外置 `rules.json`（单位表、上下限、分类映射、去重键、保留策略），逐格写 reason |
| 缺失按均值一填 | `fillna(df.mean())` | 分原因置缺失（`below_lod`/`not_detected`/`sentinel`/`missing_token`/`out_of_range` 各计数），不填均值；要填也要写清策略 |
| “未检测”当 0 | `fillna(0)` 或把 ND 当 0 | ND 记 `not_detected` → 缺失；与 `<LOD`、真值 0 区分 |
| 去重只删整行完全相同 | `drop_duplicates()` | 先删全行重复（1 行），再按 `dedup_key` 删主键重复（1 行），保留缺失最少的行并写清保留/删除行号 |
| 格式转换丢精度 / 日期变文本 | `pd.to_datetime(errors='coerce')` | 3 种日期写法 → ISO 8601（`convert_date`），原值在 `before`；`μg/L`→`mg/L` ×0.001（`convert_unit`） |
| 报告靠自然语言、数字与结果表对不上 | 报告手工写 | `dq_report.json` 与 `dq_report.md` 同一份计算；`verify_clean.py` 重算比对（缺失数、缺失率、异常值数、动作计数、转换计数） |
| 覆盖原文件、无法回退 | `df.to_csv(path)` 覆盖 | 输出 `cleaned.csv`；`manifest.json` 记输入 sha256，复核 V8 查原文件没变 |
| 异常值未判 | 不判或直接删 | Tukey 1.5×IQR 只标记：`flag_outlier_浓度(mg/L)=1`（26.0，界 [6.625, 16.025]），保留 |

## 具体数字对照（同一列 `浓度(mg/L)`）

| 做法 | n | mean | sd | 说明 |
|---|---|---|---|---|
| 本 Skill 清洗后 | 18 | 11.833 | 3.787 | 23 行 − 5 个缺失（按原因分别登记） |
| 通用脚本：`-999` 保留、不可解析填 0 | 25 | **−32.184** | — | 哨兵值直接把均值拉负（median 10.1 却看不出问题） |
| 通用脚本：缺失按均值填补 | 25 | 12.150 | 3.079 | 均值接近，但 sd 被压小（3.08 vs 3.79），不确定性被抹掉 |

**复核**：`clean_check.json` `ok=true`（V1–V10 全过）：rows_in 25 / rows_out 23 / removed_exact 1 / removed_key 1 /
residual_bad_cells 0 / log_vs_cleaned 161 格 / mismatch 0 / actions_total 87 / duplicate_rows_after 0。
