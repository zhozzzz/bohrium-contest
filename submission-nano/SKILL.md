---
name: nanopub-builder
description: Nanopublication 构建：把论文关键结论拆成单条可判真假的断言（受控关系词表），绑定逐字证据片段与页码定位（机器校验必须回查原文），补齐来源元数据（标题/作者/年份/DOI/arXiv），输出 JSON-LD / TriG / CSV 三格式与质量报告。当任务涉及断言拆解、证据绑定、来源追溯、知识单元导出、Nanopublication 生成或校验时触发。不猜测原文没有的结论，不把整段摘要塞进一个断言。
---

# Nanopublication 构建台（nanopub builder）

把论文关键结论变成**拆得细、对得上、追得回、读得懂**的机器可读断言集。核心机制：**断言模板 + 受控关系词表 + 逐字证据回查**——每条断言的证据片段必须是材料原文逐字子串（脚本校验），主体与对象必须出现在证据中，关系词必须在受控词表内。

## 适用边界

- 适用：单篇论文（或指定段落范围）的结论拆解、证据绑定、来源元数据、三格式导出。
- 不适用：跨文献综述式断言（来源链会混）、图表内数据的猜测性转述（如实标 evidence_type=indirect）。
- 输入定位：读 `/input/case.json` 与 `/input/task.md`，定位论文 PDF/文本与指定结论范围。无材料 → `blocked`。

## 阶段 0：来源元数据（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/extract_source.py paper.pdf --out /app/work/source.json
```

title/authors/year/doi/arxiv/venue；抽不到留 null 不编造，confidence 降档。

## 阶段 1：断言拆解（模型请求，主消耗）

拆解规则（违反会被阶段 2 抓住）：
- **一条一事实**：每条断言 = 主体 + 关系（受控词表 `references/relations.csv`）+ 对象 + 限定条件；含"并且/同时/both...and"的复合句必须拆；
- **保限定**：条件、范围、数据集、比较基线写入 qualifier；全称表述（首次/最优/全部）必须有证据或降格为置信度 low；
- **证据最小充分**：evidence_quote 取支撑该断言的最短原文连续片段（逐字，禁止改写/翻译），evidence_loc 给 page + block/section；
- **直接/间接**：直接证据（原文明说）direct；由图表数据/多处拼合 indirect（必须注明推断依据）；
- **置信度**：high（原文直述+元数据齐）/ medium（直述但链缺字段）/ low（间接或推断），confidence_basis 必填。

**预算规则**：每篇 ≤ 8 次请求（拆解 3-5 + 修订 2-3）；每次携带 source.json 与待拆段落。

## 阶段 2：质量校验（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/claim_quality.py work/claims.json <材料全文文本> --vocab /skills/weekly-skill/references/relations.csv --source work/source.json --out work/quality.json
```

七类检查：granularity（过宽）/ verbatim（证据非逐字）/ sufficiency（主体对象不在证据中）/ relation（词表外）/ provenance（来源链缺失）/ duplicate（归一化重复）/ qualifier_risk（全称无限定）。needs_human 优先 verbatim/sufficiency/relation。

## 阶段 3：导出与交付（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/export_nanopub.py work/claims.json --source work/source.json --outdir /app/output
```

`/app/output/`：`assertions.json`（原始字段）+ `assertions.jsonld` + `assertions.trig` + `assertions.csv` + `source.json` + `quality.json` + `result.json`（case_id + output_contract + status + uncertainty + change_records）。

**修订闭环**：阶段 2 issues → 阶段 1 修订 → 重跑校验，直至 verbatim/sufficiency/relation 三类清零或逐条说明。

## 失败自查清单

- [ ] 每条断言一条事实？复合句已拆？
- [ ] 证据片段全部逐字可回查？主体/对象在证据中？
- [ ] 关系词全部在受控词表？
- [ ] 来源链（title/year/authors/page）齐全？
- [ ] direct/indirect 与 confidence 诚实标注？low 都有 basis？
- [ ] 三格式导出均可被下游解析（CSV 列齐、JSON-LD @context 齐、TriG 语法平衡）？
