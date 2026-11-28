---
name: paper-knowledge-graph-builder
description: 文献知识图谱构建：从一批论文抽取实体（10 类受控类型）与关系（受控词表），逐字证据绑定与回查、别名对齐与合并记录、跨文献冲突清单、图谱四格式导出（CSV/GraphML/JSON-LD/JSON）、四模板查询（实体邻居/关系实例/文档贡献/两跳路径）与增量更新（保留既有编号）。当任务涉及从论文建图谱、实体关系抽取、别名归一、来源绑定、图谱查询或增量合并时触发。不凭常识补全实体，不把共现当关系，不擅自裁决冲突。
---

# 文献图谱构建台（paper KG builder）

把一批论文变成**抽得准、连得对、对得齐、查得到回得去**的带证据图谱。核心机制：**受控 schema + 逐字证据回查 + 别名对齐 + 冲突双边保留**，图谱是证据的索引而不是模型的想象。

## 适用边界

- 适用：单篇或一批论文的实体/关系抽取、别名归一、来源绑定、图谱导出与查询、新论文增量合并。
- 不适用：无文本材料的概念图谱扩展；共现关系；模型记忆里的"领域常识"补全。
- 输入定位：读 `/input/case.json` 与 `/input/task.md`，定位论文材料（PDF→抽取全文文本，每篇一个 `<dockey>.txt` 放语料目录）。无材料 → `blocked`。

## 阶段 0：语料与抽取（脚本 + 模型）

- 每篇论文抽取全文文本存为 `<dockey>.txt`（dockey = 引用键/文件名主干）；
- 模型逐篇抽取为 graph.json 片段（schema 见 `references/schema.md`）：节点（name/type/aliases/source_doc/evidence_quote/loc）+ 边（subject/predicate/object/qualifier/source_doc/evidence_quote/evidence_type/confidence）；
- **抽取纪律**：每个实体必须真实出现于该文；每条边必须能给出逐字证据片段；共现不建边；不确定的 confidence=low 并写 confidence_basis。

**预算规则**：每篇 ≤ 10 次请求（抽取 6-8 + 校验修订 2）；携带 schema 与已有个体表避免重复建点。

## 阶段 1：校验与对齐（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/graph_validate.py work/graph.json <语料目录> --vocab /skills/weekly-skill/references/relations.csv --out work/validate.json
```

八类检查：schema（类型枚举/必填字段）/ verbatim（边证据逐字回查对应文档）/ relation（词表）/ entity_real（节点名或别名须在文档中出现）/ direction（端点存在）/ conflict（同主谓跨文档异宾语 → 双边保留）/ merge_candidate（规范化同形 → 合并候选）。needs_human = verbatim/relation/entity_real/conflict。

## 阶段 2：查询与导出（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/query_graph.py work/graph.json queries.json --out work/answers.json
python3 /skills/weekly-skill/scripts/graph_export.py work/graph.json --outdir /app/output
```

- 查询四模板（entity/relation/document/path2），每个答案带证据片段；查不到如实标 answerable=false + 原因；
- 导出 nodes.csv / edges.csv / graph.graphml / graph.jsonld。

## 阶段 3：增量更新（有新论文时）

```bash
python3 /skills/weekly-skill/scripts/incremental.py work/graph.json work/new_paper_graph.json --out work/graph_merged.json --report work/merge_report.json
```

既有编号保留、别名合并写依据、冲突双边保留——merge_report 四类清单（added/merged/conflicts）进 change_records。

## 阶段 4：交付（必须完成）

`/app/output/`：`graph.json` + 四格式导出 + `queries.json`/`answers.json` + `validate.json` + `merge_report.json`（若有）+ `result.json`（case_id + output_contract + status + uncertainty + change_records）。

**预算兜底**：请求耗尽时交付已抽取并校验的部分图谱，`status: "partial"`，未覆盖文档列入 uncertainty。

## 失败自查清单

- [ ] 每个节点名/别名在其 source_doc 中出现？每条边证据逐字命中？
- [ ] 关系全部在受控词表？共现未建边？
- [ ] 别名合并都有依据？同名不同对象已区分？
- [ ] 冲突双边保留且进了清单？
- [ ] 四个查询模板都有实例与证据？查不到的标了原因？
- [ ] 增量更新保留了既有编号？
