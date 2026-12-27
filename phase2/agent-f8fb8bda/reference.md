# reference｜输入字段、算法口径、result.json 与常见问题

## 1. 命令行

| 参数 | 默认 | 说明 |
|---|---|---|
| `--input` | `/input` | 输入目录（`case.json`、`sources/`、可选 `records.*`） |
| `--out` | `/app/output` | 产物目录 |
| `--work` | `/app/work` | 临时目录（当前只建目录） |
| `--topk` | `3` | 每个子问题最多取几个来源的证据（每来源 1 条） |
| `--question` | 空 | 覆盖 `case.json`/`task.md` 里的研究问题 |

`check_evidence.py --out <输出> [--input <输入>] [--quiet]`：0 = PASS/PARTIAL，1 = FAIL；结果写 `<out>/check_report.json`（含 `backlink_rate`、`backlink_failed`、`missing_citations`）。

## 2. `case.json` 识别（缺哪个都继续）

| 键 | 用途 |
|---|---|
| `case_id` / `id` | 写进 `result.json.case_id`；缺失用输入目录名 |
| `research_question` / `question` / `topic` / `title` | 研究问题；没有就看 `question.txt` / `task.md` 首行；再没有用来源首行标题并记 `uncertainty` |
| `subquestions` / `questions` / `tasks` | 显式子问题（字符串或 `{text/question/title/prompt}`）；没有则自动拆 |
| `sources` / `documents` / `files` / `paths` | 点名来源路径（相对 `--input`）；否则扫描 `sources/` 与 `--input` 下的 txt/md/html/pdf/json（排除 `case.json`/`records*`/`task.md`/`readme*`/`manifest*`） |
| `records` | 文献记录表（list of dict）；否则读 `records.json` / `records.csv` / `records.tsv` |
| `output_contract` | dict 或 list：每个键都必须出现在 `result.json` |

**来源读取**：txt/md/json（json 取 `text/content/body/abstract/fulltext` 字段，列表则逐条拼接）/ html（去 script/style/标签、还原常见实体）/ pdf（`pdftotext -layout` → `pypdf` → `PyPDF2`）；失败记 `source_failures` 与 `uncertainty`，不算证据。

## 3. 拆解规则

1. 有 `subquestions` 就用；`questions` 多条也用。
2. 否则按 `；;？?` 与 `，以及/并且/同时/另外/分别/且/并/和/与/ versus / vs ` 拆句（片段 ≥4 字）。
3. 仍只得到 1 条时，给 4 条带原句前缀的模板 facet：对象与机制 / 效应与方向 / 比较与边界条件 / 局限与冲突。
4. `depends_on`：SQ3→[SQ1,SQ2]，SQ4→[SQ1,SQ2,SQ3]，SQ5+→[SQ1]。
5. `facet_of(text)` 关键词判定：成本/经济/价格/工艺 → 经济性/可行性；局限/冲突/空白 → 局限与空白；条件/环境/长期/时间/比较 → 边界条件；机制/原因/机理 → 机制；效应/大小/方向/影响 → 效应方向与大小。

## 4. 检索与证据口径

