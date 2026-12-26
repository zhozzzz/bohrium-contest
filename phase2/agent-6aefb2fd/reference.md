# reference｜字段识别、规则、统计公式与 result.json

## 1. 命令行

| 参数 | 默认 | 说明 |
|---|---|---|
| `--input` | `/input` | 输入目录（`case.json` + 数据文件） |
| `--out` | `/app/output` | 产物目录（报告、stats、图表、result.json） |
| `--work` | `/app/work` | 工作目录：自动读取 `<work>/queries.json` 与 `<work>/answers.json` |
| `--target` | 空 | 因变量列名，可逗号分隔多个；支持归一化匹配（去下划线/空格/单位、中英别名），覆盖自动识别 |
| `--group-by` | 空 | 强制分组列（整数编码的 `class`/`label`/`species`/`类别` 等），可逗号分隔；未给时按列名规则自动识别 |
| `--sql-file` | 空 | 分析者写的 SQL 查询 JSON（`{id: SQL}` 或 `[{id, sql}]`）；在 SQLite 库上执行，结果写 `<out>/query_results/<id>.csv`；默认也读 `<work>/queries.json` |
| `--answers` | 空 | 逐题作答 JSON（格式见 §8）；写进 `result.answers`/`summary` 与报告第一章；默认也读 `<work>/answers.json` |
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
| `output_contract` | dict（逐 key）或 list（逐项）：结果里必须出现同名 key；按 key 名指到真实产物（report/stats/charts/summary/uncertainty/evidence/answers/queries），认不出的置 `null` 并列入 `output_contract_notes` 与 `uncertainty`（不写说明文字）；`required_files: [文件名]` 由脚本把真实产物复制成该文件名并在 `artifacts.required_files` 登记 |
| `group_by` / `分组` | 分组列（可省略；省略时按列名规则自动识别整数编码类别列） |

类型推断：抽样 500 个非缺失值，≥90% 能转 float → numeric；否则唯一值 ≤20 且 < 样本一半 → categorical；否则 text。
**整数编码类别**：numeric 候选里，列名含 `class|cls|label|species|variety|category|group|cluster|grade|level|treatment|cohort|类别|分类|分组|组别|品种|标签` 且取值为 2–12 个整数 → categorical（Wine `class`=1/2/3、Iris `species`=0/1/2 都按类别分组比较）；`--group-by` 可强制任何列。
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

多重比较：分组检验族内做 **Holm–Bonferroni 逐步校正**（`anova_p_holm`、`sig_raw`、`sig_holm`，按 p 升序逐步放大后取累计最大，封顶 1）；“显著”按 `sig_holm` 判断，原始显著但 Holm 后不显著的单独写一句说明；相关检验只报原始 p，`stats.n_tests` = 分组检验数 + 相关检验数，报告给 Bonferroni 阈值 `0.05/n_tests`。
方差齐性粗检：每组记录 `sd_ratio`（组间标准差最大/最小）与 `homogeneity`（>2 提示方差不齐 → 参考 Welch/Kruskal-Wallis）；偏度见描述统计（|偏度|>1 提示强偏态）。
缺失填补敏感性：`complete_case_sensitivity` 用**未填补**的完整案例子集重算前 12 对相关与回归系数，对比“填补后”值；方向反转、|Δr|>0.05 或系数变化 >25% 记入 `material_change` 并写进 `uncertainty`（`stats.sensitivity`）。
分组比较：类别列（2–12 水平）× 每个数值列（最多保留 60 组，按 ANOVA p 升序）；报告与结论只列前 12 组 / 显著项。

## 5. 产物

