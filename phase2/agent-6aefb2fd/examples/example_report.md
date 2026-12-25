# 数据分析报告：synth-concrete-001

**任务**：混凝土抗压强度数据分析（合成示例）

**题目要求/问题**
1. 哪些因素与 28 天强度相关？强度主要受什么影响？
2. 不同 region 的强度差异是否显著？
3. 清洗规则做了什么，丢了多少行/列？
4. 从数据库 batches 表统计各 mix_code 的试块数量。

## 逐题结论与依据

### Q1｜哪些因素与 28 天强度相关？强度主要受什么影响？

- **结论**：最强线性相关是 cement 与 strength（Pearson r=0.3995，p=1.006498052024186e-06，n=140）；OLS 因变量 strength，R²=0.244（adj R²=0.2099），n=140，|t| 最大的自变量见回归表。
- **关键数值**：r=0.39954641830355087；R2=0.24403818287981993
- **方法**：Pearson/Spearman + OLS（stats.json）
- **来源**：stats.json.stats.correlations[0]；stats.json.stats.regression
- **不确定/局限**：相关不等于因果

### Q2｜不同 region 的强度差异是否显著？

- **结论**：按 region 分组：ANOVA F=3.346880813941244，p=0.021077612813766133，Holm 校正 p=0.14754328969636293（校正后不显著）；η²=0.06875238477414593，方差大致齐（组间 SD 比 1.52）。
- **关键数值**：anova_p=0.021077612813766133；holm_p=0.14754328969636293
- **方法**：ANOVA + Holm + Kruskal-Wallis + Welch
- **来源**：stats.json.stats.groups[0]
- **不确定/局限**：组间方差比 1.5208365858963717

### Q3｜清洗规则做了什么，丢了多少行/列？

- **结论**：规则：R1_trim、R2_dedup、R3_coerce、R5_missing、R6_outlier；丢弃 1 列；清洗前后行数 142 → 140。
- **关键数值**：rows_raw=142；rows_clean=140
- **方法**：R1–R6 规则化清洗
- **来源**：rules.json；stats.json.cleaning
- **不确定/局限**：填补敏感性见 4.5

### Q4｜从数据库 batches 表统计各 mix_code 的试块数量。

- **结论**：batch 查询返回 7 行（前几行：[{'mix_code': 'M00', 'n': 15}, {'mix_code': 'M01', 'n': 18}, {'mix_code': 'M02', 'n': 18}]）；另一条演示用坏查询如实记为失败。
- **关键数值**：query_rows=7
- **方法**：case.json.queries 里的 SQL（sqlite）
- **来源**：query:mix_counts；stats.json.queries
- **不确定/局限**：bad_query 故意取不存在列，已在 uncertainty 记明

## 1. 摘要

- 最强线性相关：cement 与 strength，Pearson r=0.3995（p=1.006e-06，n=140），Spearman ρ=0.633。
- 另有 1 组比较原始 p<0.05 但经 Holm 校正后不显著（最小原始 p=0.02108，来自 age × region），不作“显著差异”结论。
- 回归（OLS）：因变量 strength，R²=0.244（adj R²=0.2099），n=140，整体 F=7.156（p=1.256e-06）；|t| 最大的自变量：cement(t=5.145)、slag(t=2.363)、water(t=-2.052)。
- 丢弃了 1 列：remark（整列为空）。
- 异常值（IQR 1.5 规则，仅标记未删除）：标记 3 个单元格，主要来自 strength(3)。
- 统计口径：分组检验同时报原始 p 与 Holm 校正 p（是否显著按校正后判断），相关检验报原始 p（共 28 个检验，Bonferroni 阈值 0.001786）；结论按证据强度理解。

## 2. 数据与字段

原始表：142 行 × 9 列；清洗后：140 行 × 12 列。