- **检索词**：拉丁词 `[A-Za-z][A-Za-z0-9-]{2,}`（小写、去停用词）+ 中文连续段 2–3 字切片（去含虚词/停用字的切片），去重后取前 60 个（长词优先）。
- **IDF 权重**：`w = (ln((N+1)/(df+1)) + 1) × (1.2 若长度≥3 否则 0.8)`；`df` = 含该词的来源数。
- **判别性词**：`0 < df < N`（只在部分来源出现）；若为空（如只有 1 个来源）回退到 `df > 0` 的词；再空用全部检索词。
- **来源打分**：`Σ w·min(tf,5)`，再除 `sqrt(max(200, 来源字符数))`（长度归一化，短来源不被长文档挤掉）。
- **命中**：score > 0 且 ≥ 0.25×最高分，按分数降序取前 `topk`（候选多取 2 个，取不满就少）。
- **句选择**（每来源每子问题 1 句）：按 `。！？!?；;` 与换行切句，随后**把被 PDF 行包裹切断的片段并回上一片段**（上一片段不以句末标点/冒号结尾、长度 ≥6，且两段都不是标题/编号/题注行、不是 `-`/`*`/`•`/`·` 项目符号或 `|` 表格行；并句时接回行尾连字符断词 `corro-\nsion`→`corrosion`、段内换行→空格；列表/表格项不跨项合并）；跳过 `#` 开头标题行、长度 <12 的碎片、含 `未评估/未考察/未涉及/未报告/not evaluated/…` 的否定句；句内得分 >0；在句内得分 ≥ 0.35×最高句分的句子里取得分最高、再取最长的那句；超过 320 字在词边界截断并加 ` …`。
- **locator**：`p.<页码> / para <段号> / §<最近小节标题>`；页码来自分页符 `\f` 或最近 40 行里的 `Page N` / `p.N`。
- **relation**：先看 `NO_EFFECT`（无显著/无差异/no significant/no effect/…→ `opposes`），再看 `EFFECT`（降低/提高/倍/显著/increase/reduced/…→ `supports`），否则 `context`。
- **type**：句中有数字、`%`、`p<`/`p=`、`n=`、`±`、CI、统计类字样 → `fact`，否则 `inference`。
- **scope / limits**：取该来源对应 record 的 `condition` 或 `population` / `limitation`；空则“原文未单列适用范围（见引文上下文）”/“原文未写明局限”。

## 5. 冲突、缺口与结论

- **冲突组**：同一子问题证据里同时有 `supports` 和 `opposes`；输出 `supports`/`opposes` 的 id、比较表（样本/人群、方法、条件、年份、结果原文）、`explanation`（字段取值不同的项 + “各自成立边界”；若三字段都无可比差异 → 明说不能判定哪方更可信）。
- **缺口**：0 条证据 → `检索缺口`；只有 1 个来源 → `单来源`；有冲突 → `冲突未决`；都没有 → 全局 `检索边界` 一条。
- **结论强度**：同时有支持与反对 → `conflicting`；只有支持（含背景句）→ `consistent`；只有反对（含背景句）→ `consistent-negative`；仅背景 → `context-only`；无证据 → `none`（并写明不能回答）。
- **结论文本**：子问题前 80 字 + 证据条数与 fact/inference 计数 + 最强证据（来源、定位、引文 ≤160 字、relation/type）+ 判定句。

## 6. 产物与 `result.json`

| 文件 | 关键内容 |
|---|---|
| `report.md` | 10 节：拆解表 / 检索计划+检索词 / 证据矩阵表 / 覆盖矩阵 / 冲突比较 / 结论 / 空白 / 事实推断 / 局限 / 复现+来源清单（sha） |
| `result.json` | `case_id, status, question, subquestions[], retrieval_plan[], search_log[], sources[], records[], evidence_matrix[], coverage{sq:{sid:"covered"/"no-hit"}}, conflicts[], gaps[], conclusions[], summary[], artifacts{}, uncertainty[], change_log[]` + 契约字段 + `output_contract_notes` |
| `evidence_matrix.csv` | `evidence_id, subquestion_id, source_id, record_id, locator, quote, relation, type, scope, limits, score`（UTF-8-SIG） |
| `search_log.json` | question、subquestions、retrieval_plan、log（检索词/扫描数/命中/去重/停止条件）、sources（字符数、sha）、source_failures |
| `coverage_matrix.csv` | 子问题 × 来源命中计数 + n_evidence + n_sources_hit |
| `check_report.json` | `ok, issues, notes, backlink_rate, n_evidence, n_backlinked, backlink_failed, n_conclusions, missing_citations, n_conflicts, n_gaps` |

`status`：`success`（有来源且全流程完成）｜`partial`（无来源或异常；骨架 result.json 也是 partial）。

