# 统计分析与结果解读（假设检查 + 可复核版）· 提交说明

包内文件（全 UTF-8 文本）：`SKILL.md`、`SUBMISSION.md`、`scripts/`（`analysis.py`、`stat_check.py`、`statfuncs.py`、`dataio.py`、`run_all.py`）、
`assets/stats_rules.md`、`examples/`（示例结果、示例报告、示例复核、对照表、README）。

---

## 1. 好任务

**真实问题**：科研数据分析里，"算出数"很快，难的是数字之外——缺失值被当 0 或整行删掉却不说、异常值直接进均值、
重复记录让样本量凭空变大、三组塞进两样本 t 检验、不查正态性/方差齐性就套参数方法、只报 p 不报效应量与区间、
p=0.04 被写成"证明有效"、多重比较不校正、换台机器就跑不起来、数据库字段单位与类型没人交代。

**为什么值得做**：这些失误不改变数字，但改变结论。把"审计 → 假设 → 选检验 → 效应量/区间 → 措辞 → 复核"
做成有固定输入输出的流水线，并且让复核只依赖原始数据重算，才能让统计结论真正进得了科研流程。

## 2. 好作品

**是什么**：一个 Skill（`SKILL.md`）＋ 5 个脚本，纯标准库实现（不需要 scipy）：

| 脚本 | 职责 |
|---|---|
| `dataio.py` | 读 CSV/TSV/SQLite（分隔符嗅探、utf-8-sig、数值清洗含 `%`/逗号） |
| `statfuncs.py` | **纯标准库分布函数**：`betai`（Lentz 连分式）、t cdf/sf/ppf、F cdf/sf、χ² cdf/sf（正则化不完全 γ）、`norm_sf2/ppf` |
| `analysis.py` | 审计（缺失成对剔除并计数 / 重复行计数不删 / 组内 Tukey 1.5×IQR 异常值保留）→ 描述统计（n/mean/sd/median/Q1/Q3/IQR/min/max/skew）→ 假设（每组 D'Agostino–Pearson K²；Levene 中位数中心化；配对差值正态）→ 检验选择 → 效应量 + 95% CI + Holm → `stats_result.json` + `stats_report.md` |
| `stat_check.py` | 独立复核 C1–C8（只读原始数据与产出，不看过程） |
| `run_all.py` | 一条命令串完并写 `result.json` |

**检验选择规则**（详见 `assets/stats_rules.md`）

| 设计 / 条件 | 检验 | 效应量 | 区间 |
|---|---|---|---|
| 2 组独立，正态 + 方差齐 | Student t | Hedges g（+ Cohen's d） | 均值差 95% CI |
| 2 组独立，正态 + 方差不齐 | Welch t（Welch–Satterthwaite df） | 同上 | Welch SE 的 95% CI |
| 2 组独立，非正态 | Mann–Whitney U（结校正 + 连续性校正） | r = z/√N | 均值差点估计 |
| 3+ 组，正态 + 方差齐 | 单因素 ANOVA | η²、ω² | 两两 Welch t 95% CI |
| 3+ 组，否则 | Kruskal–Wallis（结校正） | ε² = H/(N−1) | 两两 MWU |
| 2 组配对（`--pair`） | 差值正态 → 配对 t；否则 Wilcoxon 符号秩 | 差值均值 | 均值差 95% CI |

**用法**

```bash
python scripts/run_all.py --data /input/data.csv --group <分组列> --value <数值列> \
    [--pair <配对列>] [--alpha 0.05] [--question "..."] --out /app/output --work /app/work \
    [--table T] [--case /input/case.json]
```

**产物**：`stats_result.json`（审计/描述/假设/检验/效应量/两两比较/caveats）、`stats_report.md`
（§1 审计 → §2 假设 → §3 检验与效应量 → §4 可引用结论 + 怎么读 → §5 未做/局限 → §6 需人工确认）、
`stat_check.json`、`result.json`（case_id / status / artifacts / selfcheck / uncertainty / change_log，并镜像 `output_contract`）。

**适用**：两组/多组独立比较、配对比较、描述统计与数据质量审计。
**不适用**：实验设计与样本量估算、功效分析、生存分析/混合模型、因果推断；不做论文写作。

## 3. 好效果

**本地试跑（三份合成数据，覆盖三条分支）**

| 数据与设计 | 假设结果 | 走到的检验 | 输出 | 复核 |
|---|---|---|---|---|
| `demo_data.csv`：3 组 × 12，2 缺失、2 行重复 | 正态 p=0.911/0.255/0.683；Levene F=3.186, p=0.055 | 单因素 ANOVA | F=354.3, df=(2,31), p=4.43e-22；η²=0.958、ω²=0.954；Holm 校正后两两 p=3.49e-8 / 3.94e-15 / 7.97e-12，各带 95% CI | `stat_check` PASS（groups_checked=3） |
| `test_skew.csv`：2 组 × 14，指数分布（强偏态） | 正态性被拒 | Mann–Whitney U | p=1.64e-4，r 由 z/√N 给出 | PASS |
| `test_paired.csv`：15 对，干预前后 | 差值正态 | 配对 t | p=1.25e-8，差值均值 + 95% CI | PASS |

**复核项（`stat_check.py`，8 项，只从原始数据重算）**：C1 每组 n/mean/sd 回算（rel 1e-6）｜C2 检验与假设一致｜
C3 p∈[0,1] 且无 NaN｜C4 CI 含点估计｜C5 报告含"缺失/异常值/重复/假设/效应量/置信区间"｜C6 报告里的缺失与重复数字一致｜
C7 显著性判定 == (p<α)｜C8 由（统计量, df）重算 p 与报告一致（t / F / H / z）。

**与"默认做法"的逐项对照**（`examples/example_comparison.md`）：默认路径在题面点名的 9 类失误上多有踩中
（缺失不计数、三组两两 t 不校正、只有 p、无效应量、措辞过度、依赖 scipy 版本）；本 Skill 的产物逐项对上，
并以示例数据给出具体数字（例：直接三对 Student t 得 p=1.13e-9 / 2.18e-18 / 3.17e-12，无全局检验也无校正；
本 Skill 给单次 ANOVA p=4.4e-22 + η²=0.958 + Holm 校正两两比较与 95% CI）。

（说明：以上为本地合成数据的试跑，非平台固定案例结果；合成数据已在 `examples/README.md` 标注。）