| 文件 | 内容 |
|---|---|
| `report.md` | **第一章「## 逐题结论与依据」**（每条：结论/关键数值/方法/来源/不确定；无 answers 时写明未提供）+ 七节：摘要 / 数据与字段（含 SQL 查询表与前几行结果）/ 清洗规则与影响 / 统计分析（描述、相关、分组含 Holm、回归、**4.5 统计假设检查与缺失填补敏感性**）/ 图表（含选图理由）/ 局限与不确定性 / 复现（实际运行的绝对命令） |
| `stats.json` | tables、profile_raw、profile_clean、cleaning、imputed、outliers、dropped、stats（descriptive/correlations/groups[含 anova_p_holm/sig_holm/sd_ratio/…]/regression/targets/notes/n_tests）、queries（含 columns/head/n_rows/file/column_summary）、sensitivity、targets_requested、group_cols |
| `query_results/<id>.csv` | 分析者写的每条 SQL 的完整结果（`--sql-file` / `<work>/queries.json` / `case.queries` 中的 `--sql-file` 路径） |
| `clean_rows.csv` | 清洗后数据（含 flag 列） |
| `rules.json` | 规则清单 + 每步明细（前后行/列数、填补值、离群阈） |
| `run_log.txt` | 读入/类型/清洗步骤/异常栈尾 |
| `charts/*.svg` | `01_hist_<y>.svg`、`02_box_<y>_by_<g>.svg`、`03_bar_<g>.svg`、`04_corr_heatmap.svg`、`05_scatter.svg`（视数据可用性生成） |
| `result.json` | 见下 |
| `check_report.json` | 自查结果（`ok`、`issues`、`notes`、`checked_numbers`、`contract_keys`） |

`result.json` 固定字段：`case_id / status / task / artifacts{report,stats,clean_rows,rules,run_log,result_json,charts[],query_results[],required_files?} / summary[]（逐题答案在前 + 统计结论）/ questions[] / answers[] / data_files[{rel,rows,cols,sha}] / rows_raw / cols_raw / rows_clean / cols_clean / cleaning[] / stats_path / charts[{file,rel,title}] / queries{id:{ok,rows,error,file}} / evidence{data,rules,stats,clean_rows,run_log,code,kit_sha256,run_script_sha256,answers_file,queries} / uncertainty[] / change_log[]`；再加上 `output_contract` 的字段与 `output_contract_notes`。
`result.json` v3.2：顶层 `output_contract` 原样保留 case 的契约对象（与 case.json 完全相等）；`status=partial` 的常见原因——无 `answers.json`（有 `questions` 时）、空表/读表失败、清洗后行或列塌缩（0 行/0 列，或输入 ≥50 行掉到 <20%）；`check_output.py` 会把「原对象缺失/不一致」与「契约字段缺失/是说明文字」都记为 FAIL。

## 6. 常见错误对照