## 7. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `status=partial`，uncertainty 写“没有可读的来源材料” | `--input` 下没有 txt/md/html/pdf/json；确认来源在 `/input/sources` 或 `/input` |
| 证据 0 条，缺口全是“检索缺口” | 问题用了来源里没有的词（词面检索）；在 `case.subquestions` 写来源里的术语，或用 `--question` 换成来源措辞 |
| 来源 PDF 读不出（`pdf-unreadable`） | 环境无 `pdftotext` 且无 `pypdf`；把来源换成 txt/md 或安装其一 |
| 冲突比较表全是“原文未写明” | 输入没有 `records`；提供 `records.json/csv`（source_id 与来源文件名对应）即可填上样本/方法/条件/局限 |
| `check_evidence.py` FAIL “引文回链失败” | 有人手改了 `evidence_matrix.csv`/`result.json` 的 quote；重跑 `run_research.py`（quote 必须是原文切片） |
| 检索词显示很多碎片 | 中文问句没有分词器，切片是 2–3 字 n-gram；报告只列“命中过来源的检索词”，完整列表在 `search_log.json` |
| 来源页数/页码不对 | 页来自 `\f` 或 “Page N” 标记；纯文本无分页时只有 `p.1 / para k` |

## 8. 依赖

Python ≥3.7 标准库；PDF 可选 `pdftotext`（poppler）或 `pypdf`/`PyPDF2`。不依赖 numpy/pandas。


## v3（交接单-076）：前瞻性协议、筛选留痕、证据矩阵四要素、六要点索引、四类不确定性、有界方案

### 1. 产物与写入顺序（`run_research.py`）

1. 骨架 `result.json`（`status=partial`；含 `protocol/screening_log/six_point_index/uncertainty_categories/bounded_proposal` 占位）。
2. 读题 + 拆解 → `build_protocol()` → **立即写 `protocol.json`**，`change_log` 追加 `step="protocol"`（在 `retrieve` 之前）。
3. `retrieve()` 返回 `(search_log, evidence, coverage, screening_log)`；写 `search_log.json`、`screening_log.json`、`screening_log.csv`、`coverage_matrix.csv`、`evidence_matrix.csv`。
4. `find_conflicts()` → `gaps_from_coverage()` → `conclusions_of()` → `build_uncertainty_categories()` → `bounded_proposal()` → `six_point_index()` → `build_report()` → `build_result()` → `merge_contract()`。

### 2. `protocol.json`（`build_protocol`）

键：`protocol_id="PROTO-1"`、`case_id`、`question`、`phase="prospective"`、`registered_before_screening=True`、
`scope{source_scope, sources_in_scope, n_records, year_range_in_records, languages}`、
`inclusion_criteria[IC1..IC5]`、`exclusion_criteria[EC1..EC5]`、`screening_questions[{subquestion_id, subquestion, facet, query_terms_rule, topk}]`、
`decision_rules{coverage_cell, conflict, gap, strength, conclusion, bounded_proposal}`、`stopping_rules[]`、
`claims{claimed[], not_claimed[global completeness, novelty, completed experiments]}`。

### 3. `screening_log.json` / `.csv`

每行（子问题×来源）：`protocol_id`、`subquestion_id`、`source_id`、`rank`（来源得分排名）、`score`（长度归一化得分）、
`best_sentence_score`（仅 included）、`decision`（`included`/`excluded`）、`reason_code`、`criteria`、`evidence_id`、`reason`。
原因码：`SELECTED`；排除 `NO_DISCRIMINATIVE_TERM`（EC3，得分 0 → no-hit）、`BELOW_THRESHOLD`（EC2，<0.25×最高分）、
`TOPK_CAP`（EC2，超出 top-k）、`NO_ELIGIBLE_SENTENCE`（EC4，候选句全为标题/碎片或否定主题）。顶层 `summary{n_rows, n_included, n_excluded, by_reason_code}`。

### 4. 证据矩阵四要素（`evidence_matrix.csv` 18 列）

