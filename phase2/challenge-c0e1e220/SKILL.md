---
name: assumption-checked-stat-analysis
description: 对科研数据表做可复核的统计分析与结果解读：数据审计（缺失/重复/异常值）→ 描述统计（n/mean/sd/median/IQR）→ 假设检查（D'Agostino K² 正态性、Levene 方差齐性）→ 按设计自动选检验（Student/Welch t、Mann–Whitney U、单因素 ANOVA、Kruskal–Wallis、配对 t/Wilcoxon）→ 效应量（Hedges g / eta² / epsilon² / r）+ 95% 置信区间 + Holm 多重比较校正 → 可引用结论与局限 → 独立复核（回算描述统计、p 值自洽、假设与检验一致）→ result.json。适用于"统计分析与结果解读 / 两组或多组比较 / 假设检验与效应量"类任务。
---

# 统计分析与结果解读（假设检查 + 可复核版）

把一份含分组的数据表变成**能写进报告的统计结论**：数字可回算、检验选择与假设一致、报效应量与区间、说清不能说什么。

纪律：**先审计再检验；检验由假设与设计决定（不是凑显著性）；报告必须同时给 p、效应量、区间与局限。**

## 0. 适用与不适用

- 适用：分组比较（2 组 t / Mann–Whitney；3+ 组 ANOVA / Kruskal–Wallis + 两两比较）、配对比较（配对 t / Wilcoxon）、描述统计与数据质量审计（缺失、重复、异常值）。
- 不适用：实验设计、样本量/功效估算、论文写作、因果推断、生存分析/混合模型。
- 运行时：`/input/case.json`、`/input/task.md`、`/input/` 下数据（csv/tsv/sqlite）；工作 `/app/work`；产物 `/app/output`。

## 1. 硬规则

1. **不造数、不改数**：所有统计量从原始数据现算；不静默删除缺失行、不静默去重、不静默剔除异常值——都要计数并写进报告与 `stats_result.json`。
2. **先审计再检验**：缺失（多少行被剔）、重复行（多少、是否删除由数据所有者定）、异常值（Tukey 1.5×IQR 规则，计数并保留）。
3. **假设先行**：正态性（每组 D'Agostino–Pearson K²，n≥8）与方差齐性（Levene，中位数中心化）必须报，并据此选检验。
4. **效应量与区间**：2 组给 Hedges g（+ Cohen's d）与均值差 95% CI；ANOVA 给 η²；KW 给 ε²；MWU 给 r；配对给均值差 CI。
5. **多重比较校正**：3+ 组的两两比较用 Holm 校正，报告 raw 与 adjusted 两列。
6. **措辞规范**：写"按 α=0.05 拒绝/不足以拒绝无差异"，不写"证明有效"；p 值解释成"若总体无差异，观测到这么极端结果的概率"。
7. **不写做不到的**：不做功效分析、不做因果推断；报告末尾列出"未做/局限"与"需人工确认"。

## 2. 流程

脚本在 `$SKILL/scripts/`（运行时通常 `/skills/weekly-skill/scripts/`）：

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name analysis.py
```

### 一条命令版（推荐）

```bash
python $SKILL/scripts/run_all.py --data /input/<data>.csv --group <分组列> --value <数值列> \
    [--pair <配对列>] [--alpha 0.05] [--question "要回答的问题"] \
    --out /app/output --work /app/work [--table T] [--case /input/case.json]
```

依次：`analysis.py`（审计→描述→假设→检验→效应量→CI→报告）→ `stat_check.py`（独立复核）→ 写 `result.json`。

### 分步版（需要换检验/看中间结果时）

```bash
python $SKILL/scripts/analysis.py --data /input/<data>.csv --group 处理组 --value 细胞活力(%) \
    --out /app/work --alpha 0.05 --question "处理组是否改变细胞活力"
python $SKILL/scripts/stat_check.py --data /input/<data>.csv --result /app/work/stats_result.json \
    --report /app/work/stats_report.md --out /app/work/stat_check.json
