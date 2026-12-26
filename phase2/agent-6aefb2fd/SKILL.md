---
name: data-analysis-flow
description: 多步骤科研数据分析（v2）：脚本负责算出可复核的数字底座（csv/tsv/json/sqlite 导入、画像、R1–R6 规则化清洗留痕、描述统计、Pearson/Spearman、ANOVA/Welch/Kruskal-Wallis + Holm 校正、OLS、方差齐性粗检、缺失填补敏感性对照、SVG 图表、分析者写的 SQL 查询），Agent 负责读题写计划、补查询、逐题作答（answers.json）。产出 report.md（第一章即「逐题结论与依据」，数字与 stats.json 同源）+ stats.json + clean_rows.csv + rules.json + run_log.txt + query_results/*.csv + charts/*.svg + result.json（含 answers、合并 output_contract、契约指定文件名自动复制），check_output.py 硬检查数字同源、逐题覆盖与契约。适用于 /input 下 case.json 给出数据与问题的多步骤数据分析任务。
---

# 多步骤科研数据分析（data-analysis-flow，v2）

## 什么时候用

任务给了一批原始表格/数据库（`/input`：`case.json` + `task.md` + 数据文件 + 数据字典/README），要求清洗、统计、作图、并按 `questions` 逐题给出结论与数字。
**这条 Skill 的分工：脚本算数字底座、跑你写的 SQL；你（Agent）读题写计划、逐题作答。** 不要只交一个通用批处理报告。

## 0. 先定位 Skill 目录（每条命令都用绝对路径）

```bash
SKILL_DIR="$(dirname "$(find /skills -name run_analysis.py 2>/dev/null | head -1)")/.."
SKILL_DIR="$(cd "$SKILL_DIR" && pwd)"                 # 例如 /skills/weekly-skill
test -f "$SKILL_DIR/scripts/run_analysis.py" && echo "skill scripts located: $SKILL_DIR/scripts"
# 注意：此处只定位脚本，不要在写 answers.json 之前运行 check_output.py；正式运行见第 1 节六步流程
```

`/input` **只读**：不要修改 `/input/case.json` 或任何输入文件；所有临时文件（`task_plan.json`、`queries.json`、`answers.json`）写到 `/app/work/`，产物写 `/app/output/`。

## 1. 六步流程（照做）

1. **读题**：`/input/task.md`（若存在）与 `/input/case.json`（`questions` / `target` / `queries` / `output_contract`）、**case.json 里若写了显式清洗规则（`cleaning`/`cleaning_rules`/`rules` 或顶层 `missing`/`outliers`/`dedup`，如 `"missing":{"strategy":"listwise"}`、`"dedup":false`、`"outliers":{"k":3.0,"action":"flag"}`），底座按白名单自动采用**并在 `rules.json` 记 `source=case`、在 `result.json.selfcheck.rule_consistency` 逐项核对「声明参数 = 实际执行」；看不懂的键写进 `uncertainty`、不静默改变行为。读题时把显式规则抄进 `task_plan.json` 的 `cleaning_rules` 字段备查。数据字典与 SQLite schema（`python3 -c "import sqlite3;print(sqlite3.connect('/input/x.db').execute(\"SELECT sql FROM sqlite_master WHERE type='table'\").fetchall())"` 或先跑一次底座看 `run_log.txt`）。把每题要用的目标列、分组列、表/连接键、检验方法写进 `/app/work/task_plan.json`：
   ```json
   {"questions": [{"question_id": "Q1", "question": "…", "target": "Compressive_Strength", "group_by": null,
     "needs_sql": true, "tables": ["mix_design", "strength_test"], "join_key": "mix_id",
     "method": "JOIN + Pearson + OLS", "assumptions_to_check": ["线性", "残差"]}]}
   ```
   > **未完成第 4–6 步（写 `answers.json` + `--answers` 重跑 + `check_output.py` PASS）绝不算任务完成**：案例有 `questions` 而你没写 `answers.json` 时，底座结果写 `status=partial`（只代表数字底座算完，不是失败）；按第 4–6 步写好 `answers.json` 重跑后转为 `success`。Agent 必须继续走完六步再结束；若 `check_output` 报 `answers` 为空或逐题章缺失，优先补 `answers.json` 重跑。
2. **跑底座**（自动识别；识别错了用窄参数覆盖）：
   ```bash
   python3 "$SKILL_DIR/scripts/run_analysis.py" --input /input --out /app/output --work /app/work \
       [--target 列名1,列名2] [--group-by 分组列名] [--analysis-csv /app/output/query_results/<明细查询>.csv] [--no-charts]
   ```
3. **补 SQL + 明细进检验**（有 SQLite/多表且题目要跨表、JOIN 或按组汇总时）：写 `/app/work/queries.json`（`{"q1_join": "SELECT … JOIN … WHERE …"}`）后重跑同一条命令（脚本会自动读取 `<work>/queries.json`，也可 `--sql-file <路径>`）；每条结果写 `/app/output/query_results/<id>.csv`，行数/列名/前 8 行/数值列摘要进 `stats.json.queries` 与报告。**SQL 聚合结果（`AVG`/`COUNT`/`GROUP BY` 汇总）只进 `queries`/`query_results` 供作答引用，不自动参与分组显著性检验**；若题目问的是「组间是否有显著差异 / 相关 / 回归」（要 p 值），就在 `queries.json` 里写一条**行级明细 JOIN SQL**（保留原始观测行，例如 `SELECT o.*, c.salt_level FROM observations o JOIN cultivars c ON c.cid = o.cid`，不要只 `AVG`），重跑底座后用 `--analysis-csv /app/output/query_results/<明细查询id>.csv --group-by 分组列` 再跑一轮（同一 `--out`）——该明细 CSV 会成为主分析表进入画像/相关/分组检验（Holm p）/OLS，`result.json.analysis_csv` 记明细文件名、`rows_raw` 变为明细行数；再用检验后的真实数字写 `answers.json`。若只有汇总 SQL，就在 `answers.json` 如实写「基于 SQL 汇总做描述性比较、未做显著性检验」，**不得编造 p 值**。
4. **逐题作答**：根据 `stats.json`、`query_results/*.csv`、`report.md` 写 `/app/work/answers.json`（每题一条，必须带具体数字与来源）：
   ```json
   [{"question_id": "Q1", "question": "原题", "answer": "明确结论句，含关键数字",
     "key_numbers": ["r=0.50", "slope=0.05"], "method": "JOIN + Pearson + OLS",
     "sources": ["query:q1_join", "stats.json.stats.correlations[0]"], "uncertainty": "…"}]
   ```
5. **带作答重跑**：`python3 "$SKILL_DIR/scripts/run_analysis.py" --input /input --out /app/output --work /app/work --answers /app/work/answers.json [--group-by …] [--sql-file …]`。报告第一章变成「逐题结论与依据」，`result.json.answers` 与 `summary` 也写入逐题答案。
6. **自查**：`python3 "$SKILL_DIR/scripts/check_output.py" --out /app/output --input /input` → 必须 `CHECK PASS`（答案为空、报告无逐题章、契约字段是说明文字、契约文件不存在都会 FAIL；有 `questions` 且有数据却未写 `answers` 时 `check_output` 直接判 FAIL，必须补 `answers.json` 重跑到 PASS）。

## 底座五段（`run_analysis.py` 落盘在 `/app/output`）

| 段 | 做什么 | 产物 |
|---|---|---|
| 1 导入 | 找 `case.json`（没有也继续）；读 csv/tsv/**data**/json/sqlite（**无表头 `.data`/`.csv` 自动保留首行**：缺省列名 `col1..colN`，末列类别字符串名 `species`、首列 2–10 个整数编码名 `class`；同目录 `.names`/README/`data_dictionary.json`/`case.columns` 列数匹配时用真名）；自动分隔符、`NA/null/空/缺失` 识别、`1,95.0` 转数值；执行 `case.json.queries`（结果同样落 `query_results/<qid>.csv` 并记真实 `n_rows`）与 `--sql-file`/`work/queries.json` 的 SQL；**`--analysis-csv` 指定的行级明细 CSV 优先作主分析表**（进入画像/相关/分组检验/OLS） | `run_log.txt`、`stats.json.queries`、`query_results/*.csv` |
| 2 画像 | 每列类型（numeric / categorical / text；**整数编码的 class/label/species/类别/分组 等列判 categorical**，也可 `--group-by` 强制）、缺失数/率、唯一值、均值/标准差/四分位/偏度 | `stats.json.profile_raw` |
| 3 清洗 | R1–R6 规则（**case.json 显式规则优先**），每步记前后行/列数与 `source`（case/default）；`rule_consistency` 逐项核对「声明=实际」 | `rules.json`（含 `source`/`effective_params`/`rule_consistency`）、`clean_rows.csv`、`stats.json.cleaning`、`result.json.selfcheck` |
| 4 统计 | 描述统计；相关（Pearson+Spearman）；分组比较（ANOVA F/p/η²、**Holm 校正 p**、Welch t、Kruskal-Wallis、组间 SD 比与方差齐性提示）；OLS（系数/标准误/t/p/R²/adj R²）；**缺失填补敏感性对照**（完整案例子集 vs 填补后） | `stats.json.stats`、`stats.json.sensitivity` |
| 5 图表+报告 | 按数据形态选图（SVG，原生 `<text>`，无位图）；`report.md`（逐题结论在最前 + 摘要/数据/清洗/统计含 4.5 假设检查/图表/局限/复现）；`result.json`（含 answers、原样 `output_contract`、合并契约字段、`reproduce`）；实际执行的脚本快照复制到 `code/` | `charts/*.svg`、`report.md`、`result.json`、`code/*.py` |

