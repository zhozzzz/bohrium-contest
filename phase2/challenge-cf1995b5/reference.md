# reference.md — 字段、别名、版本、修订、材料/契约与退出码

## plan.json 字段（canonical）

见 `assets/plan_schema.json`。`planlib.normalize_plan` 支持完整 plan dict 与 `{version|version_id|id, plan|content|draft}` 包装；保留 `version`、`based_on`、`revision`、`change_log`、`candidate_id`。常用别名：

| canonical | 也认 |
|---|---|
| `hypotheses[].statement` | `text` / `hypothesis` / `陈述` / `内容` |
| `hypotheses[].falsified_if` | `falsify` / `否证` / `否定条件` |
| `variables[].role` | `type` / `角色` / `类型`（`independent`/`dependent`/`controlled`/`confounder` 前缀） |
| `variables[].op_def` | `operational_definition` / `definition` / `操作定义` / `操作化` |
| `variables[].measure` | `measurement` / `测量` / `测量方式` |
| `variables[].levels` | `values` / `取值` / `梯度` |
| `controls[].type` | `kind` / `类型`；`excludes`=`purpose`/`排除`/`排除的混杂` |
| `steps[].duration_min` | `duration` / `minutes` / `时长` / `耗时` |
| `steps[].depends_on` | `depends` / `after` / `前置` / `依赖`（"S1,S2" 字符串也行） |
| `steps[].optional` | `can_drop` / `可裁剪` / `可省略`（只有明确标记才允许裁时间） |
| `steps[].alternatives` / `equipment[].alternatives` / `materials[].alternatives` | `substitute` / `替代` / `备选`；只用于显式替代，不自动编造 |
| `equipment[].booked_min` | `booked` / `占用分钟` / `booking_min` |
| `materials[].qty/unit_price` | `quantity`/`数量`；`price`/`单价`/`价格` |
| `parameters[].setpoint` | `value` / `设定` / `取值` / `值` |
| `parameters[].range` | `区间` / `范围` / `allowed` / `domain`（两元素） |
| `parameters[].basis` | `source` / `依据` / `来源` |
| `readouts[].variable` | `name` / `指标` / `变量`；`criterion`=标准/判据；`decision_rule`=rule/判定规则 |
| `risks[].mode` | `failure` / `name` / `失败模式` / `风险`；`signal`=detect/判据/现象；`threshold`=阈值；`mitigation`=action/处置/缓解；`fallback`=alternative/替代路径/备选；`stop_loss`=止损 |

## 版本/修订

- 候选列表支持完整 plan dict 和 `{version|version_id|id, plan|content|draft}`；`rank` 保留 `version`，`plan_compare` 有版本列。
- `revise_plan` 只在有证据时改：V8 setpoint 移到最近允许域/夹到区间；booking 只在有显式替代设备且 organizer booking 有容量时替换；预算只在显式更便宜/替代材料时替换；时间只裁 `optional` 步骤；V4/V11/V8 basis/V9/V12/V2/V10 只从同 case 其它候选或材料已有原文合并。
- `plan.json` 最终版带 `version`、`based_on`、`revision`（field/old/new/reason/source/impact）、`change_log`；`plan_compare.json` 保留原最佳与修订版；`result.plan_origin` 为 `cli --plan` / `work/plan_draft.json` / `candidate_rank` / `candidate_revised` / `skeleton`。
- 默认**不**读 `work/plan.json` 或上一轮脚本产物；Agent 草稿请用 `--plan <file>` 或 `work/plan_draft.json`。

## 材料/契约读取（`read_materials`）

- 扫描 `/input` 下 JSON/CSV/TSV/MD/TXT/PDF（含 `case.materials/resources/attachments/files` 引用的路径；跳过 `case.json`/`task.md`；单文件 2MB、最多 40 个；PDF 用 `pypdf`，失败/空文本进 `uncertainty`）。
- 外部 JSON/CSV 里的 `time_limit_min`、`budget`/`budget_cap`、`prices`、`booking`、`parameter_domains`/`domains` 合入约束；冲突写 `contract_conflicts`，采用更具体/更晚的外部契约并记录。
- JSON/材料中的 `sources`/`confirmations`/`assumptions` 只取已有原文；`sources.md` 的 `[S1]` 行可解析为 ref+locator；不会生成文献。
- `case_scan.json` 增加 `materials`、`material_notes`、`contract_conflicts`、`candidate_versions`。