```

## 3. 检验选择（写进 `analysis.py` 的规则；也见 `assets/stats_rules.md`）

| 设计 | 条件 | 检验 | 效应量 / 区间 |
|---|---|---|---|
| 2 组独立 | 两组正态（p>α）且 Levene p>α | Student t | Hedges g（+ Cohen's d）、均值差 95% CI |
| 2 组独立 | 两组正态但方差不齐 | Welch t | 同上 |
| 2 组独立 | 任一非正态 | Mann–Whitney U（正态近似 + 结校正 + 连续性校正） | r = z/√N；均值差给点估计 |
| 3+ 组 | 全正态且方差齐 | 单因素 ANOVA | η²（+ ω²）；两两 Welch t + Holm |
| 3+ 组 | 否则 | Kruskal–Wallis（结校正） | ε² = H/(N−1)；两两 MWU + Holm |
| 2 组配对（--pair） | 差值正态 | 配对 t | 差值均值 + 95% CI |
| 2 组配对 | 差值非正态 | Wilcoxon 符号秩（正态近似） |  |

**前提**：每组 n≥2；n<8 时正态性不评估并在 `assumptions.normality_note` 与报告中写明。

## 4. 复核（`stat_check.py`，独立于 analysis 只看数字）

| code | 查什么 | 判据 |
|---|---|---|
| C1 | 描述统计回算 | 从原始数据重算每组 n/mean/sd 与 `stats_result.descriptive` 逐组比对（rel 1e-6） |
| C2 | 检验与假设一致 | student_t↔正态&方差齐；welch_t↔正态&方差不齐；MWU↔非正态；ANOVA↔正态&方差齐；KW↔非正态或方差不齐 |
| C3 | p 合法 | 0≤p≤1；关键数值非 NaN/Inf |
| C4 | 区间包含点估计 | CI 必须包含 diff |
| C5 | 报告要素 | 必须出现：缺失、异常值、重复、假设、效应量、置信区间 |
| C6 | 报告数字一致 | `n_dropped_missing` / `duplicate_rows` 的数值要在报告里出现 |
| C7 | 显著性判定一致 | `significant_at_alpha == (p < α)` |
| C8 | 统计量自洽 | 由 (统计量, df) 重算 p 与报告 p 一致（t / F / H / z） |

## 5. 异常处理（写进 `uncertainty` 再继续）

| 情况 | 处置 |
|---|---|
| 某组 n<8 | 不评估正态性，写入 `normality_note`；用 t 检验但报告提示"正态性未评估" |
| 某组 n=1 或组数<2 | `analysis.py` 报 `ANALYSIS_ERROR` 并写 `stats_result.json` → `status=partial` |
| 列名不对 | `COLUMN_NOT_FOUND` 并列出 `columns`（用 `data_profile` 的 `data_dictionary.md` 对列名） |
| 缺失值 | 成对剔除（group & value 有缺失即整行不用），计数 `n_dropped_missing`，报告写明 |
| 重复行 | 计数 `duplicate_rows`，**不自动删**；报告提示需数据所有者确认 |
| 异常值 | 组内 Tukey 1.5×IQR 识别、保留；列表在 `stats_result.descriptive.*.outliers`；建议做剔除/保留敏感性分析 |
| 数值列读不出数（含 `%`、逗号、单位） | `dataio.to_float` 会剥逗号；解析失败算缺失；若几乎整列失败 → 在 `uncertainty` 写"列类型异常，需人工确认" |
| SQLite 多表 | `--table T`；`dataio.load_table` 会列出所有表 |
| 需要配对但没给 `--pair` | 按独立样本处理；在报告"需人工确认"里提示"若为配对设计请传 --pair" |
| scipy 不存在 | 本 Skill 的 `statfuncs.py` 用纯标准库实现分布函数（t/F/χ²/betai），无需 scipy |
| 方差分析 p 下溢 | 用 `f_sf` 上尾公式（避免 `1-cdf` 的精度损失） |

## 6. 交付清单

`stats_result.json`（机器可读：审计、描述、假设、检验、效应量、两两比较、caveats）、`stats_report.md`（可引用结论 + 解释 + 局限 + 人工确认）、
`stat_check.json`（复核）、`result.json`（case_id / status / artifacts / selfcheck / uncertainty / change_log）。

## 7. 自查清单

- [ ] 报告里有缺失/重复/异常值的计数，且没有被静默删掉？
- [ ] 假设检查写了（每组正态性 p、Levene p），且检验选择与假设一致？
- [ ] 报了效应量与 95% CI？两两比较有 Holm 校正？
- [ ] 结论措辞没写"证明有效"、没说"p=0.04 就是大效应"？
- [ ] `stat_check.json` `ok=true`？`result.json` 有 case_id/status/uncertainty？
