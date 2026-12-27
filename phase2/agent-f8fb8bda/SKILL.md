---
name: deep-research-evidence
description: 给定一批来源材料（/input 的 txt/md/html/pdf/json + 可选 records，常见规模约 9 篇来源/10 条记录）做可复核的深度研究：先读 case.json/task 把研究问题拆成带依赖的子问题，**在扫描/筛选之前先落盘前瞻性协议** protocol.json（纳排标准 IC/EC、检索式规则、停止条件、冲突/缺口判定规则），再按协议逐子问题检索并把每个（子问题×来源）的入选/排除决定写进 screening_log.json，为每个子问题抽原文逐字引文作证据，生成含“来源/纳排理由/比较字段/定位”四要素的证据矩阵、子问题×来源覆盖矩阵、并列双方并解释条件/样本/方法差异的冲突比较表、由覆盖矩阵 no-hit 推出的“给定来源内”研究空白、每条结论挂证据 id 与来源定位的报告、六要点索引、冲突/偏倚/空白/无法确定项四类不确定性与有界方案 bounded_proposal。check_evidence.py 做引文两级回链（归一化 + 原样子串）、协议先于筛选、筛选记录完整、六要点/四类不确定性/契约自查。绝不联网补文献、不补造引用、不把推断写成事实、不声称全局完整性/新颖性/已完成实验；run 开始先落骨架 result.json 防预算耗尽。
---

# 深度研究：前瞻性协议 + 证据矩阵回链（deep-research-evidence）

## 什么时候用

输入目录（默认 `/input`）里有 `case.json`（研究问题 / 子问题 / 约束 / `output_contract`）、一批**给定来源**（`sources/*.txt|md|html|pdf|json`，常见约 9 篇）和可能的 `records.json|csv`（约 10 条文献记录：population/sample/method/condition/outcome/limitation），要求围绕研究问题做深度研究/文献综述/系统筛选/证据综合，并给出**受证据边界约束的方案或评估**。产物要能被复核：**每条结论回链到具体文献段落，整条路径可按记录复跑。**

## 硬约束（先读再动手）

1. **只综合给定材料**。不联网抓文献、不补造引用或数字；材料没有的就不写。来源里的地名/时间/样本量照抄，不改写。
2. **先立规则再筛选（前瞻性）**：必须在任何扫描、筛选、下结论**之前**先写 `protocol.json`（纳入 IC1–IC5 / 排除 EC1–EC5、检索式规则、top-k 与停止条件、冲突/缺口/结论强度判定规则、不可声称项）；之后每个（子问题×来源）的入选/排除都要在 `screening_log.json` 留痕并带 `protocol_id`。`change_log` 里 `protocol` 必须在 `retrieve` 之前。
3. **事实/推断/不确定分开**：`type` 只有 `fact`（带数字、百分比、p 值、n 等）与 `inference`（描述性、机制性表述）；`relation` 只有 `supports`（明确方向性效应）/`opposes`（明确“无显著差异/无效应”）/`context`（背景）。
4. **冲突不取单边、不写“尚存争议”了事**：有支持也有反对时必须出比较表（样本/方法/条件/年份/结果原文），并写清**双方来源、字段差异（样本/方法/条件）、冲突性质、哪方更可信（字段不足就写无法判定）、本报告如何处理**。
5. **研究空白只由覆盖矩阵的 no-hit / 单来源 / 冲突未决推出**，标明 `scope=given_sources_only` 与推导依据（哪一行哪一格、no-hit 来源清单），并写“还要什么才能回答”；**不宣称领域空白**。
6. **语言版本与证据范围**：只用给定来源原语言；不把推断写成事实；**不声称全局完整性、新颖性或已完成实验**（`bounded_proposal.claims_not_made` 必须含 `global completeness`、`novelty`、`completed experiments`）。
7. **如实报告**：检索为空、来源读取失败、字段缺失、无证据子问题都要写进 `uncertainty` 与 `uncertainty_categories`（冲突/偏倚/空白/无法确定项四类都要有内容），`status` 成功/部分如实标注。
8. **干预主体一致（IC6 / EC6）**：子问题（或研究问题）点明目标干预/处理（低温等离子体、臭氧、UV、热处理、生物炭等）时，必须比对来源主干预（`record.method`/`title`、来源标题/摘要/方法句）；主干预明确是**另一种处理**且正文没有目标处理组 → 该证据 `relation` 降级 `context`、`screening_log` 记 `decision=context_only`、`reason_code=INTERVENTION_MISMATCH`，**不得进入 `sources_support`/`opposes`/`supports`**，只能作对照/背景上下文引用；来源含目标处理组（含对照/比较）时保留。把所有不一致行写进 `intervention_consistency` 与报告 §2.1，并在偏倚类不确定性里说明。

## 一条命令

```bash
python scripts/run_research.py                                   # 默认 --input /input --out /app/output --work /app/work
python scripts/run_research.py --input <目录> --out <输出> --work <临时> [--topk 3] [--question "研究问题"]
python scripts/check_evidence.py --out /app/output --input /input   # 回链/协议/筛选/六要点/四类不确定性/契约；PASS / PARTIAL / FAIL
```