| 字段 | 类型 | 缺失 | 缺失率 | 唯一值 | 均值 | 标准差 | 最小 | 中位 | 最大 |
|---|---|---|---|---|---|---|---|---|---|
| id | numeric | 0 | 0 | 140 | 69.56 | 41.04 | 1 | 69.5 | 140 |
| cement | numeric | 1 | 0.007042 | 136 | 305.6 | 134 | 109.4 | 296.6 | 538.9 |
| slag | numeric | 20 | 0.1408 | 117 | 178.8 | 104.1 | 0.5 | 181.2 | 358 |
| flyash | numeric | 0 | 0 | 134 | 89.11 | 62.09 | 0.7 | 85.85 | 197 |
| water | numeric | 0 | 0 | 134 | 177.9 | 39.31 | 120.1 | 172 | 249.8 |
| age | numeric | 0 | 0 | 7 | 27.16 | 29.28 | 1 | 14 | 90 |
| region | categorical | 0 | 0 | 6 | NA | NA | NA | NA | NA |
| strength | numeric | 1 | 0.007042 | 117 | 13.11 | 19.15 | -25 | 12.1 | 180 |
| remark | categorical | 142 | 1 | 0 | NA | NA | NA | NA | NA |

### 数据库查询

| 查询 | SQL | 状态 | 行数 |
|---|---|---|---|
| mix_counts | `SELECT mix_code, SUM(cube_count) AS n FROM batches GROUP BY mix_code ORDER BY mi` | ok | 7 |
| bad_query | `SELECT no_such_col FROM batches` | 失败 | 0 |

- 查询 `bad_query` 失败：OperationalError: no such column: no_such_col

## 3. 清洗规则与影响（每一步都留痕）

| 规则 | 动作 | 影响 |
|---|---|---|
| R1_trim | 字符串去首尾空白 | 改动 4 个单元格 |
| R2_dedup | 完全重复行只保留首条 | 删除 2 行（142 → 140） |
| R3_coerce | 数值列统一为浮点；缺失记号（NA/null/空/缺失）→ None | 转换 958 个单元格 |
| R5_missing | >40% 缺失丢列；数值列中位数填补并加 0/1 标记列；类别列众数填补 | 列 9 → 8；填补/丢列明细见 stats.json |
| R6_outlier | IQR(1.5) 只标记不删除（flag_outlier_* 列） | 标记 3 个单元格 |

缺失处理明细：
- `cement`：median_impute（缺失 1 个，占 0.007143；填补值 296.6）
- `slag`：median_impute（缺失 20 个，占 0.1429；填补值 181.2）
- `strength`：median_impute（缺失 1 个，占 0.007143；填补值 12.4）

## 4. 统计分析

### 4.1 描述统计（清洗后）

| 变量 | n | 均值 | 标准差 | 最小 | Q1 | 中位 | Q3 | 最大 | 偏度 |
|---|---|---|---|---|---|---|---|---|---|
| id | 140 | 70.5 | 40.56 | 1 | 35.75 | 70.5 | 105.2 | 140 | 0 |
| cement | 140 | 305.8 | 134.4 | 109.4 | 192.4 | 296.6 | 435.1 | 538.9 | 0.2196 |
| slag | 140 | 178.8 | 97.05 | 0.5 | 113.3 | 181.2 | 253.3 | 358 | 0.01662 |
| flyash | 140 | 88.96 | 61.69 | 0.7 | 29.3 | 85.85 | 143.4 | 197 | 0.1901 |
| water | 140 | 177.9 | 39.57 | 120.1 | 144.9 | 172 | 210.8 | 249.8 | 0.347 |
| age | 140 | 27.48 | 29.36 | 1 | 3 | 14 | 56 | 90 | 1.025 |
| strength | 140 | 13.13 | 19.22 | -25 | 2.85 | 12.4 | 20.57 | 180 | 4.595 |

### 4.2 相关（按 |Pearson r| 降序，前 12 对）

