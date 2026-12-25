# SUBMISSION｜深度研究证据综合 Skill（deep-research-evidence）

## 好任务

**面向的场景**：科研人员给定一批来源材料（9 篇左右文献/记录，txt/md/html/pdf/json，可带 `records.json` 文献记录表）和一个研究问题，要求做“能复核的深度研究”：问题拆成哪些可独立检索的子问题、每条结论能回链到哪一段原文、别人能不能按记录重跑一遍。

**输入 → 产出**：`/input` 下 `case.json`（研究问题、`subquestions`、约束、`output_contract`、点名来源）+ `sources/*` + 可选 `records.*` → `/app/output` 下 `report.md`（10 节）、`result.json`（含 `output_contract` 字段）、`evidence_matrix.csv`、`search_log.json`、`coverage_matrix.csv`、`check_report.json`。

**题面点名的六件事与本题做法**：

| 题面要求 | 本 Skill 的做法 |
|---|---|
| 问题拆解 | 显式子问题优先；否则按 `；/？/与/以及/分别` 拆；只有一句时给 4 个带原句前缀的 facet（对象机制/效应方向与大小/边界条件/局限冲突），每个子问题带 `depends_on` 与 facet 标签 |
| 检索覆盖 | IDF 加权 + 长度归一化的词面检索；子问题×来源覆盖矩阵逐格标 `covered(k)`/`no-hit`；检索词、命中所取来源数与分数、去重、停止条件全程写进 `search_log.json` |
| 证据回链 | 引文是原文逐字切片，带页/段/小节定位；`check_evidence.py` 归一化后逐条回链，`backlink_rate` 必须 1.000 |
| 冲突证据 | 同一子问题同时有 `supports` 与 `opposes` 时自动出比较表（样本/方法/条件/年份/结果原文）+ 差异来源与“各自成立边界”；字段缺就写“原文未写明” |
| 综合结论 | 每子问题一条结论，标强度（`consistent`/`consistent-negative`/`conflicting`/`context-only`/`none`）并挂证据 id 列表；无证据就写“检索缺口，不能回答” |
| 研究空白 | 只从覆盖矩阵的缺口推出（`检索缺口`/`单来源`/`冲突未决`），不写“尚待进一步研究”式套话 |

**不做什么**：不联网补文献、不补造引用或数字；不做定量合并（meta 分析）；不做统计再分析；不声称全局完整性/新颖性；不声称做过未做的实验。

## 好作品

**入口**：`scripts/run_research.py`（默认 `--input /input --out /app/output --work /app/work`）；核心库 `scripts/research_kit.py`（读源/拆解/检索/证据/冲突/缺口/结论/报告/契约合并，纯标准库）；自查 `scripts/check_evidence.py`。

**关键机制**：

1. **早写骨架 `result.json`**：运行第一步就写 `status=partial` 的骨架（`case_id` + `output_contract` 占位），后面覆盖成终版；任何异常都保留已完成产物并 exit 0 —— 900 s / 64 次请求预算被耗尽时仍有可交文件。
2. **检索可复跑**：`search_log.json` 记每个子问题的检索词（按 IDF 权重取前 14 个展示）、扫描来源数、命中来源与分数、`dedup` 策略、失败列表、`stop_condition`；来源带 `sha256[:12]`。
3. **证据结构**：`evidence_id / subquestion_id / source_id / record_id / locator / quote / relation / type / scope / limits / score` 十列，其中 `quote` 是原文切片，`relation` 由 NO_EFFECT/EFFECT 词表判定，`type` 看数字/统计标记，`scope`/`limits` 来自 records 字段。
4. **冲突比较**：比较表列出来源、方向、样本/人群、方法、条件、年份、结果原文；差异来源用字段差异生成（字段相同或缺失就明说“不能判定哪方更可信”）。
5. **契约合并**：`output_contract` 的 dict/list 键按名字指到真实字段（report/evidence_matrix/search_log/subquestions/conclusions/conflicts/gaps/uncertainty/…），认不出的写“见 report.md 与 result.json 对应字段”并列 `output_contract_notes`。
6. **来源读取容错**：txt/md/html（去标签）/json（取 text 字段）/pdf（`pdftotext` → `pypdf` → `PyPDF2` 逐级回退）；读不出的记 `uncertainty`，不编造其内容。

