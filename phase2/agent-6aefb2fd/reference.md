# reference｜字段识别、规则、统计公式与 result.json

## 1. 命令行

| 参数 | 默认 | 说明 |
|---|---|---|
| `--input` | `/input` | 输入目录（`case.json` + 数据文件） |
| `--out` | `/app/output` | 产物目录（报告、stats、图表、result.json） |
| `--work` | `/app/work` | 临时目录（当前只建目录，不写关键产物） |
| `--target` | 空 | 指定因变量列名（覆盖自动识别） |
| `--no-charts` | 关 | 不生成 SVG 图（仍出报告/统计） |

`check_output.py --out <输出> [--input <输入>] [--quiet]`：退出码 0 = PASS 或 PARTIAL（status=partial 且无硬错），1 = FAIL；结果写 `<out>/check_report.json`。

## 2. `case.json` 识别（缺哪个就跳过哪个）

| 键 | 用途 |
|---|---|
| `case_id` / `id` | 写进 `result.json.case_id`；缺失时用输入目录名 |
| `title` / `name` / `task` | 报告抬头；无 `questions` 时 `task` 当问题 |
| `data` / `data_file` / `dataset` / `files` / `path` | 点名的数据文件（相对 `--input` 或绝对路径）；否则扫描目录里所有 csv/tsv/txt/json/sqlite |
| `questions` / `tasks` / `prompts` | 最多 10 条，写进报告与 `result.json.questions` |
| `target` / `targets` / `dependent` / `y` / `label` | 因变量；没有就看 `questions` 里出现的列名；再没有选与其它数值列平均 \|r\| 最大（>0.05）的列 |
| `queries` / `sql` / `sql_queries` | `{id: sql}` 或 `[{id,sql}]`，在 sqlite 上只读执行；失败的查询记入 `queries` 与 `uncertainty`，不中断 |
| `output_contract` | dict（逐 key）或 list（逐项）：结果里必须出现同名 key；按 key 名指到真实产物（report/stats/charts/summary/uncertainty/evidence），认不出的写“见 report.md / stats.json”并列进 `output_contract_notes` |

类型推断：抽样 500 个非缺失值，≥90% 能转 float → numeric；否则唯一值 ≤20 且 < 样本一半 → categorical；否则 text。
缺失记号（不区分大小写）：空串、`na`、`n/a`、`nan`、`null`、`none`、`-`、`--`、`?`、`缺失`、`空`、`无`、`unknown`。

## 3. 清洗（R1–R6）

- R1 字符串去首尾空白；R2 完全重复行（缺失统一视为空串）只留首条；R3 数值列：`1,95.0` → 195.0（去逗号，`%` 结尾也去），空/缺失 → None。
- R4 整列为空 → 丢列；R5 缺失率 >40% → 丢列；否则数值列中位数填补 + `flag_missing_<列>`（只在该列真有缺失时建），类别列众数填补。
- R6 对每个数值列按 IQR 1.5 规则标记 `flag_outlier_<列>`（只标记，不删行；列真有离群才建）。
- `clean_rows.csv` 保留清洗后的行与标记列；`rules.json` 写规则清单与每步明细。

## 4. 统计

| 名称 | 公式 / 口径 |
|---|---|
| 描述统计 | n、均值、样本标准差（n−1）、min/Q1/中位数/Q3/max（线性插值分位）、偏度（总体矩） |
| Pearson r | 皮尔逊相关；p 用 t = r√((n−2)/(1−r²))，双侧 t 分布（正则化不完全 Beta） |
| Spearman ρ | 对 rank 做 Pearson；p 同 t 公式 |
| ANOVA | 单因素：F = (SSB/(k−1))/(SSW/(N−k))，p = 1 − I_x(d2/2, d1/2)，η² = SSB/SST |
| Welch t（k=2） | t=(m1−m2)/√(v1/n1+v2/n2)，df 用 Welch–Satterthwaite，Cohen d 用合并标准差 |
| Kruskal-Wallis | H = 12/(N(N+1))·ΣR_i²/n_i − 3(N+1)，并列校正；p = χ² 生存函数（k−1） |
| OLS | y ~ 1 + 数值自变量（flag 列不进）；系数、标准误、t、p、R²、adj R²、整体 F；设计矩阵奇异时按 \|r\| 最大的一对逐步剔除，记 `dropped_collinear` |