| 变量对 | Pearson r | p | Spearman ρ | n |
|---|---|---|---|---|
| cement ~ strength | 0.3995 | 1.006e-06 | 0.633 | 140 |
| slag ~ flyash | -0.1909 | 0.0239 | -0.2205 | 140 |
| slag ~ strength | 0.1747 | 0.03892 | 0.3418 | 140 |
| age ~ strength | 0.1456 | 0.08598 | 0.2917 | 140 |
| water ~ strength | -0.1443 | 0.089 | -0.3383 | 140 |
| id ~ age | 0.135 | 0.1116 | 0.1143 | 140 |
| id ~ water | -0.1349 | 0.112 | -0.15 | 140 |
| slag ~ water | -0.1205 | 0.156 | -0.1063 | 140 |
| id ~ cement | -0.1079 | 0.2044 | -0.1104 | 140 |
| cement ~ age | 0.1049 | 0.2175 | 0.1132 | 140 |
| id ~ slag | -0.1009 | 0.2355 | -0.1093 | 140 |
| id ~ strength | -0.09199 | 0.2797 | -0.0125 | 140 |

### 4.3 分组比较（ANOVA / Welch t / Kruskal-Wallis，按 p 升序，前 12 组）

| 因变量 | 分组变量 | 组数 | ANOVA F | p | Holm p | 校正后显著 | η² | Welch p | Kruskal p | 各组均值 |
|---|---|---|---|---|---|---|---|---|---|---|
| age | region | 4 | 3.347 | 0.02108 | 0.1475 | 否 | 0.06875 | NA | 0.07257 | east=27.97(n=33); north=22.15(n=34); south=39.32(n=37); west=19.89(n=36) |
| cement | region | 4 | 1.209 | 0.3089 | 1 | 否 | 0.02598 | NA | 0.3311 | east=313.5(n=33); north=268(n=34); south=318.8(n=37); west=321.1(n=36) |
| id | region | 4 | 0.8525 | 0.4676 | 1 | 否 | 0.01846 | NA | 0.4635 | east=77.7(n=33); north=62(n=34); south=71.7(n=37); west=70.69(n=36) |
| strength | region | 4 | 0.7939 | 0.4993 | 1 | 否 | 0.01721 | NA | 0.3762 | east=15.47(n=33); north=15.68(n=34); south=12.12(n=37); west=9.617(n=36) |
| flyash | region | 4 | 0.6656 | 0.5746 | 1 | 否 | 0.01447 | NA | 0.6691 | east=82.62(n=33); north=82.36(n=34); south=89.39(n=37); west=100.6(n=36) |
| water | region | 4 | 0.3613 | 0.7811 | 1 | 否 | 0.007906 | NA | 0.7045 | east=175.4(n=33); north=173.8(n=34); south=182.9(n=37); west=178.9(n=36) |
| slag | region | 4 | 0.3518 | 0.7879 | 1 | 否 | 0.0077 | NA | 0.7635 | east=170.3(n=33); north=181.5(n=34); south=171.9(n=37); west=191.3(n=36) |

注：`Holm p` 为同一族分组检验的 Holm–Bonferroni 校正值；是否“显著”按校正后判断。原始 p 与校正 p 同时列出，便于复核。

### 4.4 多元线性回归（OLS）：strength ~ id + cement + slag + flyash + water + age

n=140；R²=0.244；adj R²=0.2099；F=7.156（p=1.256e-06）；残差标准差=17.08。

| 项 | 系数 | 标准误 | t | p |
|---|---|---|---|---|
| intercept | 0.06224 | 9.584 | 0.006494 | 0.9948 |
| id | -0.0309 | 0.03703 | -0.8345 | 0.4055 |
| cement | 0.05631 | 0.01094 | 5.145 | 9.358e-07 |
| slag | 0.03653 | 0.01546 | 2.363 | 0.01956 |
| flyash | 0.0347 | 0.02404 | 1.443 | 0.1513 |
| water | -0.07673 | 0.0374 | -2.052 | 0.04216 |
| age | 0.07482 | 0.05047 | 1.482 | 0.1406 |

