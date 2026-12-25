---
name: data-analysis-flow
description: 把一批原始表（csv/tsv/json/sqlite）一条命令走完科研数据分析五段：导入识字段（含 SQL 查询）→ 画像（缺失/唯一值/分布）→ 规则化清洗（R1–R6 每步留痕：去空白、去重、数值规整、缺失中位数/众数填补或丢列、IQR 离群只标记）→ 统计（描述统计、Pearson/Spearman 相关、ANOVA/Welch t/Kruskal-Wallis 分组比较、OLS 多元回归）→ 纯 SVG 图表（直方图/箱线图/条形图/相关热力图/散点图）。产出 report.md（数字与 stats.json 同源）+ stats.json + clean_rows.csv + rules.json + run_log.txt + result.json（合并 case 的 output_contract 字段），并用 check_output.py 自查数字同源与图表契约。适用于 /input 下 case.json 给出数据与问题的多步骤数据分析任务。
---

# 多步骤科研数据分析（data-analysis-flow）

## 什么时候用

任务给了一批原始表格/数据库（`/input`：`case.json` + 数据文件），要求“清洗、统计、作图、写一份能放进组会/报告的说明”，并且可能带 `questions`、`target`、`output_contract`。
**不要只给结论和一张截图**：要保留每一步规则、原始→清洗的行列数变化、统计口径与可复算的中间产物。

## 一条命令（默认路径就是 harness 的路径）

```bash
python scripts/run_analysis.py                              # 默认 --input /input --out /app/output --work /app/work
python scripts/run_analysis.py --input <目录> --out <输出> --work <临时> [--target 列名] [--no-charts]
python scripts/check_output.py --out /app/output --input /input     # 自查：PASS / PARTIAL / FAIL
```

`run_analysis.py` 做五段并落盘（全部在 `<输出>` 下）：

| 段 | 做什么 | 产物 |
|---|---|---|
| 1 导入 | 找 `case.json`（没有也继续）；读 csv/tsv/json/sqlite（自动分隔符、`NA/null/空/缺失` 识别、把 `1,95.0` 这类字符串转数值）；执行 `case.json` 里的 `queries` SQL | `run_log.txt`、`stats.json.queries` |
| 2 画像 | 每列类型（numeric/categorical/text）、缺失数/率、唯一值、均值/标准差/四分位/偏度、类别 Top | `stats.json.profile_raw` |
| 3 清洗 | R1–R6 规则，每步记前后行/列数 | `rules.json`、`clean_rows.csv`、`stats.json.cleaning` |
| 4 统计 | 描述统计；相关（Pearson+Spearman，按 \|r\| 降序）；分组比较（每组变量的 ANOVA F/p/η²、Welch t、Kruskal-Wallis）；OLS 多元回归（系数/标准误/t/p/R²/adj R²） | `stats.json.stats` |
| 5 图表+报告 | 按数据形态选图（SVG，原生 `<text>`，无位图）；`report.md` 七节（摘要/数据与字段/清洗/统计/图表/局限/复现）；`result.json` 合并 `output_contract` | `charts/*.svg`、`report.md`、`result.json` |

## 清洗规则（R1–R6，固定顺序、全部可追溯）

| 规则 | 动作 | 说明 |
|---|---|---|
| R1_trim | 字符串去首尾空白 | 计数改动单元格 |
| R2_dedup | 完全重复行只留首条 | 记删除行数与前后行数 |
| R3_coerce | 数值列统一转浮点；缺失记号→None | 记转换单元格数 |
| R5_missing | 整列为空 / 缺失率 >40% → 丢列；数值列中位数填补 + `flag_missing_<列>`（有缺失才建列）；类别列众数填补 | 明细见 `stats.json.imputed` |
| R6_outlier | IQR 1.5 规则：`flag_outlier_<列>` 只标记**不删除** | 明细见 `stats.json.outliers` |

`flag_*` 列是质量标记，**不进回归**（只用于 `clean_rows.csv` 追溯）。

## 图的选型（报告里写明“为什么选这种图”）

| 数据形态 | 图 | 理由 |
|---|---|---|
| 连续变量（因变量/首个数值列） | 直方图 | 分布形状、偏度、多峰 |
| 连续变量 × 类别变量（≤12 水平） | 箱线图 | 中位数/离散度/离群点一眼比较 |
| 类别变量 | 条形图 | 样本量是否均衡 |
| ≥2 个数值变量 | 相关热力图 | 多变量相关结构 |
| 最强相关的一对 | 散点图 | 线性/非线性与异常点 |

图表是纯字符串生成的 SVG（`<rect>/<line>/<circle>/<polyline>` + `<text>`），不依赖 matplotlib；所有文字可编辑。

## 报告与 result.json 的硬规则

1. **数字同源**：报告里的数字全部由 `stats.json` 里的值用同一个 `fmt()` 格式化后填入；`check_output.py` 会核对“报告里找得到 stats 的关键数字”。
2. **结论按证据强度写**：p 值是未校正原始值，同时写出检验个数与 Bonferroni 阈值；相关不说因果；回归写 R²/adj R²/n，不写“证明”。
3. **落盘状态诚实**：`status=success`（全流程跑完）或 `partial`（无数据/空表/读表失败/异常，已写出中断前产物并在 `uncertainty` 写清原因）。
4. **不编造**：`uncertainty` 里写缺失填补、离群只标记、多重比较、未做共线性/残差诊断、SQL 失败、多表未 join 等。
5. **result.json 合并 `output_contract`**：dict 的每个 key 或 list 的每项都在结果里出现（按 key 名指到真实产物/结论，不编数字；没认出的写“见 report.md / stats.json”并列在 `output_contract_notes`）。

## 出问题时的自查顺序

1. `check_output.py` 报 FAIL → 看 `check_report.json` 的 `issues`：缺产物/章节 → 重跑；数字不同源 → 不要手改报告，改 `stats.json` 来源或重跑；缺 `output_contract` 字段 → 在 `case.json` 加或让 `_contract_value` 认领。
2. 报告结论不对 → 看 `stats.json`：`targets` 是否认对了因变量（不对就 `--target <列名>`）；`groups` 为空说明没有 2–12 水平的类别列；`regression.error` 写“设计矩阵奇异”说明有共线列（`dropped_collinear` 列出被剔除的）。
3. 图表为 0 张 → 没有数值列或 `--no-charts`；`charts/` 下文件名会写清变量名。

## 边界（不做什么）

- 不做因果推断、不做机器学习建模/预测、不做生存分析/时间序列/贝叶斯；只做描述统计 + 相关 + 分组检验 + OLS。
- 多表不自动 join（按主表分析，其余表只做画像与 SQL 查询）；图片/PDF/Word 输入不解析（只处理表格与 sqlite）。
- 统计函数用纯 Python 实现（t/F/χ² 的 p 值走正则化不完全 Beta/Gamma），与 scipy 可能有 1e-6 级差异；n 很小时（<3）不给 p 值。

## 依赖

Python 3 标准库（csv/json/sqlite3/math/statistics/hashlib/argparse）；**不需要** numpy/pandas/scipy/matplotlib（numpy 存在时也不用）。

## 更多

`reference.md`（字段识别、规则细节、统计公式、`result.json` 字段、常见错误）｜`examples/`（合成数据案例的输入、报告、result、自查输出；本地试跑，**不是**官方定测）｜`SUBMISSION.md`
