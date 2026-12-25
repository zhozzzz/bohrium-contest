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
python3 "$SKILL_DIR/scripts/run_analysis.py" --input /input --out /app/output --work /app/work
python3 "$SKILL_DIR/scripts/check_output.py" --out /app/output --input /input
```

`/input` **只读**：不要修改 `/input/case.json` 或任何输入文件；所有临时文件（`task_plan.json`、`queries.json`、`answers.json`）写到 `/app/work/`，产物写 `/app/output/`。

## 1. 六步流程（照做）

1. **读题**：`/input/task.md`、`/input/case.json`（`questions` / `target` / `queries` / `output_contract`）、数据字典与 SQLite schema（`python3 -c "import sqlite3;print(sqlite3.connect('/input/x.db').execute(\"SELECT sql FROM sqlite_master WHERE type='table'\").fetchall())"` 或先跑一次底座看 `run_log.txt`）。把每题要用的目标列、分组列、表/连接键、检验方法写进 `/app/work/task_plan.json`：
   ```json
   {"questions": [{"question_id": "Q1", "question": "…", "target": "Compressive_Strength", "group_by": null,
     "needs_sql": true, "tables": ["mix_design", "strength_test"], "join_key": "mix_id",
     "method": "JOIN + Pearson + OLS", "assumptions_to_check": ["线性", "残差"]}]}
   ```
2. **跑底座**（自动识别；识别错了用窄参数覆盖）：
   ```bash
   python3 "$SKILL_DIR/scripts/run_analysis.py" --input /input --out /app/output --work /app/work \
       [--target 列名1,列名2] [--group-by 分组列名] [--no-charts]
   ```
3. **补 SQL**（有 SQLite 且题目要跨表/JOIN/分组汇总时）：写 `/app/work/queries.json`（`{"q1_join": "SELECT … JOIN … WHERE …"}`）后重跑同一条命令（脚本会自动读取 `<work>/queries.json`，也可 `--sql-file <路径>`）。每条结果写 `/app/output/query_results/<id>.csv`，行数/列名/前 8 行/数值列摘要进 `stats.json.queries` 与报告。
4. **逐题作答**：根据 `stats.json`、`query_results/*.csv`、`report.md` 写 `/app/work/answers.json`（每题一条，必须带具体数字与来源）：
   ```json
   [{"question_id": "Q1", "question": "原题", "answer": "明确结论句，含关键数字",
     "key_numbers": ["r=0.50", "slope=0.05"], "method": "JOIN + Pearson + OLS",
     "sources": ["query:q1_join", "stats.json.stats.correlations[0]"], "uncertainty": "…"}]
   ```
5. **带作答重跑**：`python3 "$SKILL_DIR/scripts/run_analysis.py" --input /input --out /app/output --work /app/work --answers /app/work/answers.json [--group-by …] [--sql-file …]`。报告第一章变成「逐题结论与依据」，`result.json.answers` 与 `summary` 也写入逐题答案。
6. **自查**：`python3 "$SKILL_DIR/scripts/check_output.py" --out /app/output --input /input` → 必须 `CHECK PASS`（答案为空、报告无逐题章、契约字段是说明文字、契约文件名不存在都会 FAIL）。

## 底座五段（`run_analysis.py` 落盘在 `/app/output`）

| 段 | 做什么 | 产物 |
|---|---|---|
| 1 导入 | 找 `case.json`（没有也继续）；读 csv/tsv/json/sqlite（自动分隔符、`NA/null/空/缺失` 识别、`1,95.0` 转数值）；执行 `case.json.queries` 与 `--sql-file`/`work/queries.json` 的 SQL | `run_log.txt`、`stats.json.queries`、`query_results/*.csv` |
| 2 画像 | 每列类型（numeric / categorical / text；**整数编码的 class/label/species/类别/分组 等列判 categorical**，也可 `--group-by` 强制）、缺失数/率、唯一值、均值/标准差/四分位/偏度 | `stats.json.profile_raw` |
| 3 清洗 | R1–R6 规则，每步记前后行/列数 | `rules.json`、`clean_rows.csv`、`stats.json.cleaning` |
| 4 统计 | 描述统计；相关（Pearson+Spearman）；分组比较（ANOVA F/p/η²、**Holm 校正 p**、Welch t、Kruskal-Wallis、组间 SD 比与方差齐性提示）；OLS（系数/标准误/t/p/R²/adj R²）；**缺失填补敏感性对照**（完整案例子集 vs 填补后） | `stats.json.stats`、`stats.json.sensitivity` |
| 5 图表+报告 | 按数据形态选图（SVG，原生 `<text>`，无位图）；`report.md`（逐题结论在最前 + 摘要/数据/清洗/统计含 4.5 假设检查/图表/局限/复现）；`result.json`（含 answers、合并 `output_contract`、契约指定文件名复制） | `charts/*.svg`、`report.md`、`result.json` |

## 清洗规则（R1–R6，固定顺序、全部可追溯）

| 规则 | 动作 | 说明 |
|---|---|---|
| R1_trim | 字符串去首尾空白 | 计数改动单元格 |
| R2_dedup | 完全重复行只留首条 | 记删除行数与前后行数 |
| R3_coerce | 数值列统一转浮点；缺失记号/带单位字符串→None | 记转换单元格数 |
| R5_missing | 整列为空 / 缺失率 >40% → 丢列；数值列中位数填补 + `flag_missing_<列>`；类别列众数填补 | 明细见 `stats.json.imputed` |
| R6_outlier | IQR 1.5 规则：`flag_outlier_<列>` 只标记**不删除** | 明细见 `stats.json.outliers` |

`flag_*` 列是质量标记，**不进回归**。

## 报告与 result.json 的硬规则

1. **先答题**：`report.md` 第一章是「## 逐题结论与依据」（每条：结论 + 关键数值 + 方法 + 来源定位 + 不确定），统计明细放后面作底座；没有 `answers.json` 时该章会明确写“未提供逐题作答”。
2. **数字同源**：报告数字由 `stats.json` 的值用同一个 `fmt()` 格式化填入；`check_output.py` 核对报告里能找到 stats 的关键数字（含 Holm p）。
3. **结论按证据强度写**：分组“显著”按 **Holm 校正后** 判断并同时列出原始 p 与 Holm p；原始显著但校正后不显著的单列一句“不作显著差异结论”；相关只报原始 p 并给检验个数与 Bonferroni 阈值；相关不说因果；回归写 R²/adj R²/n。
4. **假设检查写出来**：组间 SD 比 >2 → 优先 Welch / Kruskal-Wallis；|偏度|>1 提示强偏态；有缺失的列给“完整案例 vs 填补后”相关/系数对照，方向反转或 |Δr|>0.05、系数变化 >25% 写入 `uncertainty`。
5. **落盘状态诚实**：`status=success`（全流程跑完）或 `partial`（无数据/空表/读表失败/异常，已写中断前产物并在 `uncertainty` 说明）。
6. **契约字段**：`output_contract` dict 的每个 key / list 的每项都在 `result.json` 出现，按 key 名指到真实产物或 `answers`；认不出的置 `null` 并写入 `output_contract_notes` 与 `uncertainty`（**不写说明文字、不编数字**）；`required_files` 指定的自定义文件名由脚本复制真实产物到 `/app/output/<name>`。

## 出问题时的自查顺序

1. `check_output.py` FAIL → 看 `check_report.json.issues`：缺 `answers.json` → 第 4 步写好后 `--answers` 重跑；报告缺逐题章/`### Q1｜` → 同上；契约文件不存在 → 看 `output_contract.required_files` 是否在 `artifacts.required_files`；数字不同源 → 重跑，不手改报告。
2. 结论不对 → 看 `stats.json`：`targets_requested` 与 `stats.targets` 是否认对因变量（不对 `--target`）；`groups` 为空或 `group_by` 不对 → 整数编码类别列用 `--group-by class`；`queries` 里 SQL 失败的 `error` 直接看；回归“设计矩阵奇异”看 `dropped_collinear`。
3. 跨表问题 → 必须自己写 JOIN SQL 进 `queries.json`（脚本不自动 join）；SQLite schema 用 `sqlite_master` 查。

## 边界（不做什么）

- 不做因果推断、不做机器学习建模/预测、不做生存分析/时间序列/贝叶斯；只做描述统计 + 相关 + 分组检验（含 Holm）+ OLS + 你的 SQL。
- 不自动 join 多表（主分析用行数最多的表；跨表关系走 `--sql-file` 的查询）；图片/PDF/Word 输入不解析。
- 统计函数纯 Python 实现（t/F/χ² 的 p 值走正则化不完全 Beta/Gamma），与 scipy 可能有 1e-6 级差异；n 很小时（<3）不给 p 值。

## 依赖

Python 3 标准库（csv/json/sqlite3/math/re/hashlib/argparse）；**不需要** numpy/pandas/scipy/matplotlib。

## 更多

`reference.md`（字段识别、规则细节、统计公式、新参数、`result.json` 字段、常见错误）｜`examples/`（合成案例的输入、报告、result、自查输出；本地试跑，**不是**官方定测）｜`SUBMISSION.md`
