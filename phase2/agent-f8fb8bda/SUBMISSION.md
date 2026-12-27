# SUBMISSION｜深度研究证据综合 Skill（deep-research-evidence）

## 好任务

**面向的场景**：科研人员给定一批来源材料（常见约 9 篇来源 / 10 条记录：txt/md/html/pdf/json，可带 `records.json` 文献记录表）和一个具体的领域研究问题，要求做“能复核的深度研究”：先立检索与纳排规则、再筛选、每条结论回链到哪一段原文、相互冲突的结论如何并列与解释、研究空白是检索缺口还是凭空判断、整条路径别人能不能按记录重跑。

**输入 → 产出**：`/input` 下 `case.json`（研究问题、`subquestions`、约束、`output_contract`、点名来源）+ `sources/*` + 可选 `records.*` → `/app/output` 下 `protocol.json`（前瞻性协议）、`screening_log.json/.csv`（筛选留痕）、`report.md`（§0 协议与六要点索引 + §1–§10 + §6.1 有界方案）、`result.json`（含 `output_contract` 字段）、`evidence_matrix.csv`、`search_log.json`、`coverage_matrix.csv`、`check_report.json`。

**题面点名的六件事与本题做法**：

| 题面要求 | 本 Skill 的做法 |
|---|---|
| 问题拆解 | 显式子问题优先；否则按 `；/？/与/以及/分别` 拆；只有一句时给 4 个带原句前缀的 facet（对象机制/效应方向与大小/边界条件/局限冲突），每个子问题带 `depends_on` 与 facet 标签；`result.json.six_point_index` 与报告 §0 表逐项给出“要点 → 报告章节 → 产物字段 → 数量 → 说明” |
| 检索覆盖 | **先**写 `protocol.json`（IC1–IC5 / EC1–EC5、检索式规则、top-k、停止条件、判定规则）；再按协议做 IDF 加权 + 长度归一化的词面检索；每条（子问题×来源）的入选/排除决定、得分、排名、原因码写进 `screening_log.json/.csv`；覆盖矩阵逐格 `covered(k)`/`no-hit` |
| 证据回链 | 引文是原文逐字切片，带页/段/小节定位；证据矩阵四要素（文献来源 / 纳排理由 `criteria`+`inclusion_reason` / 比较字段 population·method·condition·outcome / 定位 `locator`+`quote`）；`check_evidence.py` 做两级回链：归一化回链与空白归一后的原样子串回链，`backlink_rate`、`raw_backlink_rate` 均须 1.000，并做“结论 → 证据 → 来源 → 原文”结论级回链 |
| 冲突证据 | 同一子问题同时有 `supports` 与 `opposes` 时自动出比较表（样本/方法/条件/年份/结果原文）+ `sources_support`/`sources_oppose` + `differences` 字段差异 + `conflict_basis`（字段差异 → 非直接矛盾 / 字段缺失 → 无法判定）+ `which_more_credible` + `handling`；报告 §5 逐组写出双方来源、条件/样本/方法差异、哪方更可信、怎么处理，不写“尚存争议” |
| 综合结论 | 每子问题一条结论，标强度（`consistent`/`consistent-negative`/`conflicting`/`context-only`/`none`）并挂 `evidence_ids`、`source_ids`、`citations`（证据/来源/定位）；无证据就写“检索缺口，不能回答”；另出 `bounded_proposal`：可陈述 / 不可陈述 / 条件化引用 / 约束 / 还需什么证据 / `claims_not_made` |
| 研究空白 | 只从覆盖矩阵的检索缺口/单来源/冲突未决推出，每条 gap 带 `scope=given_sources_only`、`basis`（no-hit 来源、命中来源、整行覆盖）、`what_would_resolve`（按 facet 写“还需何种材料/研究”）；不宣称领域空白 |

**不做什么**：不联网补文献、不补造引用或数字；不做定量合并（meta 分析）；不做统计再分析；**不声称全局完整性、新颖性或已完成实验**（`bounded_proposal.claims_not_made` 强制列出，报告扫描越界词）；不声称做过未做的实验。

## 好作品

**入口**：`scripts/run_research.py`（默认 `--input /input --out /app/output --work /app/work`）；核心库 `scripts/research_kit.py`（读源/拆解/协议/检索与筛选/证据/冲突/缺口/结论/六要点/四类不确定性/有界方案/报告/契约合并，纯标准库）；自查 `scripts/check_evidence.py`。

**关键机制（v3）**：