## 清洗规则（R1–R6，固定顺序、全部可追溯）

| 规则 | 动作 | 说明 |
|---|---|---|
| R1_trim | 字符串去首尾空白 | 计数改动单元格 |
| R2_dedup | 完全重复行只留首条（case `"dedup": false` 可关闭、保留全部行） | 记删除行数与前后行数 |
| R3_coerce | 数值列统一转浮点；缺失记号/带单位字符串→None | 记转换单元格数 |
| R5_missing | 整列为空 / 缺失率 >40% → 丢列（阈值可由 case `missing.drop_threshold` / `threshold` 改）；数值列中位数（或 `mean`）填补 + `flag_missing_<列>`；类别列众数填补；case `"missing":{"strategy":"listwise"}` → 含缺失的行整行删除、不填补；`strategy:"none"` → 保留缺失不填补 | 明细见 `stats.json.imputed` |
| R6_outlier | IQR 1.5 规则（case `outliers.k` 可改，如 3.0）：`flag_outlier_<列>` 只标记**不删除**；case `outliers.action:"drop"` → 剔除离群行 | 明细见 `stats.json.outliers` |

`flag_*` 列是质量标记，**不进回归**。

每条规则在 `rules.json` 里记 `source`（`case` / `default`）与 `params`；`result.json.selfcheck.rule_consistency.checks[]` 把「case 声明的参数」与「实际执行」逐项比对（全部 `match=true` 才 `ok=true`），`unrecognized` 列出被忽略的显式键并写进 `uncertainty`。报告与 `answers.json` 里的清洗口径一律以 `rules.json` 为准。

