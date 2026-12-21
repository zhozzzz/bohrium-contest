# reference.md — 字段、别名、约束识别与退出码

## plan.json 字段（canonical）

见 `assets/plan_schema.json`。归一器 `planlib.normalize_plan` 认这些别名（大小写不敏感，`_`/空格可省）：

| canonical | 也认 |
|---|---|
| `hypotheses[].statement` | `text` / `hypothesis` / `陈述` / `内容` |
| `hypotheses[].falsified_if` | `falsify` / `否证` / `否定条件` |
| `variables[].role` | `type` / `角色` / `类型`（取 `independent`/`dependent`/`controlled`/`confounder` 前缀） |
| `variables[].op_def` | `operational_definition` / `definition` / `操作定义` / `操作化` |
| `variables[].measure` | `measurement` / `测量` / `测量方式` |
| `variables[].levels` | `values` / `取值` / `梯度` |
| `controls[].type` | `kind` / `类型`（blank/positive/negative/vehicle/dose 或中文） |
| `controls[].excludes` | `purpose` / `排除` / `排除的混杂` / `目的` |
| `steps[].duration_min` | `duration` / `minutes` / `时长` / `耗时` |
| `steps[].depends_on` | `depends` / `after` / `前置` / `依赖`（可为 "S1,S2" 字符串） |
| `steps[].params` | `parameters` / `参数` |
| `equipment[].alternatives` | `substitute` / `替代` / `备选` |
| `materials[].qty/unit_price` | `quantity`/`数量`；`price`/`单价`/`价格` |
| `parameters[].setpoint` | `value` / `设定` / `取值` / `值` |
| `parameters[].range` | `区间` / `范围` / `allowed` / `domain` |
| `parameters[].basis` | `source` / `依据` / `来源` |
| `readouts[].variable` | `name` / `指标` / `变量`；`criterion`=标准/判据；`decision_rule`=rule/判定规则 |
| `risks[].mode` | `failure` / `name` / `失败模式` / `风险`；`signal`=detect/判据/现象；`threshold`=阈值；`mitigation`=action/处置/缓解；`fallback`=alternative/替代路径/备选；`stop_loss`=止损 |

## case.json 约束识别（`extract_constraints`，结果写到 `case_scan.json`）

| 约束 | 认的键名（模糊匹配） |
|---|---|
| 时间上限 | `time_limit*` / `max_minutes` / `deadline*` / `时间上限` / `时限`（数值，或"时间上限 480 min"字符串） |
| 预算上限 | `budget.cap|max|limit` / `budget_cap` / `max_budget` / `预算上限` / `budget`（数值） |
| 单价表 | 键含 `price|cost|单价|价格|报价` 且值是 {名称: 数} |
| 设备排期 | 键含 `book|slot|schedule|排期|可用|占用` 且值是 {设备: 分钟} 或 {设备: {minutes:…}} |
| 参数允许域 | 键含 `domain|allowed|levels|取值|允许|范围` 且值是 {参数: [值…]} 或 {参数:{values:[…]}} 或 {参数:{min,max}} |
| 候选方案 | 值为 list[dict]，每项含 ≥2 个 `steps/步骤/procedure/parameters/risks` 之类的键（取最长的那组） |

认不出来的情况：看 `case_scan.json` 空表 → 用 `--case` 显式指定，或把值直接写进 `plan.json`（`budget.cap`、`materials[].unit_price`、`parameters[].range`、`steps[].duration_min`）。

## 退出码 / 状态

| 脚本 | 0 | 非 0 |
|---|---|---|
| `run.py` | `status=success`（plan_check PASS 且不是骨架） | 6 = `partial`（有硬伤或骨架）；1 = 参数/IO 错 |
| `check_plan.py` | PASS（errors 空） | 5 = FAIL |
| `render_plan.py` | 写出 plan.md | 1 |

## result.json 字段

`case_id`、`status`（success/partial）、`artifacts`（plan_json / plan_md / plan_check / case_scan / plan_compare）、`summary`（hypotheses/controls/steps/risks 数、critical_path_min、budget_total、budget_cap、time_limit_min、n_candidates、best_candidate）、`conflicts`（V6/V7/V8 的硬伤原文）、`selfcheck`（plan_check PASS/FAIL + errors/warnings）、`uncertainty`（缺 case / 缺 plan / 缺价目 / FAIL 的原因）、`change_log`。若 case.json 有 `output_contract` 字典，其键原样并入 result.json。

## 能力边界

- 只做结构与算术检查（排期、预算、参数域、要素齐全、依据定位），不判断假设的科学价值、不查文献真伪；
- 不替代安全/伦理审查（涉及生物安全、动物/人体伦理、危化品、设备排期的只列 `confirmations`）；
- 排期按"步骤最早开始"计算，未建模人员/设备并行产能限制（只对单个设备有 `booking` 分钟数比较）；
- 预算只算材料 qty×单价（可加 `prices` 表补价），不含人工/机时费（除非写进 materials）。