运行开始就写出骨架 `result.json`（`status=partial`），读完题与拆解后**先写 `protocol.json`**，再检索/筛选，最后覆盖成终版 —— 预算（900 s / 64 次请求）被耗尽时仍有可交产物。

## 六步（脚本按此顺序执行，思考也按此顺序）

| 步 | 做什么 | 产物 |
|---|---|---|
| 1 读题 | 读 `case.json` / `task.md`：研究问题、`subquestions`、约束、`output_contract`、点名来源 | `run_log`/`change_log`、骨架 `result.json` |
| 2 拆解 | 显式子问题优先（`case.subquestions/questions`）；没有就按 `；/？/与/以及/分别` 拆；仍只有一句时给 4 个带原句前缀的模板 facet（对象机制 / 效应方向与大小 / 边界条件 / 局限冲突）。每子问题写 `depends_on` 与 facet 标签 | `subquestions`、`retrieval_plan` |
| 3 预注册协议（**先做**） | 写 `protocol.json`：来源范围、IC1–IC5（在清单且可读 / 含判别性词 / 得分 ≥0.25×最高分且在 top-k 内 / 句子非标题非否定主题 / 引文逐字可回链）、EC1–EC5、每子问题检索式规则与 top-k、停止条件、冲突/缺口/强度/结论/有界方案判定规则、`claims.not_claimed` | **`protocol.json`**（此时还没有任何检索/筛选） |
| 4 检索与筛选（按协议） | 词面检索：拉丁词（≥3，去停用词）+ 中文 2–3 字切片；IDF 加权、按来源长度归一化；取 score ≥ 0.25×最高分的前 `topk` 个来源；每来源取最匹配且可引的 1 句；再做 **IC6 干预主体一致性**：来源主干预与目标干预明确不一致且无目标处理组 → 该来源只作对照/背景上下文（`context_only`/`INTERVENTION_MISMATCH`，`relation=context`）。**每个（子问题×来源）都写一行筛选决定**：`included/SELECTED`、`context_only/INTERVENTION_MISMATCH` 或 `excluded`（`NO_DISCRIMINATIVE_TERM` / `BELOW_THRESHOLD` / `TOPK_CAP` / `NO_ELIGIBLE_SENTENCE` 等）+ 理由 + `protocol_id` | `search_log.json`、**`screening_log.json`/`.csv`**、`intervention_consistency`、`coverage`（子问题×来源：covered/no-hit） |
| 5 证据矩阵 | 引文=原文逐字切片（≤320 字）；**四要素**：文献来源（source_id/record_id/year）、纳排理由（`criteria` + `inclusion_reason`）、比较字段（population/method/condition/outcome）、定位（`locator`=页/段/小节 + `quote`）；另记 `relation`/`type`/`scope`/`limits` | `evidence_matrix.csv`、`result.json.evidence_matrix` |
| 6 综合与有界方案 | 冲突组（supports 与 opposes 并存）→ 比较表 + 字段差异 + 哪方更可信 + 处理方式；缺口 → `gaps`（带 basis 与 what_would_resolve）；每子问题一条结论（`consistent`/`consistent-negative`/`conflicting`/`context-only`/`none`，挂 evidence_ids/source_ids/citations）；**六要点索引**、**四类不确定性**、**bounded_proposal**（可陈述/不可陈述/条件/约束/还需证据/不声称） | `report.md`（§0–§10 + §6.1）、`result.json` |

## 输入长什么样（都容错）

- `case.json` 键：`case_id`、`question`/`research_question`/`title`、`subquestions`/`questions`、`sources`（路径表）或直接放 `sources/` 目录、`records`（或 `records.json`/`records.csv`）、`output_contract`。
- 来源：txt / md / html（去标签）/ json（取 text/content 字段）/ pdf（`pdftotext`，失败回退 `pypdf`/`PyPDF2`）。读不出的来源记入 `uncertainty`，不算证据。
- 没有 `records` 时每个来源生成一条空记录（样本/方法/条件/局限按“原文未写明”）。
- 没有 `case.json` 用目录名作 `case_id`、用来源首行标题当研究问题（并在 `uncertainty` 写明）。

## 交付物