### 4.5 统计假设检查与缺失填补敏感性

**方差齐性粗检（组间标准差最大/最小比）**：

- age × region：SD 比 1.521 → 方差大致齐（组间 SD 比 1.52）
- cement × region：SD 比 1.242 → 方差大致齐（组间 SD 比 1.24）
- id × region：SD 比 1.139 → 方差大致齐（组间 SD 比 1.14）
- strength × region：SD 比 2.592 → 方差不齐（组间 SD 比 2.59 > 2 → 参考 Welch / Kruskal-Wallis p）
- flyash × region：SD 比 1.229 → 方差大致齐（组间 SD 比 1.23）
- water × region：SD 比 1.162 → 方差大致齐（组间 SD 比 1.16）
- slag × region：SD 比 1.152 → 方差大致齐（组间 SD 比 1.15）

**选择逻辑**：k=2 时同时给 ANOVA 与 Welch t（方差不齐看 Welch）；k>2 且 SD 比 >2 时以 Kruskal-Wallis 与 Welch 方向为准；各组样本量均 ≥10 时 ANOVA 对偏态较稳健，小样本/强偏态优先看 Kruskal-Wallis p。偏度见 4.1 表（|偏度|>1 视为强偏态）。

**缺失填补敏感性（未填补完整案例子集 vs 中位数填补后）**：完整案例 n=121 / 原始 n=142；含缺失的数值列：cement、slag、strength。

| 变量对 | r（填补后） | r（完整案例） | n（完整案例） |
|---|---|---|---|
| cement ~ strength | 0.3995 | 0.3407 | 121 |
| slag ~ flyash | -0.1909 | -0.2036 | 121 |
| slag ~ strength | 0.1747 | 0.192 | 121 |
| age ~ strength | 0.1456 | 0.1047 | 121 |
| water ~ strength | -0.1443 | -0.0543 | 121 |
| id ~ age | 0.135 | 0.142 | 121 |
| id ~ water | -0.1349 | -0.1875 | 121 |
| slag ~ water | -0.1205 | -0.1314 | 121 |

回归系数对照（因变量 strength；R² 填补后 0.244 vs 完整案例 0.1885；n 140 vs 121）：

| 项 | 系数（填补后） | 系数（完整案例） |
|---|---|---|
| intercept | 0.06224 | -1.642 |
| id | -0.0309 | -0.03248 |
| cement | 0.05631 | 0.0496 |
| slag | 0.03653 | 0.03866 |
| flyash | 0.0347 | 0.03773 |
| water | -0.07673 | -0.04446 |
| age | 0.07482 | 0.0487 |

**敏感性提示（≥1 处口径改变，已写入 uncertainty）**：
- 相关 cement~strength：填补后 r=0.3995（n=140） vs 完整案例 r=0.3407（n=121）
- 相关 water~strength：填补后 r=-0.1443（n=140） vs 完整案例 r=-0.0543（n=121）
- 相关 id~water：填补后 r=-0.1349（n=140） vs 完整案例 r=-0.1875（n=121）
- 回归系数 intercept：填补后 0.06224 vs 完整案例 -1.642（n 140 → 121）
- 回归系数 water：填补后 -0.07673 vs 完整案例 -0.04446（n 140 → 121）
- 回归系数 age：填补后 0.07482 vs 完整案例 0.0487（n 140 → 121）

## 5. 图表（为什么选这种图）

| 图 | 文件 | 选图理由 |
|---|---|---|
| 分布：strength | `charts/01_hist_strength.svg` | 连续变量看分布形状/偏度/多峰，直方图最直接 |
| strength 按 region 分组 | `charts/02_box_strength_by_region.svg` | 组间比较：箱线图同时给出中位数、离散度与离群点 |
| 类别频数：region | `charts/03_bar_region.svg` | 类别变量看各水平样本量是否均衡（条形图） |
| 相关热力图 | `charts/04_corr_heatmap.svg` | 多变量相关结构一眼看全（热力图），再对最强的一对画散点 |
| 散点：strength ~ cement | `charts/05_scatter.svg` | 最强相关对看线性/非线性与异常点（散点图） |