1. **先立规则再筛选**：`build_protocol()` 在 `retrieve()` 之前生成并立即写 `protocol.json`，`change_log` 中 `protocol` 步骤早于 `retrieve`；`screening_log.json` 每行带 `protocol_id`、`rank`、`score`、`decision`、`reason_code`（`SELECTED` / `NO_DISCRIMINATIVE_TERM` / `BELOW_THRESHOLD` / `TOPK_CAP` / `NO_ELIGIBLE_SENTENCE`）与理由；`check_evidence.py` 核顺序、覆盖全部（子问题×来源）格子、included 与证据一一对应。
2. **证据矩阵四要素**：`evidence_matrix.csv` 18 列（evidence_id, subquestion_id, source_id, record_id, year, locator, quote, relation, type, scope, limits, population, method, condition, outcome, criteria, inclusion_reason, score）；每行 `inclusion_reason` 写出得分、来源排名、top-k、跳过的标题/否定句数、引文字数。
3. **冲突并列与解释**：比较表 + 结构化 `differences`（字段/取值）+ `conflict_basis` + `which_more_credible` + `handling`；字段差异不足以解释时明说“无法从给定材料判定哪方更可信”。
4. **研究空白有据可查**：`gaps[]` 的 `basis.coverage_row` 保留整行覆盖，`no_hit_sources` 列出无命中来源；`what_would_resolve` 按子问题 facet（经济性/边界/机制/局限冲突）生成“还需何种材料”，不编造领域空白。
5. **六要点索引 + 四类不确定性 + 有界方案**：`six_point_index` 固定六项；`uncertainty_categories` 分 conflict / bias（选择偏倚、单来源偏倚、未覆盖偏倚、启发式判定偏倚、records 字段缺失导致的报告偏倚、来源类型不均衡）/ gap / undetermined；`bounded_proposal` 给可陈述、不可陈述、条件化引用、约束、还需证据与不可声称项。
6. **干预主体一致性（v3.1，IC6/EC6）**：子问题（或研究问题）给出目标干预（低温等离子体/臭氧/紫外/辐照/超声/热处理/微波/静电场/脉冲光/涂膜-化学浸渍/生物炭/堆肥/熏蒸/气调包装）时，比对 `record.method/title` 与来源标题/摘要/方法句里的来源主干预；主干预明确是另一种处理且正文无目标处理组 → 证据 `relation` 降级 `context`、`screening_log` 记 `context_only/INTERVENTION_MISMATCH`，仍留在证据矩阵可作对照引用，但不进 `supports/opposes/sources_support`；`result.json.intervention_consistency` 与报告 §2.1 逐行留痕，偏倚类不确定性写明。来源含目标处理组（含对照/比较）时保留。
7. **早写骨架 + 容错**：运行第一步写 `status=partial` 骨架 `result.json`；来源读取 txt/md/html（去标签）/json/pdf（`pdftotext` → `pypdf` → `PyPDF2` 回退）；读不出记 `uncertainty` 并写进“无法确定项”；异常保留已完成产物并 exit 0。
8. **两级回链**：`check_evidence.py` 同时输出 `backlink_rate`（去空白/标点归一）与 `raw_backlink_rate`（空白归一 + 行尾连字符接回后的原样子串），另有 `bad_conclusions`（结论引用的证据未回链或来源不在清单）。

**调用与复用**：`python scripts/run_research.py --input <目录> --out <目录> [--question "..."] [--topk 3]`；换一批来源只换 `--input`；`--question` 可在没有 case.json 时手工指定问题。字段与算法细节见 `reference.md`（v3 补充节）。

## 好效果

**本地合成案例（5 个合成来源 + 5 条 records，4 个子问题；见 `examples/`；本地试跑，不是官方定测结果，没有任何官方分数）**：

| 检查 | 结果 |
|---|---|
| 全流程 | `status=success`；拆 4 个子问题（含依赖）；`protocol.json` 先于检索落盘；筛选记录 20 行（included 8 / excluded 12） |
| 检索 | SQ1–SQ3 有命中；SQ4（成本/经济性）**0 命中** → 检索缺口 |
| 证据矩阵 | 8 条（18 列，含纳排理由与比较字段），逐字引文 + 页/段/小节定位 |
| 冲突 | 2 组：SQ1（支持 E1、E3 vs 反对 E2）、SQ2（支持 E5、E6 vs 反对 E4）；双方来源、条件差异（5% NaCl 30 天 / 3.5% NaCl 7 天 vs 厦门海洋大气 12 个月）、哪方更可信（不可简单判定）、处理方式（并列保留、不取单边）齐备 |
| 研究空白 | 3 项：SQ1、SQ2 冲突未决；SQ4 检索缺口（no-hit 5/5，basis 有整行覆盖与 `what_would_resolve`） |
| 结论与方案 | SQ1 conflicting；SQ2 conflicting；SQ3 consistent-negative；SQ4 none；`bounded_proposal` 列出可陈述 3 条、不可陈述 1 条、条件化引用 6 条、约束 4 条、不可声称 4 项 |
| 自查 | `check_evidence.py` → **PASS**（0 问题）：回链 8/8 = 1.000（原样子串 1.000）；六要点 6/6；筛选 20 行；四类不确定性非空；报告 §0–§10 + §6.1 齐全、证据 id 全在表里 |

**v3 对抗用例（仿官方「9 来源 / 10 记录」合成输入，放 `diag/v3_tests/`，本地合成数据，不进提交包）**：

