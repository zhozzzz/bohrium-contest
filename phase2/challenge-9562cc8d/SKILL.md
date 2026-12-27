---
name: publication-figure-with-provenance
description: 从 /input 的 case.json/task.md 与真实数据表（CSV/TSV/无表头 .data/SQLite）自动做科研数据分析并出可发表多面板图：读取问题与字段（无需猜 --x/--y）→ 体检/列名与单位/无表头保护 → 选图与多面板 → 均值±SD、n、显著性检验与 Holm 校正、Pearson/Spearman、面板编号/图注 → 300dpi PNG + 矢量 PDF + result/report；figure_check 回算数值与统计量。适用于科研数据可视化、组间比较、相关、SQLite 多表查询与可复核出图。
---

# 科研数据可视化（v2：输入自适应 + 统计标注 + 可回算）

目标：**读题 → 自动取数与选图 → 出规范图 → 亲手看图核对 → 交付可复核结果**。  
图上的每个数、误差线、n、p 值与面板编号都要能回到源数据和计算；不许手改数字，不许只交一条命令的输出不看图。

## 0. 适用 / 输入

- 输入：`/input/case.json`、`/input/task.md`、数据文件（`.csv/.tsv/.txt/.data/.db/.sqlite`）。
- `case.json.questions`（或 task.md 的 Q1/Q2…）是选题依据；每题一个 panel（A/B/C…）。
- 用于：组间比较、相关/回归、分布、SQLite 多表查询、多面板科研图。
- 不用于：实验设计、因果推断、机器学习建模、图像后期美化。

## 1. 首选调用（Agent 先读题，再跑）

```bash
SKILL=/skills/weekly-skill
if [ ! -d "$SKILL/scripts" ]; then
  SKILL=$(find /skills -name run_all.py 2>/dev/null | head -1 | xargs -r dirname | xargs -r dirname)
fi
python3 "$SKILL/scripts/run_all.py" --input /input --out /app/output --work /app/work
```

`run_all` 会：发现数据文件 → `data_profile` → 读 case 问题/自动选列/选图 → `make_figure` → `figure_check` → `result.json` + `report.md` + `answers`。  
需要**显式覆盖**时仍可加 `--data 文件 --table T --x 列 --y 列 --hue 列 --question "..." --case case.json`。

## 2. Agent 必须走的闭环

1. **读题**：先看 `/input/case.json` 的 `questions`/`target`/`query`/`output_contract` 与 `task.md`。记录每题的比较对象、分组、响应与数据文件。
2. **跑底座**：执行上面的 `run_all`。看输出或 `work/profile.json`（表清单/选中理由/headerless/缺失/单位）与 `work/chart_plan.json`（每题选了哪些列、哪种图、用什么检验）。
3. **亲手核对 PNG/PDF**（不能只看“status=success”）：
   - 轴标目/单位是否对、刻度是否从 0 起（柱状图）、图例是否对应、面板编号 A/B 是否可读；
   - 误差线是否是 SD、n 是否标出、显著性括号/字母与 p 值是否和 `figure_meta.json` 一致；
   - 中文/符号是否乱码；图注能否独立读懂。
4. **有问题就改 `work/chart_plan.json` 再重跑**（`--plan` 可复用你改过的计划）：
   ```bash
   python3 "$SKILL/scripts/run_all.py" --input /input --out /app/output --work /app/work \
     --plan /app/work/chart_plan.json
   ```
   也可以只覆盖列：`--x/--y/--hue`；或改 case 不可变时，在计划里改 `chart/x/y/hue/title/method_hint`。重跑后再次看图。
5. **收尾**：`figure_check.json` 必须 `ok=true`；`result.json` 的 `status=success`、`answers`、`output_contract`、`required_files` 齐全；`report.md` 有逐题结论。  
   若看到 `status=partial`（包括保底铁闸写的 partial）：**不要直接交差**——先读 `result.json.uncertainty`/`stage_error` 与 `report.md` 的“建议下一步”，看 `profile.json` 的 dtype/unit/missing；按建议改 `--x/--y`、改 `chart_plan` 后用 `--plan` 重跑，或修正数据/字段；确实无法完成才保留 `partial`，不得编 p 值或伪造图。

## 3. 输入自适应规则