多重比较：所有 p 值是未校正原始值；`stats.n_tests` = 分组检验数 + 相关检验数，报告给 Bonferroni 阈值 `0.05/n_tests`。
分组比较：类别列（2–12 水平）× 每个数值列（最多保留 60 组，按 ANOVA p 升序）；报告与结论只列前 12 组 / 显著项。

## 5. 产物

| 文件 | 内容 |
|---|---|
| `report.md` | 七节：摘要 / 数据与字段（含数据库查询表）/ 清洗规则与影响 / 统计分析（描述、相关、分组、回归）/ 图表（含选图理由）/ 局限与不确定性 / 复现 |
| `stats.json` | tables、profile_raw、profile_clean、cleaning、imputed、outliers、dropped、stats（descriptive/correlations/groups/regression/targets/notes/n_tests）、queries |
| `clean_rows.csv` | 清洗后数据（含 flag 列） |
| `rules.json` | 规则清单 + 每步明细（前后行/列数、填补值、离群阈） |
| `run_log.txt` | 读入/类型/清洗步骤/异常栈尾 |
| `charts/*.svg` | `01_hist_<y>.svg`、`02_box_<y>_by_<g>.svg`、`03_bar_<g>.svg`、`04_corr_heatmap.svg`、`05_scatter.svg`（视数据可用性生成） |
| `result.json` | 见下 |
| `check_report.json` | 自查结果（`ok`、`issues`、`notes`、`checked_numbers`、`contract_keys`） |

`result.json` 固定字段：`case_id / status / task / artifacts{report,stats,clean_rows,rules,run_log,result_json,charts[]} / summary[] / questions[] / data_files[{rel,rows,cols,sha}] / rows_raw / cols_raw / rows_clean / cols_clean / cleaning[] / stats_path / charts[{file,rel,title}] / queries{id:{ok,rows,error}} / evidence{data,rules,stats,clean_rows,run_log,code,kit_sha256,run_script_sha256} / uncertainty[] / change_log[]`；再加上 `output_contract` 的字段与 `output_contract_notes`。

## 6. 常见错误对照

| 现象 | 原因 / 处理 |
|---|---|
| `status=partial`，uncertainty 写“no table found” | 输入目录没有可读表格：确认数据路径（`--input` 指到含数据文件的目录） |
| `status=partial`，“主表只有表头、0 行” | 数据被截断或筛选：换文件或用正确 csv |
| 报告说“回归未完成：设计矩阵奇异” | 自变量完全共线（如 id 与行号、和=常数的列）：看 `dropped_collinear`，或 `--target` 换因变量 |
| `groups` 为空 | 没有 2–12 水平的类别列（或类别列唯一值太多被当 text） |
| `check_output.py` FAIL “报告里找不到 …” | 报告被手改过；重跑 `run_analysis.py`（数字必须由 stats.json 生成） |
| `check_output.py` FAIL “缺 output_contract 字段” | `case.json` 的契约字段名不在 `_contract_value` 规则里：在 result.json 补写该字段（保留真实值） |
| SQL 查询失败 | 查询写错或表名不对：`queries.<id>.error` 有原文；流程继续 |
| 图表 0 张 | 没有数值列，或用了 `--no-charts` |

## 7. 依赖与版本

- Python ≥3.7（标准库：csv/json/sqlite3/math/statistics/hashlib/re/argparse/sys/os/traceback/datetime）；**不需要** numpy/pandas/scipy/matplotlib。
- `evidence.kit_sha256` / `run_script_sha256` 为运行时 `analysis_kit.py` / `run_analysis.py` 的 sha256 前 16 位，用于版本对账。
