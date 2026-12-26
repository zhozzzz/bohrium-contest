---
name: experiment-plan-architect
description: 把研究目标/案例材料变成可排期、可执行、可复核的实验方案；支持 {version,plan} 候选解包、按 organizer 有限域/预算/排期/booking 契约做可审计修订、硬校验（V1–V13 + BOOKING）、材料与来源抽取、版本/变更记录；脚本只算数值底座，Agent 必须把假设/变量/对照/参数/风险写进 plan.md，并按 errors/uncertainty 继续读材料、改方案、重检。
---

# 实验方案生成与优化（experiment-plan-architect）

## 什么时候用

任务要求“给出/比较/优化实验方案”“根据预算变化或条件不可用调整方案”，输入在 `/input`（`case.json`、`task.md` 及材料），输出写 `/app/output`。
不要复述目标，不要写“准备样品—设置对照—检测分析—统计分析”的通用流程；要写成能排期、能执行、能被同行复核的方案。

## 重要：这是人机配合，不是一条命令交差

题面给 64 次模型请求 / 900 秒；`run.py` 只负责解包、排序、确定性修订、读材料、硬校验和出初稿。**`status=partial` 或 `rc=6` 不是停手信号**；只要 `plan_check.json` 的 `errors`/`uncertainty` 里还有能根据材料修正的问题，就必须继续：

1. **跑初稿**：
   ```bash
   SKILL=/skills/weekly-skill
   if [ ! -f "$SKILL/scripts/run.py" ]; then
     SKILL=$(dirname "$(dirname "$(find /skills -name run.py 2>/dev/null | head -1)")")
   fi
   python3 "$SKILL/scripts/run.py" --input /input --out /app/output --work /app/work
   ```
   它会读 `/input` 下 JSON/CSV/TSV/MD/TXT（及可抽取的 PDF）、解包候选、读 organizer 契约、选优/修订、跑 V1–V13 + BOOKING、写 `plan.json/plan.md/plan_check.json/case_scan.json/plan_compare.*` 和 `result.json`。
2. **Agent 亲手补科学内容（评审主要读 `plan.md`，`run.py` 只是草稿骨架）**：读 `plan_check.json` 的 `errors`、`warnings`、`suggestions` 和 `result.json` 的 `uncertainty`；再读 `/input` 里材料原文。脚本只能改有限域 setpoint、换显式替代设备/材料、裁 marked optional 步骤、合并同 case 其他版本/材料里已有的 controls/sources/basis/confirmations；**脚本不能替你判断假设价值、对照是否合适、参数依据是否成立**。请按下面「科学设计主笔：5 条写作硬标准」亲手把科学内容写透（`notes`、步骤 `notes`/`rationale`、`assumptions`、`confirmations` 等）；这些由你在 `/app/work/plan_draft.json` 编辑（或 `--plan` 指定文件）——先把上一轮输出的 `plan.json` 复制为 `/app/work/plan_draft.json` 后修改；**新增/编辑科学内容请改 `assets/plan_schema.json` 定义的字段（步骤里脚本自带的 `parallel_group`/`booked_min` 等辅助字段可保留，不必删）**——再跑：
   ```bash
   SKILL=/skills/weekly-skill
   if [ ! -f "$SKILL/scripts/run.py" ]; then
     SKILL=$(dirname "$(dirname "$(find /skills -name run.py 2>/dev/null | head -1)")")
   fi
   python3 "$SKILL/scripts/run.py" --input /input --out /app/output --work /app/work \
     --plan /app/work/plan_draft.json
   ```
   `run.py` 默认**不**静默复用 `/app/work/plan.json` 或上一轮脚本产物；只有显式 `--plan` 或 `/app/work/plan_draft.json` 才会当草稿。`result.json.plan_origin` 会写来源。
3. **收尾**：确认 `plan_check.json` 无硬 error、预算/时间/booking/参数域无越界、`result.json` 的 `required_files` 无缺失、`sources`/`contracts`/`revision` 已填写、确认项/不确定性已如实写。**`--plan` 重跑后脚本会自动刷新 `required_files` 复制件；交付前仍抽查 `submitted_plan.json`（或契约指定方案文件）与 `plan.json` 内容一致（sha256/字节）。** 仍有能修项就继续改；确实不能修才保留 `partial` 并写清缺什么。

`plan_check FAIL` 或 `status=partial` 时绝对不能假装成功；但**非阻断**的 `warnings`/材料读取提示可以留在 `uncertainty` 中，不应把已满足核心条件的方案改判 `partial`。预算/时间/booking/参数域越界、V1–V13 硬规则 error、核心方案文件缺失或 `required_files` 缺失，才是 `partial`。

## 两条路径