| 文件 | 内容 |
|---|---|
| `protocol.json` | 前瞻性协议：`protocol_id`、`registered_before_screening`、`scope`、IC/EC、`screening_questions`、`decision_rules`、`stopping_rules`、`claims` |
| `screening_log.json` / `.csv` | 每条（子问题×来源）的 `rank/score/decision/reason_code/criteria/evidence_id/reason`；`summary.by_reason_code` |
| `report.md` | 0 协议与六要点索引｜1 研究问题与拆解｜2 检索计划与筛选记录｜3 证据矩阵（四要素）｜4 覆盖矩阵与检索缺口｜5 冲突证据比较（双方/字段差异/哪方更可信/处理）｜6 综合结论 + 6.1 有界方案｜7 研究空白（basis + 还要什么）｜8 事实/推断/不确定｜9 四类不确定性与局限｜10 复现与来源清单（sha256 前 12） |
| `result.json` | `case_id / status / question / subquestions / retrieval_plan / protocol / screening_log / intervention_consistency / search_log / sources / records / evidence_matrix / coverage / conflicts / gaps / conclusions / six_point_index / uncertainty_categories / bounded_proposal / summary / artifacts / uncertainty / change_log` + `output_contract` 字段 |
| `evidence_matrix.csv` | 18 列：evidence_id, subquestion_id, source_id, record_id, year, locator, quote, relation, type, scope, limits, population, method, condition, outcome, criteria, inclusion_reason, score |
| `coverage_matrix.csv` | 子问题×来源命中计数 + 证据数/来源数 |
| `check_report.json` | 回链率（归一化 / 原样子串）、结论回链、协议与筛选、六要点、四类不确定性、有界方案、契约 |

`output_contract` 合并：按契约 key 名指到真实字段（report/evidence_matrix/search_log/subquestions/conclusions/conflicts/gaps/uncertainty/protocol/screening/proposal/…）；认不出的写“见 report.md 与 result.json 对应字段”并列进 `output_contract_notes`。

## 自查（`check_evidence.py`）

- `quote` 归一化（去空白与标点、小写）后必须在对应来源原文里逐字找到（`backlink_rate` 应为 1.000）；另算 `raw_backlink_rate`（空白归一、行尾连字符接回后的原样子串命中）；`bad_back` 会列出 id。
- 每条结论挂的 evidence_id 存在、其 source_id 在给定清单内且该证据已回链（`bad_conclusions` 为空）。
- `protocol.json` 存在且 IC/EC/停止条件/判定规则/scope/claims 齐全，`registered_before_screening=true`，`change_log` 中 `protocol` 早于 `retrieve`，`sources_in_scope` 与来源清单一致。
- `screening_log.json` 覆盖全部（子问题×来源）格子、每行 `protocol_id` 一致、`included` 行 `reason_code=SELECTED` 且与证据一一对应、`context_only` 行 `reason_code=INTERVENTION_MISMATCH` 且对应证据 `relation=context`、`excluded` 行原因码合法。
- 干预一致性：每条证据 `criteria` 含 IC6 且带 `intervention{target, source, status}`；`status=mismatch` 的证据不得是 `supports`/`opposes`；任何冲突的 `sources_support` 不得含 mismatch 来源（`check_evidence.py` 直接判 FAIL 并指明 id）。
- 证据矩阵每行含 `criteria` 与 `inclusion_reason`；冲突含 `sources_support/sources_oppose/differences/conflict_basis/which_more_credible/handling/explanation`；`gaps` 含 `basis.scope=given_sources_only` 与 `what_would_resolve`。
- `six_point_index` 必须恰好覆盖问题拆解/检索覆盖/证据回链/冲突证据/综合结论/研究空白六项，且报告 §0 有对照表；`uncertainty_categories` 的 conflict/bias/gap/undetermined 四类都非空；`bounded_proposal` 含 `bounded_recommendation`、`constraints`、`claims_not_made`（含 global completeness / novelty / completed experiments）。
- 报告章节齐全（§0–§10 + §6.1），报告里不得出现“全面覆盖/首次证明/全球最全/创新性已证实/领域空白已确认”等越界表述；出现材料之外的链接会提示。
- `status=partial`（无来源/异常）时缺产物与空缺口降级为提示，输出 CHECK PARTIAL。

## 局限（写进报告，也写在 `uncertainty`）

- 检索是**词面匹配**（IDF 加权 + 长度归一化 + 中文 2–3 字切片），不是语义检索：同义表述、缩写、跨段论证会漏检；中文切片也会让与子问题共享常见词的来源入选（可在 `screening_log.json` 看到每个来源的得分与入选理由，需按引文人工复核相关性）。
- `relation` / `type` 是词表启发式判定，需按引文人工复核；`locator` 的页码依赖 PDF 文本里的分页符或 “Page N” 标记，否则只给段落序号。
- 干预识别是词表匹配（低温等离子体/臭氧/紫外/辐照/超声/热处理/微波/静电场/脉冲光/涂膜-化学浸渍/生物炭/堆肥/熏蒸/气调包装）：未列入词表或写法特殊的干预会记 `unknown`（不降级、保留原判定）；同一来源同时含目标与非目标处理时按“含目标处理组”保留，需按 `intervention_consistency.rows` 与引文人工复核。
- 只用给定来源，不做外部联网；不做定量合并（meta 分析）、不做统计再分析；`gaps` 只表示**给定来源内**的检索边界，不代表领域空白；`bounded_proposal` 只陈述给定来源可支撑的范围与条件。

## 依赖

Python 3 标准库（json/csv/math/re/hashlib/subprocess）；PDF 可选 `pdftotext`（poppler）或 `pypdf`。`reference.md` 有字段表、算法与 v3 契约细节；`examples/` 是合成示例（本地试跑，**不是**官方定测）。