| 现象 | 原因 / 处理 |
|---|---|
| `status=partial`，uncertainty 写“no table found” | 输入目录没有可读表格：确认数据路径（`--input` 指到含数据文件的目录） |
| `status=partial`，“主表只有表头、0 行” | 数据被截断或筛选：换文件或用正确 csv |
| `status=partial`，“清洗后行/列异常塌缩” | 清洗后 0 行 / 0 列，或输入 ≥50 行但掉到 <20%：看 `run_log.txt` 的类型判定与清洗后行列数；多为无表头列名/类型认错（有 `.names`/README 时确认列数与列数一致并被采用） |
| 无表头 `.data` 的列名从哪来 | 默认 `col1..colN`（末列类别字符串 `species`、首列 2–10 个整数编码 `class`）；或取 case 的 `columns/column_names/fields/header`、同目录 `.names`/README/`data_dictionary.json`（数量须等于列数；采用时会同步重建行的键，`run_log.txt` 记「采用材料线索（并同步行键）」） |
| 报告说“回归未完成：设计矩阵奇异” | 自变量完全共线（如 id 与行号、和=常数的列）：看 `dropped_collinear`，或 `--target` 换因变量 |
| `groups` 为空 | 没有 2–12 水平的类别列（或类别列唯一值太多被当 text）；整数编码类别列没被判出 → `--group-by 列名` |
| `check_output.py` FAIL “报告里找不到 …” | 报告被手改过；重跑 `run_analysis.py`（数字必须由 stats.json 生成） |
| `check_output.py` FAIL “缺 output_contract 字段” / “契约字段值像说明文字” | 不要改 `/input/case.json`（只读）：契约字段由 `build_result` 自动映射，未识别的置 `null` 并在 `output_contract_notes` 说明；自定义文件名放 `required_files` |
| `check_output.py` FAIL “result.json.answers 为空” / “缺「## 逐题结论与依据」” | 写 `/app/work/answers.json`（§8）后加 `--answers` 重跑 |
| `check_output.py` FAIL “output_contract 指定文件 X 不存在” | `required_files` 里的文件名要有对应产物可复制（report→报告、clean→清洗数据、stat/metric→stats.json、rule→rules.json、log→run_log）；查 `artifacts.required_files` |
| 契约字段值不对 / 想知道某个 key 会指到哪 | `_contract_value` 的顺序（v3）：`required_files` → `query/sql/查询`→`queries` 字典（每条 ok/n_rows/file）→ `clean/清洗`→`clean_rows.csv` → `report/markdown/报告/md`→`report.md` → `chart/figure/plot/visual/图`→图表列表 → `quality/质量`→`report.md` → `stat/metric/result/table/group/compar/test/hypoth/correl/regress/ols/descript/anova/统计/结果/检验/比较/相关/回归/描述`→`stats.json` → `log`→`run_log.txt` → `code/script`→`scripts/run_analysis.py` → `summary/conclusion`→`conclusions` → `uncertain`→`uncertainty` → `source/evidence`→`evidence` → `answer/作答/qa/逐题`→`answers`；仍认不出→`null` 并写 `output_contract_notes` + `uncertainty`（不编造） |
| SQL 查询失败 | 查询写错或表名不对：`queries.<id>.error` 有原文；流程继续 |
| SQL 结果要不要做显著性检验 | SQL 汇总只进 `queries`/`query_results`，**不自动参与主表分组检验**；要对连接/分组变量做检验，用行级明细 CSV 另起一个输入目录当 `--input` 跑，或在 `answers.json` 如实写「仅描述性比较、未做显著性检验」，不得编造 p 值 |
| 图表 0 张 | 没有数值列，或用了 `--no-charts` |

## 7. 依赖与版本

- Python ≥3.7（标准库：csv/json/sqlite3/math/statistics/hashlib/re/argparse/sys/os/traceback/datetime）；**不需要** numpy/pandas/scipy/matplotlib。
- `evidence.kit_sha256` / `run_script_sha256` 为运行时 `analysis_kit.py` / `run_analysis.py` 的 sha256 前 16 位，用于版本对账。


## 8. v2 新增输入文件格式

**`/app/work/queries.json`（或 `--sql-file`）**

```json
{"q1_join": "SELECT m.Cement AS cement, s.Compressive_Strength AS strength FROM mix_design m JOIN strength_test s ON m.mix_id = s.mix_id",
 "q2_groups": "SELECT m.Age AS age, s.Compressive_Strength AS strength FROM mix_design m JOIN strength_test s ON m.mix_id = s.mix_id WHERE m.Age >= 90 OR m.Age < 28"}
```

也接受 `[{"id": "q1_join", "sql": "…"}]`。每条结果写 `query_results/<id>.csv`；失败查询 `ok=false` + `error`，流程继续。`case.json.queries` 里的查询仍自动执行（结果词表形式进 `stats.json.queries`）。

**`/app/work/answers.json`（或 `--answers`）**

```json
[{"question_id": "Q1", "question": "原题文字（可省略，省略时按 questions 顺序配）",
  "answer": "明确结论句，含关键数字", "key_numbers": ["r=0.50", "slope=0.05", "n=1030"],
  "method": "JOIN + Pearson + OLS", "sources": ["query:q1_join", "stats.json.stats.correlations[0]"],
  "uncertainty": "相关不等于因果"}]
```

- `answer` 为空或 `question_id` 缺失的条目会被丢弃（`run_log.txt` 有记录）；
- `sources` 建议写到可回查的定位（`query:<id>`、`query_results/<id>.csv`、`stats.json.<路径>`、`report.md#章节`）；
- `result.answers` 原样保存，`result.summary` 把逐题答案放在最前，报告第一章逐条渲染为 `### QID｜题目`。