**A. case 里有候选方案**（`candidate_plans`/`plans`/`versions`）：支持完整 plan dict，也支持 `{version|version_id|id, plan|content|draft}` 包装。`run.py` 保留版本、比较排序；best 不可行时做**有证据的确定性修订**并重检，`plan_compare.json/md` 同时保留原最佳和修订版。若仍不可行，按上面第 2 步让 Agent 补科学内容。

**B. 没有候选**：读 `/input` 材料后，按 `assets/plan_schema.json` 写 `/app/work/plan_draft.json`，用 `--plan` 跑；`plan_check.json` 的 errors 清零才算完成。`warnings` 能改就改，改不了写进文字和 `uncertainty`。

## 科学设计主笔：5 条写作硬标准（对应 `plan_draft.json` 字段，评审主要看 `plan.md`）

脚本只算数值底座和硬约束；**`plan.md` 里的科学论证要由 Agent 亲自写**。最多做 2–3 轮高质量迭代，不要反复重跑空转。每条都要落到字段：

1. **假设可检验**：`hypotheses[].statement` 写清研究对象、条件和方向；`test` 写清比较哪几组、用什么统计方法/判据；`falsified_if` 写确切否定阈值或判据（如“所有剂量组与溶剂对照差异无统计学意义（p≥0.05）或未见单调趋势”）。
2. **变量可测量**：每个自变量/因变量 `op_def` 写成可操作、可测量的定义，不重复名词；`measure` 落到仪器/方法、精度或量程；`unit`、`levels`/`range` 完整；`role` 区分 independent/dependent/controlled/confounder。
3. **对照排除具体混杂**：每条 `controls[].excludes` 写“这个对照排除了哪一种具体混杂因素”，不要只写类型名；覆盖任务需要的空白 + 阳性/阴性/溶剂/剂量梯度；为什么这样设置写进顶层 `notes` 或步骤 `rationale`。
4. **参数有依据、修订有影响**：`parameters[].basis` 指明来自哪个材料/设备手册哪节/预实验记录（带定位）；参数修订（`revision`）写清为什么改、对结论外推/适用边界的影响，并在 `notes` 说明。
5. **确认与假设分开**：`confirmations` 只写尚未经专家/安全/伦理/设备排期确认的事项；`assumptions` 只写未确认前提；**不要把未经确认的建议写成已批准事实**；`notes` 写清适用边界、外推限制和主要局限。

此外：
- 顶层 `notes`（字符串或字符串数组）、步骤 `notes`/`rationale` 会完整渲染进 `plan.md`（设计说明/操作要点/设计理由）；`uncertainty` 与 `constraints` 也会分节渲染；不要只把它们留在 `result.json`。
- `plan.md` §11 由脚本用 `planlib` 真值写出预算/关键路径/booking 的 **数值 + 上限 + 余量/公式**；请核对与材料契约一致。
- 模板占位词（`TODO`/`待补充`/`待定`、通用流程“准备样品—设置对照—检测分析—统计分析”、风险只有“注意安全”无措施）会被 `V13` 标出；核心字段（假设/对照排除/参数依据）出现占位是 error，其它字段是 warning。

## 修订规则（只做有证据的修改）

- 参数 setpoint 越出 `case`/材料给出的离散允许域或 `[min,max]`：改到最近允许值/夹取，写 `revision: {field, old, new, reason, source, impact}`。
- booking/预算/时间超限：只当候选或材料**显式给出**可替代设备、规格、单价、成本更低的材料，或步骤标了 `optional` 时才替换/裁剪；重算关键路径/预算/booking；没有明确替代项就标 `unresolved`，编造价格/时长/设备一律禁止。
- **有材料依据的并行化**：若某步骤的 `materials`/输入不依赖前序步骤产出，可把它的 `depends_on` 改为 `[]` 实现并行（写进 `revision` 的 `old/new/reason/source/impact`），不编造时长、不改其它步骤顺序。
- V4/V8 basis/V9/V11/V12/V2/V10 缺失：只从**同一 case 的其他候选版本或输入材料已有原文**合并/引用，并带 source 定位；不编文献、不编依据、不编确认项。
- 所有改动写 `plan.json` 的 `revision`/`change_log`、`version`/`based_on`；`plan.md` 渲染修订记录；`plan_compare` 保留原最佳 vs 修订版。
- 材料或契约与 case 冲突：记录 `contract_conflicts`，采用更具体/更晚的 organizer 契约文件；把你的冲突/不确定性说明写进草稿顶层 `uncertainty`（字符串数组）或 `notes`（`run.py` 会把两者汇入 `result.json.uncertainty`，不改变 `status`；同时 `plan.md` 会渲染 `notes` 与 `uncertainty`）；需要确认的事项写 `confirmations`（渲染进 plan.md）；不要悄悄覆盖。

## 方案里必须有的六类要素（`check_plan` 硬规则）

