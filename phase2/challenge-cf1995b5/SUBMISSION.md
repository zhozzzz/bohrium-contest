# 实验方案生成与优化（experiment-plan-architect）· 提交说明

包内文件（全文本）：`SKILL.md`、`SUBMISSION.md`、`reference.md`、`assets/plan_schema.json`、`scripts/`（`run.py`、`planlib.py`、`check_plan.py`、`render_plan.py`）、`examples/`（合成案例的输入/输出/比较表）、`GITHUB_URL.txt`。

## 1. 好任务

**真实问题**：实验人员拿到研究目标、设备/试剂/价目/排期契约和几份材料，要产出一份能排期、能执行、能被同行评审的方案。现有 Agent 常输出通用流程：假设没有否证条件、变量没有操作定义、对照只有空白、参数没有区间与依据、时长/预算算不出来、风险只有“注意安全”。本题还会出现 **预算变化、某组条件不可用、3 个版本的候选方案、有限参数域、organizer 的 prospective resource/price/booking 契约**；此时不能只复述目标或选一个看起来完整的版本，而要能修订、重检并保留原因和对结论范围的影响。

**本题做法**：把方案做成可计算的结构化 `plan.json` + 硬检查（V1–V13 + BOOKING）+ 候选版本比较 + **有证据的确定性修订** + 材料/契约读取；**同时把 Agent 写作的科学论证完整渲染进评审主要阅读的 `plan.md`**（假设/变量/对照/参数依据/风险/来源/确认项/设计说明与局限/步骤理由/不确定性/核算）。检查里有真算术：按 `depends_on` 求关键路径、按价目表求 Σ 数量×单价、参数 setpoint vs 区间/离散域、设备 booking 占用、对照/风险/来源/确认项硬规则。候选支持完整 plan dict 或 `{version, plan}` 包装；best 不可行时只在 organizer 显式域/替代项/marked optional 范围内修订，并写 old→new、原因、来源、影响；不编造价格/时长/设备/文献。

**适用条件**：`/input` 有 `case.json`（可带 `candidate_plans`）与材料/契约（JSON/CSV/TSV/MD/TXT，PDF 可抽则抽）。**不适用**：文献综述、数据分析建模、论文写作；也不替代安全/伦理/供应商/设备排期审批。

## 2. 好作品

**入口与 Agent 循环**：

```bash
python3 scripts/run.py --input /input --out /app/output --work /app/work
# Agent 读 plan_check.json/uncertainty 和 /input 材料后，编辑草稿再指定：
python3 scripts/run.py --input /input --out /app/output --work /app/work \
  --plan /app/work/plan_draft.json
```

`SKILL.md` 明确：`run.py` 只是工具；`status=partial`/`rc=6` 不是停手信号，Agent 必须在 64 请求/900 秒内继续读材料、改科学内容、重跑。默认只认显式 `--plan` 或 `work/plan_draft.json`，不静默复用 `work/plan.json` 或上一轮脚本产物；`result.plan_origin` 记录来源。

| 脚本 | 职责 |
|---|---|
| `run.py` | 找 case → 读全材料/契约 → 解包候选 → 排序 → best 不可行时修订重检 → 硬校验 → 渲染 → 契约真值/required_files → `result.json` |
| `planlib.py` | normalize（含 wrapper version/notes/step notes）、schedule、budget、booking_usage/details、check（V1–V13 + BOOKING）、候选识别/rank、`read_materials`、`material_extras`、`revise_plan`、`suggest_fixes` |
| `check_plan.py` | 单份方案复核 CLI（V1–V13 + BOOKING）；可加 `--input` 读同一批契约/材料；退出码 0/5 |
| `render_plan.py` | 渲染 `plan.md`（科学论证主文；`notes`/步骤 notes-rationale/uncertainty/constraints 全渲染；预算/时间/booking 上限+余量+公式；修订在方案后部） |
| `assets/plan_schema.json` | 字段模板（含 version/based_on/notes/步骤 notes-rationale/revision/change_log/alternatives/optional/uncertainty） |

**硬规则（与 SKILL 表格一致）**：V4 对照≥2 且至少一个非空白；V8 range+setpoint+basis；V9 ≥3 条风险且 mode/signal/threshold/mitigation/fallback/stop_loss；V11 每条 source 有 ref+locator；V12 有 confirmations 或 assumptions；V13 明确模板占位（核心字段 error、其它字段 warning）；BOOKING 用量 ≤ 契约；V6/V7 时间/预算；V1–V13 + BOOKING 任一 error 都不能 `status=success`。非阻断的 warnings/材料读取提示只进 `uncertainty`，不会把核心条件已满足的方案自动降 `partial`。

**材料/契约与真值**：`run.py` 扫描 `/input` 下 JSON/CSV/TSV/MD/TXT/PDF（含 `case.materials` 引用；跳过 `case.json/task.md`；有单文件 2MB/40 文件上限；PDF 用 `pypdf`，失败记 uncertainty）。外部 `contracts.json` 的 time/budget/prices/booking/domains 合入 `case_scan` 并参与 check；冲突写 `contract_conflicts`。`result.json` 保留 `output_contract` 原样，顶层已知键填真实产物（`experimental_plan`→`plan.json`，`evidence_and_risks`→`plan.md`，`confirmations`→`plan.json`），未知键 `null` + `output_contract_notes`；`must_include` 列表保留为章节清单，无法映射的说明串置 null+notes；`required_files` 非默认名从真实产物复制，缺失进 `missing_required_files`；顶层补 `sources`（输入/脚本 sha256/plan sources）与 `contracts` 摘要。

