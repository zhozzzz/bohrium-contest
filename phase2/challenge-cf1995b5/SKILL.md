---
name: experiment-plan-architect
description: 把研究目标/案例材料变成可排期、可执行、可复核的实验方案：六类要素（假设与变量、对照组、设备材料、时间成本、参数范围、风险与异常）齐全，自动做排期关键路径、预算合计、参数允许域检查、候选方案比较排序；一条命令 run.py 产出 plan.json / plan.md / plan_check.json / plan_compare.json / result.json。适用于 case.json 里带候选方案（如 3 个版本）或需要从材料起草方案的实验设计任务。
---

# 实验方案生成与优化（experiment-plan-architect）

## 什么时候用

任务要求"给出实验方案/比较或优化几个候选方案/说明依据与风险"，输入在 `/input`（`case.json` + `task.md` 及材料），输出写 `/app/output`。
**不要复述目标、不要写"准备样品—设置对照—检测分析—统计分析"这种通用流程**；要写成能排期、能执行、能被同行复核的方案。

## 一条命令

```bash
python scripts/run.py                     # 默认 --input /input --out /app/output --work /app/work
# 或： python scripts/run.py --input /input --out /app/output --work /app/work [--plan /app/work/plan.json]
```

它做四件事：读 `case.json` 认约束（时间上限 / 预算上限 / 单价表 / 设备排期 / 参数允许域 / 候选方案）→ 有候选就**比较排序**（先可行、再比预算与关键路径），没有就用你写的 `/app/work/plan.json` → `check_plan.py` 复核（V1–V12）→ 渲染 `plan.md` 并写 `result.json`。
产物都在 `/app/output`：`plan.json`（最终方案）、`plan.md`（人读）、`plan_check.json`、`case_scan.json`、`result.json`；有候选时还有 `plan_compare.json/.md`。

## 两条路径

**A. case 里有候选方案**（`candidate_plans`/`plans`/`versions` 等）：直接跑 `run.py`；看 `plan_compare.md` 选出推荐方案（`plan.json`）。
若所有候选都有硬伤，在最终回答里**逐条列出冲突**（哪个方案、哪条规则、数字），并说明要改什么 —— 不要假装都可行。

**B. 没有候选，要你起草**：先读 `/input/case.json` 与 `/input/task.md`（以及材料里的设备手册/说明书/历史记录），按 `assets/plan_schema.json` 写 `/app/work/plan.json`，再跑 `run.py`。
`plan_check.json` 的 `errors` 必须清零后才算完成；`warnings` 能改就改（改不了就在文字里说明）。

## 方案里必须有的六类要素（check_plan 逐条查）

| 要素 | 要求 | 规则 |
|---|---|---|
| 假设与变量 | 每条假设有 `statement` + `falsified_if`；变量分 `independent`/`dependent`/`controlled`/`confounder`，每个有操作定义、测量方式、单位；假设挂到变量名上 | V1–V3, V10 |
| 对照组 | ≥2 个，且至少一个非空白（阳性/阴性/溶剂/剂量梯度）；每个写清排除什么混杂 | V4 |
| 设备材料 | 设备有型号/量程/可替代项；材料有规格/数量/单价；步骤引用设备 id | V5, V7 |
| 时间成本 | 每步 `duration_min` + `depends_on`；关键路径总时长 ≤ 时间上限；预算合计 = Σ qty×单价 ≤ 上限 | V5–V7 |
| 参数范围 | 每个参数 `range` + `setpoint` + `basis`；setpoint 在区间内，且在 case 给的离散允许域内 | V8 |
| 风险和异常 | ≥3 条失败模式，每条有观察信号、阈值、处置、替代路径、止损点 | V9 |
| 依据与确认 | 来源带定位（文件/页/段）；安全/伦理/设备排期/专家确认项单列；假设前提单列 | V11–V12 |

## 规则

1. **数字要自己算对**：排期 = `depends_on` 的最长路径（不是所有步骤时长相加）；预算 = Σ 数量×单价，单价取 case 的价目表。`run.py` 会算好，别手抄错。
2. **参数别越界**：case 给了离散允许域（如温度 20/25/37）就不能写 28；超区间要在 `plan.json` 改到允许值，并在文字里说明改了什么。
3. **约束冲突 ≠ 忽略**：时间/预算/排期超了，`plan_check` 报 V6/V7/V8；要么改参数/减步骤/并行化，要么在最终回答里明确写"该方案不可行，需要放宽 X 或压缩 Y"。
4. **依据要可查**：`sources` 写文件/手册/文献 + 定位；没有依据的数字写进 `assumptions`，别写成事实。
5. **不替代安全/伦理审查**：涉及生物安全、动物/人体伦理由、危化品、设备排期的写进 `confirmations`，不要写成已批准。
6. **材料缺失时说清缺什么**：没有价目表/没有时间上限 → 在最终回答里写明"缺 X，预算/排期无法判定"，`uncertainty` 里也有。

## 自查顺序（出错时）

`python scripts/check_plan.py --plan /app/output/plan.json --case /input/case.json --out /tmp/c.json` →
有 `V6/V7/V8` → 时间/预算/参数冲突，改 `plan.json` 对应字段；有 `V1–V5/V9/V10` → 缺要素；
`case_scan.json` 里 `prices/booking/domains/candidates` 为空 → 字段名没认出来，用 `--case` 指定或把值直接写进 `plan.json`（`budget.cap`、`materials[].unit_price`、`parameters[].range`）。

## 依赖

Python 3 标准库（json/csv/re/argparse/subprocess），无第三方包。

## 更多

`assets/plan_schema.json`（字段模板）｜`examples/`（合成案例的输入、输出与比较表；本地试跑，不是官方定测）｜`SUBMISSION.md`