`evidence_id, subquestion_id, source_id, record_id, year, locator, quote, relation, type, scope, limits, population, method, condition, outcome, criteria, inclusion_reason, score`。
- 文献来源：`source_id` + `record_id` + `year`；定位：`locator`（页/段/小节）+ `quote`（原文逐字切片）。
- 纳排理由：`criteria="IC1,IC2,IC3,IC4,IC5"` + `inclusion_reason`（写出 score、来源排名、top-k、跳过的标题/否定句数量、引文字数）。
- 比较字段：`population/method/condition/outcome`（无 records 时“原文未写明”）。

### 5. 冲突（`conflicts[]` 新增键）

`sources_support`、`sources_oppose`、`differences[{field, field_cn, values, text}]`、`conflict_basis`（字段差异 → 非直接矛盾；或字段缺失 → 无法判定）、
`which_more_credible`、`handling`（并列保留、不取单边）、`explanation`（双方来源与结果 + 差异 + 性质 + 可信度 + 边界）；报告 §5 追加“双方来源 / 实验条件/样本/方法差异 / 冲突性质 / 哪方更可信 / 本报告如何处理”。

### 6. 研究空白（`gaps[]` 新增键）

`scope="given_sources_only"`、`basis{scope, subquestion_id, no_hit_sources, hit_sources, coverage_row, protocol_ref, screening_ref, (conflict)}`、
`what_would_resolve`（按子问题 facet 生成“需何种材料/研究”，不编造领域空白）。报告 §7 逐项打印 no-hit 来源、命中来源与“还要什么才能回答”。
`检索缺口`（无证据）/`单来源`（1 个来源）/`冲突未决`/`检索边界`（全覆盖时）。

### 7. 结论、六要点、四类不确定性、有界方案

- `conclusions[]`：新增 `source_ids`、`citations[{evidence_id, source_id, locator}]`、`answerability`（`answerable` / `not_answerable` / `partial_or_none`）。
- `six_point_index[]`（6 项，顺序固定）：`point`（问题拆解/检索覆盖/证据回链/冲突证据/综合结论/研究空白）、`where_report`、`where_result`、`count`、`detail`。
- `uncertainty_categories{conflict[], bias[], gap[], undetermined[]}`：冲突来自 `conflicts`；偏倚含选择偏倚、单来源偏倚、未覆盖偏倚、测量偏倚（启发式判定）、报告偏倚（records 字段缺失数）、来源类型不均衡；空白来自 `gaps`（标 `given_sources_only`）；无法确定项含 `none/context-only` 结论、无法判定可信度的冲突、“原文未写明”字段数、读取失败来源。
- `bounded_proposal{}`：`proposal_id="BP-1"`、`evidence_base`、`bounded_recommendation`、`what_can_be_stated[]`、`what_cannot_be_stated[]`、`conditions[]`（逐冲突行给条件化引用）、`constraints[]`、`requires_evidence[]`（来自 gaps）、`claims_not_made[]`（含 global completeness / novelty / completed experiments / causal generalization beyond tested conditions）。

### 8. 报告结构（`report.md`）

`## 0. 前瞻性协议（筛选前预注册）与六要点索引`（IC/EC 表、范围、停止条件、六要点对照表）→ `## 1 … ## 10`（同 v2）→ 新增 `### 6.1 受证据边界约束的方案与条件（bounded proposal）`；§2 加筛选记录汇总表；§3 证据矩阵 11 列表（含纳排理由与比较字段）；§5 加冲突解读 5 条；§7 加 basis 与“还要什么”；§9 加四类不确定性。

### 9. `check_evidence.py` v3 闸门