## 3. 好效果（全部为本地合成测试，非官方固定案例分数）

**当前包 vs v3_candidate**（同一合成输入；只读测试，未提交）：

| 场景 | 当前 submission（181035=69 版） | v3_candidate |
|---|---|---|
| domain-shift：温度域 `[20,25]`，P1 setpoint 37 | partial，仅 `suggestions`，最终 plan 仍 37 | **success**；P1-revised 25，`revision` 含 old/new/reason/source/impact，重检 PASS |
| 3 个 `{version,plan}` 包装候选 | `n_candidates=0`，写骨架 partial | **n_candidates=3**，版本 v1/v2/v3，P1 选优 success |
| booking=20 全候选不可行 | 最终 `status=success`（false success；BOOKING 只在 rank） | 最终 **partial**，`plan_check` 报 BOOKING；另加显式替代设备例可修到 **PASS** |
| 外部 `contracts.json` 300 min/3000 | `case_scan` time/budget null，false success | 读到 300/3000，P1 V6/V7/BOOKING 检出，**partial**（不假装成功） |
| 契约说明串 `output_contract` | 顶层直接复制说明串 | 顶层真实路径；`unknown_key=null` + notes；`sources`/`version`/`revision` 存在 |

**回归**：`work/case_synth` 的 P1 在新硬规则下仍 `ok=true`、`status=success`；P3 的旧 warning（V9 数量、V11 来源）和 P2 的旧 warning（V4 两条）变 errors，P1 无新增误伤。另测：controls/basis/sources/risks 可从同 case 其他版本合并（`case_merge`、`case_merge2`）；显式替代材料可修预算（`case_budget_alt`）；marked optional 可裁时间（`case_time_optional`）。

**相对基础 Agent 的增益（依据结构，不是自评）**：硬检查把“只有空白对照”“参数没写依据/越域”“风险字段不全”“来源无定位”“确认项缺失”“booking 超限”变成可纠错的错误码；排期/预算/booking 由代码算；候选版本/修订 old→new/来源/影响留痕；`plan_check.json`、`case_scan.json`、`plan_compare.*`、`result.json` 可复核。**没有做过官方三案例的对照实验，不报任何基准分数。**

**v4 科学呈现 A/B（本地合成、同一 blind 输入 + 同一份含丰富 notes 的草稿；非官方分数）**：

| 指标 | v3_candidate（dba675de） | v4_candidate |
|---|---|---|
| `plan.md` 字符数 / 汉字数 | 4395 / 1158 | **5867 / 1476** |
| 六类科学要素覆盖 | 6/6 | 6/6 |
| 核心科学条目（假设1/变量6/对照4/步骤6/设备3/材料5/参数3/判读1/风险3） | 32 | 32（无回退） |
| 顶层 `notes` / 步骤 `notes`·`rationale` | 不渲染（sentinels 找不到） | **全部渲染（sentinels 命中）** |
| `uncertainty` / `constraints` | 不渲染 | **渲染（§12）** |
| 预算/时间/booking 上限+余量+公式 | 仅总预算/关键路径 | **上限/余量/公式 + booking 表（§11）** |
| 修订记录位置 | 顶部 §0 | 方案后部 §13 |

> 上表是同一案例、同一草稿的渲染 A/B（盲测输入 + 注入 notes/step notes/uncertainty/constraints；输入与输出均为本地合成），只证明 v4 把 Agent 科学内容与核算透明度带进 `plan.md`，不代表官方评分。

## 4. 清洗 v3 的 65 分复盘（写进本候选的防再犯规则）

1. **不能把默认规则收得太紧，导致官方注入的故障没修。** 本候选把“读全材料/契约”放在默认路径；外部 `contracts.json`、`case.materials`、CSV/MD/PDF 都尝试读；认不到就进 `uncertainty`，但不把未知字段一律当“无可修”。同时不编造，只在 organizer 显式域/替代项/材料原文内改。
2. **`status=partial`/`rc=6` 不能让 Agent 提前收工。** SKILL 明确“人机配合三步”和 64/900 预算；`run.py` 是工具，Agent 必须读 errors/uncertainty 与材料、改写 `plan_draft`、重跑；脚本只做确定性部分，科学内容由 Agent 补。
3. **status 要诚实但不能一票否决。** 只有核心方案文件缺失、V1–V13/BOOKING 硬 error、预算/时间/booking/参数域越界、required_files 缺失才 `partial`；非阻断 warnings/材料读取提示留在 `uncertainty`，不因为“有不确定性”就把核心已满足的方案全部降级。

## 5. 局限与边界

- 官方固定案例的精确 schema/材料类型不可见；本包用容忍字段、包装解包、外部契约/材料扫描覆盖常见写法；认不到的键会显式进 `case_scan.notes`/`uncertainty`，不静默当没有。
- PDF 抽取依赖环境 `pypdf`；抽不到记 uncertainty；不把 PDF 当已解析答案，不编来源。
- 修订只做有明确证据的有限域/替代项/optional；样本量、单价、时长、设备可替代性没有材料依据时不自动改，保留冲突并标 unresolved。
- 自动校验判断结构与算术，不判断“这个假设是否最有科学价值”“对照是否在科学上最合适”；这些仍由 Agent 读材料后补/改，并需专家确认。
- 本地测试全部是合成/故障注入（domain-shift、version 包装、booking=20、explicit alternative、external contracts、契约说明串、merge、budget/time optional）；**不是官方三案例结果，不声称超过任何历史分数**。