## 报告与 result.json 的硬规则

1. **先答题**：`report.md` 第一章是「## 逐题结论与依据」（每条：结论 + 关键数值 + 方法 + 来源定位 + 不确定），统计明细放后面作底座；没有 `answers.json` 时该章会明确写“未提供逐题作答”。
2. **数字同源**：报告数字由 `stats.json` 的值用同一个 `fmt()` 格式化填入；`check_output.py` 核对报告里能找到 stats 的关键数字（含 Holm p）。
3. **结论按证据强度写**：分组“显著”按 **Holm 校正后** 判断并同时列出原始 p 与 Holm p；原始显著但校正后不显著的单列一句“不作显著差异结论”；相关只报原始 p 并给检验个数与 Bonferroni 阈值；相关不说因果；回归写 R²/adj R²/n；OLS 若自动纳入了纯编号列（如 `id`/`cid`/`oid`），作答解释时**不要把编号列系数当业务效应**，聚焦业务自变量、相关或 SQL 结果。
4. **假设检查写出来**：组间 SD 比 >2 → 优先 Welch / Kruskal-Wallis；|偏度|>1 提示强偏态；有缺失的列给“完整案例 vs 填补后”相关/系数对照，方向反转或 |Δr|>0.05、系数变化 >25% 写入 `uncertainty`。
5. **落盘状态诚实**：`status=success`（全流程跑完；案例有 `questions` 时还必须已带非空 `answers`）或 `partial`（有 `questions` 但未提供 `answers.json`；无数据/空表/读表失败/清洗后行或列塌缩/异常——已写中断前产物并在 `uncertainty` 说明）。
6. **契约字段**：`result.json` 顶层**既原样保留 case 的 `output_contract` 原对象（`output_contract` 键，`check_output.py` 核对完全相等）**，又让 dict 的每个 key / list 的每项以映射后的真实字段/文件路径出现在顶层（如 `experimental_plan`、`cleaned_table`、`query_results`），认不出的置 `null` 并写入 `output_contract_notes` 与 `uncertainty`（**不写说明文字、不编数字**）；`required_files` 指定的自定义文件名由脚本复制真实产物到 `/app/output/<name>`。
7. **可复跑证据**：每次运行都把实际执行的 `run_analysis.py`/`analysis_kit.py`/`check_output.py` 快照复制到 `/app/output/code/`（与包内 sha256 一致），`result.json.artifacts.code_dir`/`code_files` 指向这些真实文件，`result.json.reproduce` 给可复跑命令行、Python 版本、依赖声明与脚本 sha256——他人据此可复算（`check_output.py` 核对 `code_dir` 下两个核心脚本真实存在）。

