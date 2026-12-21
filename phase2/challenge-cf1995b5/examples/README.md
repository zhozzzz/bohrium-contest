# 示例（合成案例 · 本地试跑，非官方定测结果）

`example_case_input.json` 是自造的 case（THP-1 / IL-6 剂量-效应），含：

- 约束：时间上限 480 min；预算上限 5000 CNY；单价表（5 项）；设备排期（酶标仪 120 min、培养箱 300 min）；参数允许域（孵育温度 [20,25,37]、细胞密度 [5000,10000,20000]）。
- 3 个候选方案：**P1 方案A** 可行；**P2 方案B** 单浓度无阳性对照、加了一步 80 min、材料翻倍、孵育温度设 28 °C（不在允许域）、无判读；**P3 方案C** 缺风险细节/来源/否证条件。

复现：

```bash
python scripts/run.py --input <目录，含 example_case_input.json 改名为 case.json> --out out --work work
```

## 本地试跑结果

`plan_compare.md`（节选）：

| 排名 | 方案 | 可行 | 硬伤数 | 关键路径(min) | 预算合计 | 主要问题 |
|---|---|---|---|---|---|---|
| 1 | 方案A：浓度梯度 + 阳性/溶剂对照 | ✅ | 0 | 460.0 | 3870.0 | — |
| 2 | 方案C：要素不全 | ❌ | 2 | 460.0 | 3870.0 | V2 缺 falsified_if；V9 风险缺 fallback |
| 3 | 方案B：单浓度 + 无阳性对照 | ❌ | 5 | 540.0 | 7740.0 | 缺 readouts；V6 540>480 min；V7 7740>5000；V8 28 不在域 |

- 关键路径：S1 30 → S2 40 → S3 30 → S4 240 → S5 90 → S6 30 = **460 min**（= 各步相加；依赖链上无并行）。
- 预算：600+450+120+900+1800 = **3870 CNY** ≤ 5000。
- `plan_check.json`：`ok: true, errors: [], warnings: []`；`result.json`：`status: success`。
- 无候选时用 `/app/work/plan.json` 路径也测通（`run.py --input case_nocand`，同样 `status: success`）。

## 本目录文件

| 文件 | 说明 |
|---|---|
| `example_case_input.json` | 合成 case（约束 + 3 候选方案）；放到 `case.json` 即被 `run.py` 读取 |
| `example_case_scan.json` | `run.py` 从 case 认出的约束（时间/预算/价目/排期/允许域/候选数） |
| `example_plan_compare.md` | 候选比较表与推荐 |
| `example_plan.json` | 选中的方案（canonical schema） |
| `example_plan.md` | 人读方案（10 节：假设/变量/对照/步骤/设备材料/参数/判读/风险/确认项/依据） |
| `example_plan_check.json` | `check_plan.py` 复核结果 |
| `example_result.json` | `result.json`（status/artifacts/summary/conflicts/selfcheck/uncertainty/change_log） |

**说明**：case 与数字均为自造，用来演示流程与计算；**不是官方固定案例的结果**，不代表官方评分。