## 6. 局限与不确定性

- 缺失值处理：数值列中位数填补并加 flag_missing_* 标记列（会低估方差），类别列众数填补；缺失 >40% 的列整列丢弃。填补敏感性对照见报告 4.5 与 stats.json 的 sensitivity。
- 异常值按 IQR 1.5 规则只标记（flag_outlier_*）不删除；是否剔除由分析者决定。
- 分组检验同时给原始 p 与 Holm–Bonferroni 校正 p（是否显著按校正后判断）；相关检验只报原始 p（未做多重比较校正）；相关不等于因果。
- 回归为 OLS（因变量 = strength，自动挑选或 case 指定），未做共线性诊断/残差正态检验；系数解释需谨慎。
- 有 1 条 SQL 查询失败：bad_query（详见 stats.json 的 queries）
- 检测到 2 张表，主分析用行数最多的 data.csv；跨表关系请用 --sql-file 写 JOIN 查询（结果在 query_results/ 与 stats.json.queries）。
- 缺失填补敏感性：完整案例 vs 填补后有 6 处口径变化 → 相关 cement~strength：填补后 r=0.3995（n=140） vs 完整案例 r=0.3407（n=121）；相关 water~strength：填补后 r=-0.1443（n=140） vs 完整案例 r=-0.0543（n=121）；相关 id~water：填补后 r=-0.1349（n=140） vs 完整案例 r=-0.1875（n=121）

## 7. 复现

- 本次实际运行命令（绝对路径，可在任意工作目录重跑）：`python3 C:\Users\zhaozhao\.bohrium\desktop\prod\sessions\978c53f8-8fe8-4aff-b701-12d4de3a7c03\bohrium\contest-p2-20261214\work\agent-6aefb2fd\submission\scripts\run_analysis.py --input C:\Users\zhaozhao\.bohrium\desktop\prod\sessions\978c53f8-8fe8-4aff-b701-12d4de3a7c03\bohrium\contest-p2-20261214\work\agent-6aefb2fd\work\case_synth --out C:\Users\zhaozhao\.bohrium\desktop\prod\sessions\978c53f8-8fe8-4aff-b701-12d4de3a7c03\bohrium\contest-p2-20261214\work\agent-6aefb2fd\work\out_synth --work C:\Users\zhaozhao\.bohrium\desktop\prod\sessions\978c53f8-8fe8-4aff-b701-12d4de3a7c03\bohrium\contest-p2-20261214\work\agent-6aefb2fd\work\run_synth --answers C:\Users\zhaozhao\.bohrium\desktop\prod\sessions\978c53f8-8fe8-4aff-b701-12d4de3a7c03\bohrium\contest-p2-20261214\work\agent-6aefb2fd\work\run_synth\answers.json`
- 默认命令（Skill 装在 `/skills/<skill-name>` 时）：`SKILL_DIR=$(dirname $(find /skills -name run_analysis.py 2>/dev/null | head -1))/..; python3 "$SKILL_DIR/scripts/run_analysis.py" --input /input --out /app/output --work /app/work`；规则固定、无随机数。
- 中间产物：`stats.json`（全部统计数字）、`clean_rows.csv`（清洗后数据 + 标记列）、`rules.json`（规则表）。
- 输入 `data.csv`（sha256 前 16 位 `fca9a68b89617a0f`，142 行 9 列）。
- 依赖：Python 3 标准库；图表为 SVG（原生 `<text>` + 矢量图元，可编辑）。

> 本报告数字由 `stats.json` 同源生成；`check_output.py` 会逐项核对报告数字与产物。