回链：`backlink_rate`（归一化）与 `raw_backlink_rate`（空白归一 + 行尾连字符接回后原样子串）；结论级回链 `bad_conclusions`。
协议：`protocol.json` 字段齐全、`registered_before_screening`、`change_log` 顺序（protocol 早于 retrieve）、`sources_in_scope` 一致。
筛选：行覆盖全部（子问题×来源）、`protocol_id` 一致、included↔证据一一对应、excluded 原因码合法。
证据：每行含 `criteria`/`inclusion_reason`。冲突：`differences/conflict_basis/which_more_credible/sources_support/sources_oppose/handling/explanation`。缺口：`basis.scope=given_sources_only` 与 `what_would_resolve`。
六要点：`six_point_index` 恰好六项且报告表含每个要点；四类不确定性非空；`bounded_proposal` 字段与 `claims_not_made`；报告 §0–§10+§6.1+关键内容齐全；越界词（全面覆盖/首次证明/全球最全/创新性已证实/领域空白已确认/系统性涵盖所有/所有相关文献）直接 FAIL。

### 10. 本地自测（`diag/v3_tests/`，合成数据，无官方分数）

- 主案例（9 来源 / 10 记录，4 子问题，`--topk 4`）：`status=success`，筛选 36 行（included 15），证据 15 条全部回链（归一化 1.000 / 原样子串 1.000），冲突 2 组（双方来源 + 字段差异 + 不可判定哪方更可信 + 处理方式），缺口 2 项（冲突未决），四类不确定性 {conflict 2, bias 3, gap 2, undetermined 1}，六要点 6/6，契约 8/8，`check_evidence.py` PASS。
- 无命中副本（SQ4 换成来源中不存在的英文 TEA 子问题）：SQ4 记 `检索缺口`（no_hit 9/9），结论 `strength=none`，列入 bounded_proposal 的“不可陈述”与 uncertainty 的“无法确定项”，报告写明“给定来源内的检索缺口…不宣称领域空白”。
- 旧回归：base 8 证据/2 冲突/3 缺口、wrap_hyphen 9/2/3、nbsp_fullwidth 8/2/3、ligature_micro 8/2/3；边界 6 项（无来源/PDF+txt/records.csv/无 case/HTML/坏 case）6/6 `rc=0 … check_rc=0`。
- 反向铁闸（篡改副本均被 check 抓到 → rc=1）：`protocol` 移到 `retrieve` 之后（顺序错误）、删一行 screening（缺格子）、伪造引文（回链失败）、报告加“全面覆盖”（越界表述）、gap 去掉 `basis.scope`。


## v3.1（交接单-086 Part B）：干预主体一致性（IC6 / EC6）最小修复

**问题**：词面检索会让“共享背景词但主干预不同”的来源（如低温等离子体子问题命中“臭氧 5 min 处理”对照研究，因讨论句出现“等离子体”）进入 `supports`，进而进入冲突的 `sources_support`，把错误干预当正面支持证据。

**做法（`research_kit.py`）**：

1. 词典 `INTERV_LEX`（14 组规范名：低温等离子体、臭氧、紫外、辐照、超声、热处理、微波、静电场、脉冲光、涂膜/化学浸渍、生物炭、堆肥、熏蒸、气调包装），每组含中文子串与拉丁词（按词边界匹配，`O3/O₃` 单列）；`match_interventions(text)` 返回规范名集合。
2. 目标干预：`match_interventions(子问题文本)`；为空则继承 `match_interventions(研究问题)`（处理“该效应在哪些条件下成立”这类指代式子问题）。
3. 来源主干预 `source_intervention(rec, src)`：取 `record.method`、`record.title`、来源标题行、摘要行及“方法/处理组/对照组/试验设计/实验设计/材料与方法/## 2.”句中的干预词。
4. `check_intervention(target, rec, src)` 三态：
   - `match`：目标/来源有交集；或来源正文有“目标干预处理组”句（含目标词且不含 `INTERV_RELATED` 的关系词：同属/类似/相似/不同于/区别于/而非/相反/相比之下/相比/但/然而/可能不同）。
   - `unknown`：目标干预或来源主干预未识别（不降级，保留原判定）。
   - `mismatch`：两者明确不同且无目标处理组 → 证据 `relation` 强制为 `context`（原方向写入 `inclusion_reason` 备查），`intervention{target, source, status, note}` 随证据输出；`screening_log` 该行 `decision="context_only"`、`reason_code="INTERVENTION_MISMATCH"`、`criteria` 含 `IC6`；`screening_log.json.summary.n_context_only` 单列；该证据仍留在证据矩阵/覆盖矩阵/报告 §3，可作对照条件引用，但不进 `supports`/`opposes`、不进 `sources_support`/`sources_oppose`、不会单独形成冲突。
