# 实验方案生成与优化（experiment-plan-architect）· 提交说明

包内文件（全文本）：`SKILL.md`、`SUBMISSION.md`、`reference.md`、`assets/plan_schema.json`、`scripts/`（`run.py`、`planlib.py`、`check_plan.py`、`render_plan.py`）、`examples/`（合成案例的输入/输出/比较表）。

## 1. 好任务

**真实问题**：拿到一个研究目标和几份材料（设备手册、试剂说明书、价目表、设备排期、历史记录），要产出一份能排期、能执行、能被同行评审的实验方案。现有 Agent 的典型输出是"准备样品—设置对照—检测分析—统计分析"的通用流程：假设没有否证条件，变量只有名字没有操作定义，对照只有空白组，参数不写区间与依据，时长和预算算不出来，风险只写"注意安全"——实验人员据此无法排期，也无法判断哪一步失败该改什么。

**本题的做法**：把方案做成**可计算的结构化 plan.json + 一套硬检查（V1–V12）+ 候选方案比较**。检查里有真算术：按 `depends_on` 求关键路径总时长（不是把所有步骤时长相加）、按价目表求 Σ 数量×单价、参数设定值 vs 区间 vs case 的离散允许域、设备预约分钟数、对照是否排除具体混杂、每条风险是否有信号/阈值/处置/替代路径/止损点、依据是否有来源定位。

**适用条件**：`/input` 有 `case.json`（可带 `candidate_plans`）与 `task.md`，目标是把目标/材料变成方案，或比较/优化几个候选方案。
**不适用**：文献综述、数据分析建模、论文写作；也不替代安全与伦理审查（安全/伦理/设备排期只写成"确认项"，不写成已批准）。

## 2. 好作品

**入口**（平台直接跑）：

```bash
python scripts/run.py            # 默认 --input /input --out /app/output --work /app/work
```

| 脚本 | 职责 |
|---|---|
| `run.py` | 读 case → 认约束（时间上限/预算上限/单价表/设备排期/参数允许域/候选方案）→ 有候选就调 `rank` 比较排序 else 用 `/app/work/plan.json` → 调 `check_plan.py` → 调 `render_plan.py` → 写 `result.json`；缺 case/缺 plan 时写骨架并标 `partial` |
| `planlib.py` | `normalize_plan`（中英文字段别名归一：`hypotheses/假设`、`op_def/操作定义`、`depends_on/依赖`…）、`schedule`（Kahn 拓扑 + 关键路径）、`budget`（Σ qty×unit_price；缺价单独的 warning）、`check`（V1–V12）、`extract_constraints`（递归挖约束）、`rank`（候选打分排序） |
| `check_plan.py` | 单份方案复核 CLI，退出码 0/5 |
| `render_plan.py` | 渲染 `plan.md`（10 节：假设/变量/对照/步骤/设备材料/参数/判读/风险/确认项/依据），顶部带 PASS/FAIL 与硬伤列表 |
| `assets/plan_schema.json` | 字段模板（写 `/app/work/plan.json` 时照它填） |

**关键规则（写进 `check_plan` 的 V1–V12）**

| 规则 | 查什么 |
|---|---|
| V1 | 六类要素非空：hypotheses / variables / controls / steps / parameters / risks / readouts |
| V2 | 假设有 `statement` + `falsified_if`，且挂到已定义变量上 |
| V3 | 有 independent 与 dependent；每个变量有 op_def / measure / unit（role 判定按 `independent`/`dependent` 前缀，不会把 independent 误当 dependent） |
| V4 | 对照 ≥2 个、至少一个非空白（阳性/阴性/溶剂/剂量梯度）、每个写排除什么混杂 |
| V5 | 步骤 id 唯一、时长 >0、依赖无环、设备引用存在 |
| V6 | 关键路径 ≤ case 时间上限（冲突：`V6 关键路径总时长 540 min 超过时间上限 480 min`） |
| V7 | 预算合计 ≤ 上限；缺单价给 warning（"预算算不全"） |
| V8 | 参数 `range` 合法、`setpoint` 在区间内、在 case 离散允许域内、有 `basis` |
| V9 | 风险 ≥3 条，每条有 mode/signal/mitigation/fallback |
| V10 | 每个因变量都有判读，判读有 criterion + decision_rule |
| V11 | 有来源（sources）；V12 有确认项或假设前提 |

**候选方案比较（`rank`）**：先判可行（`check.ok` 且设备占用 ≤ 预约），可行者再按 `(硬伤数, 预算, 关键路径)` 排序；输出 `plan_compare.md` 表（排名/可行/硬伤数/关键路径/预算/主要问题）并把第一名写成 `plan.json`。**若全部候选有硬伤**，表里逐条列出冲突与数字（不掩盖），SKILL.md 要求最终回答写明"该方案不可行，需放宽 X 或压缩 Y"。

**异常处理**：没有 `case.json` → 约束未知写 `uncertainty`；没有候选也没有 `plan.json` → 写骨架 + `status: partial`；没有价目表 → 预算 ≥ 部分值 + warning；字段名认不出 → `case_scan.json` 显示空表，用 `--case` 或把值直接写进 plan（`budget.cap`、`materials[].unit_price`、`parameters[].range`）。

## 3. 好效果

**本地试跑（合成案例：3 个候选方案 + 时间/预算/价目/排期/允许域约束；不是官方定测结果）**

| 候选 | 可行 | 硬伤 | 关键路径 | 预算 | 主要问题 |
|---|---|---|---|---|---|
| P1 方案A（梯度+阳性/溶剂/未刺激 4 个对照） | ✅ | 0 | 460 min | 3870 | — |
| P3 方案C（要素不全） | ❌ | 2 | 460 min | 3870 | 缺 falsified_if、风险缺 fallback |
| P2 方案B（单浓度+无阳性对照） | ❌ | 5 | **540 > 480** | **7740 > 5000** | 缺 readouts；温度设 28 不在域 [20,25,37]（V8）等 |

- 比较排序把"看起来更完整但超时超预算"的方案B 排到最后，并给出可直接采纳的修改方向（删 S7 80 min、材料改 1 份、温度改 37 或 25）。
- `run.py` 两条路径都测通：有候选 → `status: success`（best=方案A）；无候选 + 手写 `work/plan.json` → `status: success`；两者 `plan_check` 均 PASS。
- **相对基础 Agent 的增益（依据结构而非自评）**：硬检查把"对照只有一个空白组""参数没写区间""预算算不出来""风险只写一句注意安全"这类常见缺项变成可纠错的错误码；排期/预算由代码算，避免手算出错；每次运行都留下 `plan_check.json` / `case_scan.json` / `result.json` 可复核。**没有做过官方三案例的对照实验，不报任何基准分数。**

**局限**：`extract_constraints` 靠字段名正则认约束，case 的字段名太特殊时会认不出（看 `case_scan.json` 空表即知，可手动写进 plan）；`check` 查的是结构与算术，不判断科学上"这个假设是否最有价值"；风险条目若照抄模板而没结合体系，检查不会发现（SKILL.md 反复要求按体系写）；英文/中文混用字段靠别名表，个别生僻写法可能落到默认值。
