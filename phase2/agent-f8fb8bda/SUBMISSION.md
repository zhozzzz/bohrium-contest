# SUBMISSION｜深度研究证据综合 Skill（deep-research-evidence，v4 人机协同）

## 好任务

**面向的场景**：科研人员给定一批来源材料（约 8–10 篇文献/记录，txt/md/html/pdf/json，可带 `records.json`）和一个研究问题，要求做“能复核的深度研究”：问题拆成哪些可独立检索的子问题、每条结论能回链到哪一段原文、别人能不能按记录重跑一遍，并且最终综述要真正回答研究问题、而不是只拼模板句。

**分工（v4 的核心）**：`run_research.py` 做确定性的证据底座；**Agent 亲自读证据、写 `synthesis.json` 做语义综合**；`apply_synthesis.py` 校验后回填；`check_evidence.py` 只读验收。  
输入 `/input`（`case.json` + `sources/*` + 可选 `records.*`）→ 输出 `/app/output/report.md`（10 节）、`result.json`（含 `output_contract` 原对象）、`evidence_matrix.csv`、`search_log.json`、`coverage_matrix.csv`、`check_report.json`。

**题面点名的六件事**：

| 题面要求 | v4 的做法 |
|---|---|
| 问题拆解 | 显式子问题优先；否则按 `；/？/与/以及/分别` 拆；仍一句时给 4 个带原句前缀的 facet；每个子问题带 `depends_on` 与 facet |
| 检索覆盖 | IDF 加权 + 长度归一化的词面检索；子问题×来源覆盖矩阵逐格 `covered`/`no-hit`；检索词、命中、去重、停止条件写 `search_log.json` |
| 证据回链 | 引文是原文逐字切片，带页/段/小节定位；`check_evidence.py` 归一化回链，`backlink_rate` 必须 1.000 |
| 冲突证据 | 同一子问题同时有 `supports` 与 `opposes` 时比较表（样本/方法/条件/年份/结果原文）+ 差异来源；Agent 在 §5 补冲突机制分析 |
| 综合结论 | 底座只给模板；**Agent 读证据后写每子问题深度结论**，`apply_synthesis.py` 回填；无证据必须 `none`/不能回答 |
| 研究空白 | 只从覆盖矩阵缺口推出（`检索缺口`/`单来源`/`冲突未决`）；Agent 补 §7 展开，不写“尚待进一步研究” |

**不做什么**：不联网补文献、不补造引用/数字；不做 meta 分析或统计再分析；不声称全局完整性/新颖性；不声称做过未做的实验。

## 好作品

**入口**：`scripts/run_research.py`（只跑一次，生成底座）→ Agent 写 `/app/work/synthesis.json` → `scripts/apply_synthesis.py`（回填一次）→ `scripts/check_evidence.py`（只读验收）。  
核心库 `scripts/research_kit.py` 与 v1 的三个核心脚本保持原逻辑；新增回填脚本见 `scripts/apply_synthesis.py`。

**关键机制**：

1. **确定性证据底座**：早写 partial 骨架；读源、拆解、IDF 检索、逐句引文、覆盖/冲突/缺口、`search_log` 全部可复跑；来源 sha 留痕。
2. **人机分工**：`run_research.py` 的结论是模板句；Agent 必须读 `evidence_matrix` 的 quote/locator，写 `summary`、逐子问题 `text`、合法 `strength`/`evidence_ids`，有冲突写 `conflict_notes`，空白写 `research_gaps_prose`。
3. **安全回填**：`apply_synthesis.py` 先校验 subquestion/evidence id/strength/覆盖，失败 exit 1 且不写文件；成功后只替换 §6、追加 §5/§7，10 个 `##` 标题和 §3 证据表不动；`result.output_contract` 写回原对象。
4. **铁律**：回填后绝不再跑 `run_research.py`；FAIL 只改 `synthesis.json` 后重跑 apply+check，不重做底座。
5. **只读验收**：`check_evidence.py` 只写 `check_report.json`，不改 report/result；验收前后 report/result sha 不变。
6. **契约**：`output_contract` 原对象 + 顶层契约字段保留；result/report 产物路径真实可查。

**调用**：

```bash
python scripts/run_research.py --input /input --out /app/output --work /app/work
python scripts/apply_synthesis.py --out /app/output --input /input --synthesis /app/work/synthesis.json
python scripts/check_evidence.py --out /app/output --input /input
```

## 好效果

**本地合成自测（不是官方定测，没有任何官方分数；见 `diag/v4_tests/` 与 `examples/`）**：

| 用例 | 规模 | 回填后结果 |
|---|---|---|
| 钙钛矿稳定性/界面钝化（跨学科 1） | 9 来源 / 10 记录 / 4 子问题；2 组冲突 | `check_evidence.py` **PASS**、回链 **11/11 = 1.000**、2 冲突、2 缺口；回填后 §6 为 Agent 深结论（含 92% vs 无显著、湿热 vs 光照边界） |
| 肿瘤免疫检查点耐药（跨学科 2） | 9 来源 / 9 记录 / 4 子问题；2 组冲突 + SQ4 无命中 | **PASS**、回链 **8/8 = 1.000**、2 冲突、3 缺口（SQ4 真 no-hit）；`SQ4=strength none/evidence_ids=[]` |
| v1 示例底座回归 | 5 来源 / 5 记录 | **PASS**、回链 8/8；核心三脚本未被破坏 |

**硬断言**（两个跨学科案例均通过）：
- `check_evidence.py` 返回 0、`CHECK PASS`、`ok=true`；check 前后 `report.md`/`result.json` sha256 完全一致（只读）。
- report 10 个 `##` 标题齐全、全部 `| E# |` 证据表行仍在、含 Agent 写的特征句、§6 不再含模板“最强证据：”句。
- `result.conclusions` 文本变成 Agent 稿、`evidence_ids` 合法、`output_contract` 原对象一致、顶层契约键齐全。
- 负向：坏 `synthesis.json`（引用 `E999`）被 `apply_synthesis.py` 拒绝（exit 1），原 result/report sha 不变。
- `check_evidence.py` 的原文回链、冲突/缺口、覆盖矩阵、10 节标题全部由脚本验收；`apply_synthesis` 不触碰证据矩阵。

**边界**：自测全部是**合成来源/合成记录**，没有官方对照实验数据；**不报任何官方基准分**。实际得分取决于官方题面来源与评分，不能由本地 PASS 推断。

**局限**：检索是词面匹配（同义/缩写/跨段会漏检）；`relation`/`type` 是词表启发式；页码依赖分页符或 “Page N”；Agent 综合仍可能过度概括——因此报告保留事实/推断/不确定三分和限定语。