## case.json 约束识别（`extract_constraints`）

| 约束 | 认的键名（模糊匹配） |
|---|---|
| 时间上限 | `time_limit*` / `max_minutes` / `deadline*` / `时间上限` / `时限`；或外部契约/文本里的同类值 |
| 预算上限 | `budget.cap|max|limit` / `budget_cap` / `max_budget` / `预算上限`；check 取**契约与 plan 中更严者** |
| 单价表 | 键含 `price|cost|单价|价格|报价` 且是 {名称:数}；CSV 里的 item+单价也会读 |
| 设备排期 | 键含 `book|slot|schedule|排期|可用|占用` 且是 {设备:分钟} 或 {设备:{minutes:…}}；加入 `booking_usage` |
| 参数允许域 | 键含 `domain|allowed|levels|取值|允许|范围` 且是 {参数:[值…]} / {values:[…]} / {min,max} |
| 候选方案 | list[dict] 每项为完整 plan（≥2 个 steps/procedure/parameters/risks 等键）或 `{version/... , plan/content/draft}` 包装 |

## 硬规则与 status

- V1 六类要素；V2 假设可检验+否证条件；V3 变量角色/定义/测量/单位；V4 对照≥2 且至少一个非空白（**error**）；V5 步骤/依赖/设备引用；V6 关键路径 ≤ 时间上限；V7 预算 ≤ 上限（契约与 plan 更严者；缺单价 warning）；V8 range/setpoint/domain/basis（basis 为 **error**）；V9 ≥3 风险且 mode/signal/threshold/mitigation/fallback/stop_loss（均 **error**）；V10 因变量判读；V11 sources 每条 ref+locator（**error**）；V12 confirmations 或 assumptions（**error**）；V13 模板占位/套话（核心字段 error，其它字段 warning）；BOOKING 用量 ≤ 契约（**error**）。
- `status=success` 条件：核心 plan 文件生成、V1–V13+BOOKING 无 error、预算/时间/booking/参数域无越界、required_files 齐全。非阻断 warnings/材料读取提示/可选材料缺失可以留在 `uncertainty` 且仍 success；有可修 error 时 Agent 必须继续（见 SKILL 三步循环）。
- `run.py` 退出码：0=success；6=partial；1=参数/IO 错误。`check_plan.py`：0=PASS；5=FAIL。`render_plan.py`：0=写出；1=错。

## result.json 字段

`case_id`、`status`、`artifacts`、`summary`（title/version/plan_origin/计数/关键路径/预算/时间/n_candidates/n_materials/revision_count/best_candidate/final_candidate）、`conflicts`（V6/V7/V8/BOOKING）、`suggestions`、`selfcheck`、`uncertainty`、`change_log`、`plan_origin`、`version`、`based_on`、`revision`、`revision_unresolved`、`sources`、`contracts`、`missing_required_files`、`required_files`。若有 `output_contract`：
- 原样保留在 `result.output_contract`；
- 顶层已知键填真实产物路径：`experimental_plan`→plan.json、`evidence_and_risks`→plan.md、`confirmations`→plan.json（其余显式路径键按语义）；
- `required_files` 非默认名从真实产物复制；缺失进 `missing_required_files` 并降 partial；
- 未知键 `null` + `output_contract_notes`；`must_include` 列表保留为章节清单，说明串形态不复制到顶层。

## 能力边界

- 只做结构与算术检查（排期/预算/booking/参数域/要素/来源定位），不判断假设科学价值、不查文献真伪、不编造来源或替代项；
- 不替代安全/伦理/供应商/设备排期审批；涉及生物安全/伦理/危化品/设备只写 confirmations；
- 排期是 `depends_on` 关键路径，不建模人员并行产能（设备按 booking 分钟比较）；预算只算材料 qty×单价，不含人工/机时（除非材料单列）；
- 修订仅在 organizer 显式有限域/替代项/marked optional 范围内自动执行；其他缺失保留 unresolved，由 Agent 读材料后补。