| 输入形态 | 行为 |
|---|---|
| 有表头 CSV/TSV | 自动识别分隔符与表头；保留原始列名/单位 |
| 无表头 `.data`/`.csv`（Iris/Wine 形态） | **首行作为数据保留**；列名取 `case.columns` → 同 stem `.names` → `col1..colk`；`profile.json` 标 `headerless=true` |
| SQLite 多表 | 列出所有表/行数/列；按 `case.query`/`sql`/`queries` 执行，或 `case.table`/`--table`，否则选最大主表；理由写进 `profile.json` |
| case 问题文本 | 从问题里的列名/中英文同义词匹配；显式 `x/y/hue/chart/method` 优先 |
| 多题/多比较 | 自动生成多面板（A/B/C，最多 6 个）；单题则单图 |
| 数据 `Age` 等低基数数值分组 | 题面要求“差异/比较”时按组比较，超过 8 类用 `barh` |

数值解析：`85.2%` 按 **85.2** 处理（单位 `%` 保留在轴/图注，不乘 100）；`NA`/`N/A`/`null`/空/`—` 等是缺失；数值列里无法转数值的纯文本按缺失记并写进 profile/uncertainty。选列失败/数据不可画时 `run_all` 会保底写 `result.json(status=partial, output_contract 原对象)` 与失败报告，而不是空 `output/` 退出。

## 4. 统计与标注（默认自动，case 指定优先）

- **2 组**：Welch t（n≥3）；n<3 或指定非参时 Mann-Whitney U。
- **≥3 组**：one-way ANOVA；方差比 >4 用 Welch ANOVA；n<3 或指定非参用 Kruskal-Wallis；组间显著后做两两比较并 **Holm 校正**。
- 2–4 组画显著性括号 + 星号/`ns` + 校正 p；>4 组用柱上紧凑字母（共享字母=Holm 后不显著）+ 全局 p；具体数值在 `figure_meta.json` 与图注。
- 相关：Pearson r/p + Spearman ρ/p；线性回归不自动代替相关。
- 图注必须含：检验方法、p/校正、每组 n、误差线定义（SD）、面板编号；n<3/不适用时写未做原因。  
- 不做未计算/编造的检验；case 指定的方法（如 `method_hint: kruskal`/`welch_anova`）会传出到计划并执行。

## 5. 硬规则与交付

1. **数源一致**：`figure_meta.json` 由源表现算；`figure_check.py` 的 F4/F10 从源数据重算 n/mean/sd、检验 p/相关并比对，不一致即 FAIL。
2. **不静默吃首行/不静默改缺失**：headerless 保留首行；缺失/重复/失败查询写 `profile`/`uncertainty`。
3. **图形规范**：分类 >8 用 `barh`、禁用饼图/3D；柱状图 y 轴从 0；误差线=SD；`n=` 标注；相关优先散点；热图色标 `vmin/vmax` 对齐源数据。
4. **配色/导出**：Okabe-Ito；前 4 色灰度亮度差 ≥0.03；300 dpi PNG + 矢量 PDF；画布 70–190 mm；最小字号 ≥7pt。
5. **面板与图注**：多个问题必须有 A/B/C 编号，图注能独立读懂；中文自动选 CJK 字体并检查 `missing_cjk_glyphs`；多面板用 constrained layout，`figure_check` F13 检查真实文字 bbox 是否互撞。
6. **交付**：`figure.png`、`figure.pdf`、`figure_caption.txt`、`figure_meta.json`、`figure_check.json`、`result.json`、`report.md`、`clean_rows.csv`；工作区 `profile.json`、`data_dictionary.md`、`chart_plan.json`。`result.json` 保留 `output_contract` 原对象并把已知键映射到真实路径，不再把说明串当文件。
7. **文件/依赖**：仅文本；运行时需要 `matplotlib`、`numpy`、`Pillow`（缺 matplotlib 时如实 partial，不假造图）。

## 6. 自查清单

- [ ] 我读了 `case.json` 的问题和 `task.md`，不是盲目跑默认？
- [ ] `profile.json` 的 headerless/表选择/缺失/重复/单位我看过？
- [ ] 我实际看了 PNG/PDF：面板编号、轴、图例、误差线、n、显著性、图注都对吗？
- [ ] `figure_check.json` `ok=true`？统计 p/相关能在 `figure_meta.json` 回算？
- [ ] `result.json` 的 `answers` 每题有数字、来源；`report.md` 有逐题结论；`output_contract` 路径真实？
- [ ] 无法确认的地方是否写进 `uncertainty`，而不是编造？

更多字段/参数/方法细节见 `reference.md`；图型规则见 `assets/chart_rules.md`，字号/画布预算见 `assets/style_budget.json`。
