# 统计分析报告（可复核）

**问题**：处理组是否改变细胞活力

**数据**：`demo_data.csv`；分组列 `处理组`；数值列 `细胞活力(%)`；α=0.05

## 1. 数据审计

- 总行数 36；用于分析 34；因缺失剔除 2 行（按 group+value 成对剔除）
- 全行重复 2 行（**未自动删除**，是否去重需数据所有者确认）
- 异常值：Tukey 1.5×IQR 规则在组内识别，**保留**（除异常值列表见 `stats_result.json`）

| group | n | mean | sd | median | Q1 | Q3 | IQR | min | max | #outliers |
|---|---|---|---|---|---|---|---|---|---|---|
| Control | 11 | 12.54 | 1.49 | 12.6 | 11.45 | 13.2 | 1.75 | 9.7 | 14.8 | 0 |
| Low | 11 | 23.62 | 3.121 | 23.5 | 20.95 | 26.6 | 5.65 | 19.4 | 27.7 | 0 |
| High | 12 | 41.86 | 3.046 | 42.1 | 39.33 | 43.28 | 3.95 | 38 | 47.9 | 0 |

## 2. 假设检查

- 正态性 Control（D'Agostino–Pearson K²，n=11）：p=0.911
- 正态性 Low（D'Agostino–Pearson K²，n=11）：p=0.255
- 正态性 High（D'Agostino–Pearson K²，n=12）：p=0.683
- 方差齐性（Levene，中位数中心化）：F=3.186, p=0.0552 → 方差齐

## 3. 检验选择与结果（含效应量与均值差的 95% 置信区间）

- 检验：`oneway_anova`（选择依据：2 组→正态且方差齐用 Student t，方差不齐用 Welch t，非正态用 Mann–Whitney U；3+ 组→ANOVA 或 Kruskal–Wallis）
- 结果：`{"test": "oneway_anova", "F": 354.311684679313, "df1": 2, "df2": 31, "p": 4.43038604064628e-22, "alpha": 0.05}`
- 效应量：`{"name": "eta_squared", "eta2": 0.9580867759399192, "omega2": 0.9540927259297209}`

### 两两比较（Holm 校正）

| a | b | 差 (b−a) | p_raw | p_Holm | 95%CI |
|---|---|---|---|---|---|
| Control | Low | 11.08 | 3.485e-08 | 3.485e-08 | [8.85, 13.31] |
| Control | High | 29.32 | 1.314e-15 | 3.942e-15 | [27.23, 31.41] |
| Low | High | 18.24 | 3.985e-12 | 7.97e-12 | [15.56, 20.92] |

## 4. 结论（可直接引用的表述）

> 3 组比较：oneway_anova 统计量 F=354.3，df=2，p=4.43e-22；效应量 {'name': 'eta_squared', 'eta2': 0.9580867759399192, 'omega2': 0.9540927259297209}；按 α=0.05 拒绝全局无差异

**怎么读**：p 值是“若总体无差异，观测到这么极端结果的概率”，不是“差异为真的概率”；显著不等于重要，需看效应量与 95% 置信区间（CI）的宽度；区间很宽说明样本量还不够。

## 5. 未做 / 局限

- outliers identified by Tukey 1.5*IQR rule and kept; see descriptive.*.outliers for counts/values
- missing values dropped pairwise (listwise on group & value) and counted: n_dropped_missing=2
- duplicate rows detected but NOT removed: duplicate_rows=2 (decide with the data owner)
- no multiple-comparison correction for the omnibus test; pairwise p-values use Holm adjustment
- effect sizes reported with the test they match (g/t, r for MWU, eta2/epsilon2 for omnibus)
- 未做多重比较的 omnibus 层面校正（仅两两比较做 Holm）
- 未做功效分析（power）；未做因果推断，结论仅限关联

## 6. 需人工确认

- 重复行是否删除、异常值是否剔除或做敏感性分析（剔除/不剔除各跑一遍）
- 数值列单位与量纲（列名 '细胞活力(%)'）；分组是否独立（若是配对/重复测量请传 --pair）
