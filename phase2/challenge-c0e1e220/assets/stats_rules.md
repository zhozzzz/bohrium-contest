# 统计口径与判定规则（analysis.py / stat_check.py 使用）

## 1. 数据审计

| 项 | 规则 | 去处 |
|---|---|---|
| 缺失 | `group` 或 `value` 缺失（空/NA/N/A/NaN/null/none/-）即整行不用；计数 `n_dropped_missing` | 报告 §1、`stats_result.json` |
| 重复 | 全行各列完全相同的行计数 `duplicate_rows`；**不自动删除** | 报告 §1 + "需人工确认" |
| 异常值 | 组内 Tukey 规则：`< Q1 − 1.5·IQR` 或 `> Q3 + 1.5·IQR`；**保留**并列在 `descriptive.*.outliers` | 报告 §1、`stats_result.json` |

## 2. 描述统计（每组）

n、mean、sd（n−1 分母）、median、Q1/Q3（Type 7 线性插值）、IQR、min、max、skew（g1）。
样本量不足以算 sd（n<2）时 sd 为 `null`。

## 3. 假设检查

| 假设 | 方法 | 判定 | 备注 |
|---|---|---|---|
| 正态性 | D'Agostino–Pearson K²（Z1 来自偏度、Z2 来自峰度；K²=Z1²+Z2²，p=exp(−K²/2)） | p>α 视为未拒绝正态 | n<8 不评估，写 `normality_note` |
| 方差齐性 | Levene（中位数中心化，对 \|x−median\| 做单因素 ANOVA） | p>α 视为方差齐 | 也报 F、p |
| 配对差值正态（--pair） | 对差值做 D'Agostino–Pearson | p>α → 配对 t | 否则 Wilcoxon |

## 4. 检验、效应量、区间

| 设计 / 条件 | 检验 | 统计量 | 效应量 | 区间 |
|---|---|---|---|---|
| 2 组独立，正态+方差齐 | Student t | t, df=n1+n2−2 | Cohen's d、Hedges g（J=1−3/(4N−9) 校正） | 均值差 ± t_{α/2,df}·SE（合并方差） |
| 2 组独立，正态+方差不齐 | Welch t | t, Welch–Satterthwaite df | 同上 | 均值差 ± t_{α/2,df}·SE（Welch） |
| 2 组独立，非正态 | Mann–Whitney U | U（对第 1 组）、z（结校正+0.5 连续性） | r = z/√N | 均值差点估计（不给区间） |
| 3+ 组，正态+方差齐 | 单因素 ANOVA | F(df1=k−1, df2=N−k) | η²=SSB/SST，ω²（校正） | 两两：Welch t 95% CI |
| 3+ 组，否则 | Kruskal–Wallis | H（结校正）, df=k−1 | ε²=H/(N−1) | 两两：MWU |
| 2 组配对，差值正态 | 配对 t | t, df=n−1 | 差值均值 | 差值均值 ± t·SE |
| 2 组配对，差值非正态 | Wilcoxon 符号秩（正态近似） | z | — | — |

两两比较（3+ 组）：全部 C(k,2) 对，raw p 与 Holm–Bonferroni adjusted p 并列报告。

## 5. 措辞规范（报告 §4）

- 拒绝 H0 写"按 α=0.05 拒绝‘无差异’"；不拒绝写"不足以拒绝‘无差异’"。
- p 的解释：若总体无差异，观察到这么极端（或更极端）结果的概率；不是"差异为真的概率"。
- 显著 ≠ 重要：结论句必须同时给效应量与 95% CI；区间宽说明精度不够。
- 不做：功效分析、因果推断、多层/重复测量模型（若数据为重复测量需 `--pair` 或另做）。