**调用与复用**：`python scripts/run_research.py --input <目录> --out <目录> [--question "..."] [--topk 3]`；换一批来源只换 `--input`；`--question` 可在没有 case.json 时手工指定问题。字段与算法细节见 `reference.md`。

## 好效果

**本地合成案例（5 个合成来源 + 5 条 records，1534 字符，4 个子问题；见 `examples/`；本地试跑，不是官方定测结果，没有任何官方分数）**：

| 检查 | 结果 |
|---|---|
| 全流程 | `status=success`；拆 4 个子问题（SQ3 依赖 SQ1–SQ2，SQ4 依赖前三） |
| 检索 | SQ1 命中 3 来源（s01 2.0、s03 1.0、s02 0.8）；SQ2 命中 3 来源；SQ3 命中 2 来源；SQ4（成本/经济性）**0 命中** → 检索缺口 |
| 证据矩阵 | 8 条，逐字引文 + 页/段/小节定位 + relation + type + scope + limits |
| 冲突 | 2 组：SQ1（支持 E1、E3 vs 反对 E2）、SQ2（支持 E5、E6 vs 反对 E4）；比较表说明条件差异（5% NaCl 30 天 / 3.5% NaCl 7 天 vs 厦门海洋大气 12 个月）与成立边界 |
| 研究空白 | 3 项：SQ1、SQ2 冲突未决；SQ4 检索缺口（5 个来源中 0 命中） |
| 结论 | SQ1 conflicting；SQ2 conflicting；SQ3 consistent-negative（E7 背景 + E8 无显著差异）；SQ4 none（不能回答） |
| 自查 | `check_evidence.py` → **PASS**：回链 8/8 = 1.000；结论 4 条全挂证据；冲突/缺口/覆盖矩阵合法；报告 10 节齐全、证据 id 全在表里 |

**边界测试（6 个本地用例，全部 exit 0）**：无来源（只有 case.json）→ `partial` + CHECK PARTIAL；PDF（matplotlib 生成）+txt 混合来源 → success，4 条证据全回链；`records.csv`（替代 json）→ success；无 `case.json`（只有 sources/）→ success（用来源首行标题当问题并在 `uncertainty` 写明）；HTML 来源 → success；坏 `case.json` → success。

**句切分 v2 噪声压力测试（本地合成来源 + 冻结包/改后包各跑一遍，非官方评测，无任何官方分数）**：

| 噪声（同一批合成来源） | 冻结版：证据/冲突/缺口；支持/反对/背景 | v2：证据/冲突/缺口；支持/反对/背景 |
|---|---|---|
| 无（原始） | 8/2/3；4/3/1 | 8/2/3；4/3/1（与冻结版一致） |
| 换行 + 行尾连字符断词 | 9/**0/1**；1/0/8 | **9/2/3；4/3/2** |
| NBSP + 全角标点 | 8/2/3；4/3/1 | 8/2/3；4/3/1 |
| 连字 ﬁ/ﬂ + µ | 8/2/3；4/3/1 | 8/2/3；4/3/1 |

四组 `check_evidence.py` 均 PASS、回链率 100%（8/8 或 9/9）。旧 `sentences()` 在单个换行处切句，PDF 行包裹把句子截半，极性词表失配、`opposes` 消失、冲突组 2→0、缺口 3→1，而 `check_evidence` 只核引文回链仍 PASS；v2 把被行包裹切断的片段并回上一句（接回行尾连字符断词、段内换行→空格），列表/表格/标题行不跨项合并——同一测试里 `-`/`*`/`•` bullet 与 `|` 表格行各切成独立句子、英文与中文行包裹正文各并回 1 句。测试数据与脚本在 `diag` 内（本地合成，未进提交包），不声称任何官方增益数字。

**结构对照**：`evidence_matrix.csv`、`coverage_matrix.csv`、`search_log.json` 与 `result.json` 字段同源（同一 `run_research.py` 写出）；`examples/example_result.json` 的产物路径已改写为 `/app/output/...` 示意。

**局限（写进报告与 `uncertainty`）**：检索是词面匹配不是语义检索，同义/缩写/跨段论证会漏检；`relation`/`type` 是词表启发式；页码依赖 PDF 分页符或 “Page N” 标记；不做 meta 分析；没有官方对照实验数据，**不报任何官方基准分**。
