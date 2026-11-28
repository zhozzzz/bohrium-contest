# 使用说明：paper-knowledge-graph-builder

## 这个 Skill 做什么

把一批论文建成带证据的图谱：实体 10 类受控类型、关系 33 项受控词表；每个节点名/别名必须在其来源文档中出现，每条边证据必须逐字回查；别名合并写依据；跨文献冲突双边保留；CSV/GraphML/JSON-LD/JSON 四格式导出；实体/关系/文档/两跳路径四种查询带证据返回；新论文增量合并保留既有编号。

## 与基础 Agent 的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 实体 | 凭常识补全（"Adam 优化器"） | 名称/别名必须命中原文，否则 entity_real 违例 |
| 关系 | 自由文本、方向乱 | 受控词表 + 端点存在性校验 |
| 证据 | "见论文" | 逐字片段回查对应文档，不命中即 verbatim 违例 |
| 别名 | 重复节点 | 规范化归一 + 合并依据记录 |
| 冲突 | 静默二选一 | 双边保留 + 冲突清单，不裁决 |
| 查询 | 口头描述 | 四模板脚本查询，结果带证据，查不到给原因 |

## 调用步骤

```bash
# 0. 语料：每篇论文 → corpus/<dockey>.txt
# 1. 抽取（模型，按 schema.md）→ work/graph.json
# 2. 校验（零模型请求）
python3 scripts/graph_validate.py work/graph.json corpus/ --vocab references/relations.csv --out work/validate.json
# 3. 查询 + 导出（零模型请求）
python3 scripts/query_graph.py work/graph.json queries.json --out work/answers.json
python3 scripts/graph_export.py work/graph.json --outdir output/
# 4. 增量（有新论文时）
python3 scripts/incremental.py work/graph.json work/new_paper.json --out work/graph_merged.json --report work/merge_report.json
```

## 依赖

- Python 3.9+，无第三方依赖。
- 模型请求仅阶段 0 使用。

## 输入要求

- 每篇论文一个全文文本（PDF 先抽取）；dockey 命名稳定；
- 图谱 JSON 契约见 `references/schema.md`。

## 输出契约

- `graph.json` + `nodes.csv`/`edges.csv`/`graph.graphml`/`graph.jsonld`；
- `queries.json`/`answers.json`、`validate.json`、`merge_report.json`、`result.json`。

## 失败处理

- 文档文本缺失 → 该文档边全部 verbatim 标"无法回查"；
- 实体同名不同对象 → 双节点 + disambiguation_note；
- 关系词表外 → relation 违例，需人工确认新词。

## 维护信息

版本 1.0（2026-11-26），为玻尔高校挑战赛北化分站赛第一期「文献知识图谱构建」题开发。关系词表与第九题 Nanopublication 共用。
