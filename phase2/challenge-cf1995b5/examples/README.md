# 示例（合成案例 · 本地试跑，非官方定测结果）

`example_case_input.json` 是自造的 case（THP-1 / IL-6 剂量-效应），含：

- 约束：时间上限 480 min；预算上限 5000 CNY；单价表（5 项）；设备排期（酶标仪 120 min、培养箱 300 min）；参数允许域（孵育温度 [20,25,37]、细胞密度 [5000,10000,20000]）。
- 3 个候选：**P1 方案A** 可行；**P2 方案B** 单浓度无阳性对照、加了一步 80 min、材料翻倍、孵育温度 28 °C 不在域、无判读；**P3 方案C** 缺风险细节/来源/否证条件。

复现（把 `example_case_input.json` 复制为 `case.json` 放进一个输入目录）：

```bash
python3 scripts/run.py --input <输入目录> --out out --work work
```

新版 `run.py` 默认只认 `--plan` 或 `work/plan_draft.json` 作为 Agent 草稿，不再静默读取 `work/plan.json`。

## 本地试跑结果

`example_plan_compare.md`（节选）：

| 排名 | 方案 | 版本 | 可行 | 硬伤数 | 关键路径(min) | 预算合计 | 主要问题 |
|---|---|---|---|---|---|---|---|
| 1 | 方案A：浓度梯度 + 阳性/溶剂对照 | P1 | ✅ | 0 | 460.0 | 3870.0 | — |
| 2 | 方案C：要素不全 | P3 | ❌ | 4 | 460.0 | 3870.0 | V2 缺 falsified_if；V9 只 1 条风险且 R1 缺 fallback；V11 无 sources |
| 3 | 方案B：单浓度 + 无阳性对照 | P2 | ❌ | 7 | 540.0 | 7740.0 | V1 缺 readouts；V4 只有 1 个对照且无非空白；V6 540>480；V7 7740>5000；V8 28 不在域 |

- 关键路径：S1 30 → S2 40 → S3 30 → S4 240 → S5 90 → S6 30 = **460 min**。
- 预算：600+450+120+900+1800 = **3870 CNY** ≤ 5000。
- 新硬规则下 V4/V9/V11 的旧 warning 变 errors；P1 没有新增 error（`plan_check.json` 为 `ok: true, errors: [], warnings: []`），`result.json` 为 `status: success`、`version: P1`、`plan_origin: candidate_rank`。
- 旧版 `out_synth` 的 P2/P3 仍可用于对照：P2 旧 V4 两条 warning、P3 旧 V9 数量/V11 warning 在新版都成为 error。

## 本目录文件

| 文件 | 说明 |
|---|---|
| `example_case_input.json` | 合成 case（约束 + 3 候选）；放到 `case.json` 即被 `run.py` 读取 |
| `example_case_scan.json` | `run.py` 从 case/材料认出的约束（含 `candidate_versions`、`materials`、`contract_conflicts`） |
| `example_plan_compare.md` | 候选比较表（版本列）与推荐 |
| `example_plan.json` | 选中的方案（canonical schema；含 `version`/`sources`） |
| `example_plan.md` | 人读方案（科学论证主文 + 资源核算；含设计说明/步骤说明/风险/确认/来源；v4 可完整渲染 notes/uncertainty/constraints） |
| `example_plan_check.json` | `check_plan.py` 复核结果（V1–V13 + BOOKING） |
| `example_result.json` | `result.json`（含 `plan_origin`/`sources`/`contracts`/`output_contract_notes`/`revision` 等新字段） |

**说明**：case 与数字均为自造，用来演示流程与计算；**不是官方固定案例的结果**，不代表官方评分。