| 要素 | 要求 | 规则 |
|---|---|---|
| 假设与变量 | 每条假设 `statement` + `falsified_if`；变量分 `independent`/`dependent`/`controlled`/`confounder`，每个有操作定义、测量、单位；假设挂变量名 | V1–V3, V10 |
| 对照组 | ≥2 个，且至少一个非空白（阳性/阴性/溶剂/剂量梯度）；每个写排除什么混杂 | V4 |
| 设备材料 | 设备有型号/量程/可替代项；材料有规格/数量/单价；步骤引用设备 id | V5, V7 |
| 时间成本 | 每步 `duration_min` + `depends_on`；关键路径 ≤ 时间上限；预算 ≤ 上限（取契约与 plan 更严者）；booking 不超 | V5–V7, BOOKING |
| 参数范围 | 每个参数 `range` + `setpoint` + `basis`；setpoint 在区间且在离散域 | V8 |
| 风险和异常 | ≥3 条失败模式；每条有 mode/signal/threshold/mitigation/fallback/stop_loss | V9 |
| 依据与确认 | sources 每条有 ref + locator（页/段/行）；安全/伦理/设备/专家确认或假设前提单列 | V11–V12 |

`check_plan` 的 V1–V13 + BOOKING 是**硬规则**：预算/时间/booking/参数域越界必须是 errors；不得用 warning 掩盖。`V4/V8 basis/V9/V11/V12` 已从旧版 warning 改为 errors；缺内容时按上面的“只合并已有原文”处理，宁可诚实 `partial`，不伪造。V13 只查明确模板占位，不误伤正常术语。

## 读材料与契约

`run.py` 会扫描 `/input` 下 JSON/CSV/TSV/MD/TXT/PDF（`case.materials` 引用的文件也读；跳过 `case.json`/`task.md`；单文件/数量有上限；PDF 抽不到记 `uncertainty`）。它会：
- 把外部 `contracts.json` 的 `time_limit_min`/`budget`/`prices`/`booking`/`parameter_domains` 合入 `case_scan` 和 `constraints`；
- 从材料/候选中抽取 sources/confirmations/assumptions（已有原文，不生成）；
- 在 `result.json` 顶层写 `sources`（输入材料+脚本 sha256）、`contracts` 摘要、`revision`/`version`。

`case_scan.json` 会显示读到的 `time_limit_min`/`budget_cap`/`prices`/`booking`/`domains`/`n_candidates`/`candidate_versions`/`materials`/`material_notes`/`contract_conflicts`。若为空，先检查材料路径/字段名，不要直接说“没有约束”。

## 输出契约

`result.json` 保留 `case_id/status/artifacts/summary/conflicts/selfcheck/uncertainty/change_log`，并新增：
- `output_contract` 原样保留；顶层已知键填**真实产物路径/字段**（如 `experimental_plan`→`plan.json`，`evidence_and_risks`→`plan.md`，`confirmations`→`plan.json`）；未知键置 `null` + `output_contract_notes`；`must_include` 列表保留为必需章节清单（无法映射的说明串置 null+notes）。
- `required_files` 非默认名每次重跑强制从真实产物刷新（含改名的 result 复制件）；缺失列在 `missing_required_files` 并把 status 降 `partial`。
- `sources`（输入材料/脚本 sha256/plan sources）、`contracts`（时间/预算/价格/booking/domains 摘要）、`plan_origin`、`version`、`based_on`、`revision`、`revision_unresolved`。
- `status=success` 只在核心方案文件已生成、V1–V13/BOOKING 无 error、预算/时间/booking/参数域无越界、required files 齐全时；其他非阻断提示只留在 `warnings`/`uncertainty`，不自动降 `partial`。

## 自查顺序

1. 看 `case_scan.json`：材料/契约认到了吗？`n_candidates` 与版本对了吗？
2. 看 `plan_check.json` 所有 `errors`：先修 V1–V13 结构/硬约束/BOOKING；再修 V11/V12/来源定位。修订参数后检查 `steps[].params` 与 `parameters[].setpoint` 已同步，**并人工把 `steps[].name`/说明文字里的旧温度等数字改一致**（写进 `revision` 或 `change_log`）。
3. 看 `result.json`：`plan_origin`、`version`、`revision`、`sources`、`contracts`、`missing_required_files` 是否真实；`output_contract` 是否未被说明串污染。
4. 再读 `/input` 原始材料，确认假设/对照/参数/风险的科学内容真的来自材料，而不是脚本或模板。

## 依赖与边界

Python 3 标准库（json/csv/re/argparse/subprocess/hashlib）；PDF 文本用环境已有的 `pypdf`（没有就跳过并记 uncertainty）；无第三方依赖。本 Skill 不替代安全/伦理/供应商/设备排期审批，不声称真实实验室价格或未来响应；范围/局限写进 `SUBMISSION.md` 和 `uncertainty`。

`assets/plan_schema.json`｜`reference.md`｜`examples/`（本地合成示例，不是官方固定案例结果）｜`SUBMISSION.md`