5. 协议：`inclusion_criteria` 增 `IC6`、`exclusion_criteria` 增 `EC6`、`decision_rules.intervention` 写规则；证据 `criteria` 变为 `IC1..IC6`（`context_only` 行同）。
6. `result.json` 增 `intervention_consistency{rule, n_checked, by_status, n_match, n_unknown, n_mismatch, rows[{subquestion_id, source_id, evidence_id, target, source, status, arm_mention, note}]}`；`uncertainty_categories.bias` 在 `n_mismatch>0` 时追加“干预主体不一致”条目（含子问题×来源与两方干预）。
7. 报告 §2 增 `### 2.1 干预主体一致性（IC6 / EC6）`：规则、mismatch 表（子问题/来源/证据/目标干预/来源主干预/处理）与计数（无 mismatch 时写明已检查条数）；§3 文案改为“对应协议 PROTO-1 的 IC1–IC6 / EC1–EC6”。

**`check_evidence.py` 新闸门**：

- 每条证据 `criteria` 必须含 `IC6` 且带 `intervention` 对象；`status=mismatch` 的证据若 `relation` 仍是 `supports/opposes` → FAIL。
- 任何冲突的 `sources_support` 含 mismatch 来源、或 `supports` 含 mismatch 证据 → FAIL（报 `IC6/EC6 违规`）。
- `screening_log` 允许 `decision=context_only`（必须 `reason_code=INTERVENTION_MISMATCH`，且指向存在的证据 id）；证据必须能追到 `included` 或 `context_only` 行。
- 报告必须含 `干预主体一致性（IC6 / EC6）`；`check_report.json` 新增 `n_screening_context_only`、`n_intervention_mismatch`，打印行加 `context_only` 与 `IC6 mismatch` 计数。

**本地测试（`diag/v3_tests/`，合成数据）**：

- 陷阱输入 `input_trap`（6 源：3 篇低温等离子体 + 1 综述 + 纯臭氧 t05 + 纯 UV-C t06，后者讨论句写“臭氧/UV-C 与低温等离子体同属…”共享背景词；4 子问题，`--topk 5`）：`status=success`、证据 17、筛选 24 行（included 13 / context_only 4）、IC6 match 13 / unknown 0 / mismatch 4（SQ1×t06、SQ3×t05、SQ3×t06、SQ4×t05）；臭氧/UV 证据全部 `relation=context`，`supports` 与 `sources_support` 中 0 个陷阱来源；真正等离子体来源 `p01_plasma_5min_2021`、`p04_review_2020` 留在 supports；`check_evidence.py` PASS。
- DSH 盲测输入复跑（`blindtest_v3_by_dsh/input`，10 源 5 子问题，默认 topk）：`status=success`；证据 12；SQ1 支持 `s01_plasma_2021` vs 反对 `s02_plasma_2022`；`s06_ozone_2022` 判 mismatch（SQ1 E3，原“病斑降低 30%”的 supports 已降级 context），不在 `sources_support`；`sources_support ∪ supports = {s01_plasma_2021, s04_review_2020}`；PASS。
- 反向铁闸：把臭氧证据改回 supports 并塞进 SQ1 `sources_support/supports` → FAIL（IC6/EC6）；删掉臭氧证据的 `intervention` 字段 → FAIL（缺 intervention 字段）。
- 旧回归：主案例 9 源/10 记录 15 证据/2 冲突/2 缺口（mismatch 0）；无命中副本 SQ4 检索缺口；base 8/2/3、wrap_hyphen 9/2/3、nbsp_fullwidth 8/2/3、ligature_micro 8/2/3；边界 6/6；v2 自测仍 PASS。