| 用例 | 设置 | 实际结果 |
|---|---|---|
| 主案例（9 源 / 10 记录，`--topk 4`） | 生物炭改良盐碱土冬小麦：产量效应 / 施用量与盐分条件 / pH·电导率 / 经济性 | `status=success`；证据 15（全部逐字回链：归一化 1.000、原样子串 1.000）；筛选 36 行（included 15 / excluded 21：TOPK_CAP 12、BELOW_THRESHOLD 8、NO_DISCRIMINATIVE_TERM 1）；冲突 2 组（SQ1 支持 E1,E3 vs 反对 E4；SQ2 支持 E7,E8 vs 反对 E6；各有 `differences` 3 项、`which_more_credible`、`handling`）；缺口 2 项（冲突未决）；四类不确定性 {conflict 2, bias 3, gap 2, undetermined 1}；六要点 6/6；契约 8/8；`check_evidence.py` PASS |
| 无命中副本 | 把第 4 个子问题换成来源中不存在的英文 TEA 子问题 | SQ4 记「检索缺口」：`no_hit_sources` 9/9、筛选行 `excluded`、结论 `strength=none`/`answerability=not_answerable`、列入 `bounded_proposal.what_cannot_be_stated` 与 `uncertainty_categories.undetermined`；报告写明“给定来源内的检索缺口…不宣称领域空白”；check PASS |
| 旧回归（base + 3 组噪声） | 5 源合成案例 + wrap_hyphen / nbsp_fullwidth / ligature_micro | base 8 证据/2 冲突/3 缺口；wrap_hyphen 9/2/3（v2 修复保持）；nbsp_fullwidth 8/2/3；ligature_micro 8/2/3；全部 check PASS |
| 边界 6 项 | 无来源 / PDF+txt / records.csv / 无 case.json / HTML / 坏 case.json | 6/6 `rc=0` 且 `check_rc=0` |
| 反向铁闸（5 项篡改） | 把 `protocol` 移到 `retrieve` 之后；删一行 screening；伪造引文加“（伪造引文）”；报告追加“全面覆盖所有相关文献”；gap 去掉 `basis.scope` | 5/5 被 `check_evidence.py` 抓到（rc=1）：顺序错误 / 缺（子问题×来源）记录 / 引文回链失败 / 越界表述 / 缺 given_sources_only |
| 多干预对照陷阱（v3.1，6 源：3 篇低温等离子体 + 1 综述 + 纯臭氧 + 纯 UV-C，后两者讨论句写“臭氧/UV-C 与低温等离子体同属…”共享背景词，`--topk 5`） | 子问题问低温等离子体；臭氧/UV-C 来源共享背景词但不是目标干预 | `status=success`；证据 17；筛选 24 行（included 13 / context_only 4）；IC6 match 13 / unknown 0 / **mismatch 4**（SQ1×UV-C、SQ3×臭氧、SQ3×UV-C、SQ4×臭氧）；臭氧/UV-C 证据全部 `relation=context`，`supports` 与 `sources_support` 中 0 个陷阱来源；真正等离子体来源 `p01_plasma_5min_2021`、`p04_review_2020` 留在 supports；`check_evidence.py` PASS |
| 盲测输入复跑（v3.1，DSH 盲测 10 源/5 子问题，默认 topk） | 子问题问低温等离子体；含“臭氧 5 min 处理”对照研究 `s06_ozone_2022`（讨论句出现“等离子体”） | `status=success`；证据 12；SQ1 支持 `s01_plasma_2021` vs 反对 `s02_plasma_2022`；`s06_ozone_2022` 判 mismatch 并降级 `context`（原“病斑降低 30%”不再进 supports），`sources_support ∪ supports = {s01_plasma_2021, s04_review_2020}`；PASS |
| IC6 反向铁闸（2 项篡改） | 把臭氧证据改回 supports 并塞进 SQ1 `sources_support`；删掉臭氧证据的 `intervention` 字段 | 2/2 被 `check_evidence.py` 抓到（rc=1）：`IC6/EC6 违规`、`缺 intervention 字段` |
| 单元回归 | 句切分单元（bullet/表格/换行/连字符）+ v2 噪声对照 | 全过（`diag/v2` 自测仍 PASS） |

**结构对照**：`evidence_matrix.csv`、`coverage_matrix.csv`、`search_log.json`、`screening_log.json`、`protocol.json` 与 `result.json` 字段同源（同一 `run_research.py` 写出）；`examples/example_result.json` 的产物路径已改写为 `/app/output/...` 示意。

**局限（写进报告与 `uncertainty`）**：检索是词面匹配（IDF 加权 + 中文 2–3 字切片），不是语义检索，同义/缩写/跨段论证会漏检，与子问题共享常见词的来源也可能入选（每条入选/排除理由都在 `screening_log.json` 里可查，相关性需按引文人工复核）；干预识别是 14 组词的词典匹配（未列入或写法特殊的干预记 `unknown` 不降级；同一来源兼有目标与非目标处理时按“含目标处理组”保留），需按 `intervention_consistency.rows` 人工复核；`relation`/`type` 是词表启发式；页码依赖 PDF 分页符或 “Page N” 标记；不做 meta 分析；`gaps` 只表示给定来源内的检索边界，不代表领域空白；没有官方对照实验数据，**不报任何官方基准分**。