## 出问题时的自查顺序

1. `check_output.py` FAIL → 看 `check_report.json.issues`：缺 `answers.json` → 第 4 步写好后 `--answers` 重跑；报告缺逐题章/`### Q1｜` → 同上；契约文件不存在 → 看 `output_contract.required_files` 是否在 `artifacts.required_files`；数字不同源 → 重跑，不手改报告；`code_dir`/`code_files` 缺失 → 重跑底座（会自动快照）。
2. 结论不对 → 看 `stats.json`：`targets_requested` 与 `stats.targets` 是否认对因变量（不对 `--target`）；`groups` 为空或 `group_by` 不对 → 整数编码类别列用 `--group-by class`；`queries` 里 SQL 失败的 `error` 直接看；回归“设计矩阵奇异”看 `dropped_collinear`。
3. 跨表问题 → 必须自己写 JOIN SQL 进 `queries.json`（脚本不自动 join）；SQLite schema 用 `sqlite_master` 查。
4. 无表头数据（UCI 原始 `.data`/`.csv` 首行是数据不是列名）：脚本自动识别并保留首行；不给列名时用确定性默认名（`col1..colN`，末列类别字符串 `species`、首列整数编码 `class`），有 `.names`/README/`data_dictionary.json`/`case.columns` 且列数匹配则用真名；要覆盖用 `--target` / `--group-by`（先看 `run_log.txt` 的「无表头数据…默认列名 / 采用材料线索」两行）。
5. `--target` / `--group-by` 以 `.names`/README/数据字典里的**真实列名**为准（例如 Iris 物种列在 `.names` 里叫 `class`，不是问题文本里的 `species`）；传了不存在的列名时脚本会警告并回退自动识别，**看到 `run_log.txt` 有列名警告要用真实列名重跑确认**（`run_log.txt` 的「主表 … 分组列 … 目标列 …」行可直接核对）。
6. 清洗口径对不上 → 看 `rules.json` 的 `source`/`effective_params` 与 `result.json.selfcheck.rule_consistency`：`ok=false` 看哪个 `checks[].match=false`；`unrecognized` 里的键名不在白名单（改用 `cleaning`/`missing`/`outliers`/`dedup` 的标准键名，或把该口径写进 `answers.json` 说明由人工处理）；`clean_rows.csv` 行数应与声明一致。
7. 组间差异题没有 p 值 → 主分析表不是行级明细：按第 3 步写行级 JOIN SQL，加 `--sql-file`（或 `queries.json`）重跑后再加 `--analysis-csv /app/output/query_results/<明细id>.csv --group-by <组列>` 重跑（`result.json.analysis_csv` 应为明细文件名、`stats.json.stats.groups` 应非空）。

## 边界（不做什么）

- 不做因果推断、不做机器学习建模/预测、不做生存分析/时间序列/贝叶斯；只做描述统计 + 相关 + 分组检验（含 Holm）+ OLS + 你的 SQL。
- 不自动 join 多表（主分析默认用行数最多的表，或用 `--analysis-csv` 显式指定的行级明细表；跨表关系走 `--sql-file` 的查询）；图片/PDF/Word 输入不解析。
- 统计函数纯 Python 实现（t/F/χ² 的 p 值走正则化不完全 Beta/Gamma），与 scipy 可能有 1e-6 级差异；n 很小时（<3）不给 p 值。

## 依赖

Python 3 标准库（csv/json/sqlite3/math/re/hashlib/argparse/platform/shutil）；**不需要** numpy/pandas/scipy/matplotlib。

## 更多

`reference.md`（字段识别、规则细节、统计公式、新参数、`result.json` 字段、常见错误）｜`examples/`（合成案例的输入、报告、result、自查输出；本地试跑，**不是**官方定测）｜`SUBMISSION.md`
