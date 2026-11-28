# 使用说明：nanopub-builder

## 这个 Skill 做什么

把论文关键结论拆成 Nanopublication 断言集：一条一事实（受控关系词表 33 项）、证据片段逐字可回查（脚本校验必须命中原文）、来源链完整（标题/作者/年份/DOI/arXiv）、JSON-LD / TriG / CSV 三格式导出 + 七类质量检查报告。

## 与基础 Agent 的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 粒度 | 整段摘要塞进一个"断言" | 复合句强制拆条，并列连词机器检测 |
| 证据 | "见原文" | evidence_quote 必须逐字命中材料，否则 verbatim 违例 |
| 主体 | 经常张冠李戴 | 主体+对象必须出现在证据片段中，脚本校验 |
| 关系 | 自由文本 | 受控词表（increases/outperforms/evaluated-on…33 项），词表外即报警 |
| 导出 | 自定义 JSON | JSON-LD + TriG + CSV，下游程序直读 |

## 调用步骤

```bash
# 0. 来源（零模型请求）
python3 scripts/extract_source.py paper.pdf --out work/source.json
# 1. 拆解（模型 3-8 次，规则见 SKILL.md）→ work/claims.json
# 2. 校验（零模型请求）
python3 scripts/claim_quality.py work/claims.json paper_fulltext.txt --vocab references/relations.csv --source work/source.json --out work/quality.json
# 3. 导出（零模型请求）
python3 scripts/export_nanopub.py work/claims.json --source work/source.json --outdir output/
```

## 依赖

- Python 3.9+，PDF 来源抽取需 PyMuPDF（缺失时改用 .bib 或 metadata.json）。
- 模型请求仅阶段 1 使用。

## 输入要求

- 论文 PDF（或全文文本 + .bib/metadata.json）；
- claims.json 字段契约见 `templates/claim.schema.json`。

## 输出契约

- `assertions.json/jsonld/trig/csv`、`source.json`、`quality.json`、`result.json`。

## 失败处理

- 材料缺失 → blocked；
- 元数据抽不全 → confidence 降档 + missing_fields 列出，不编造；
- 图表数据转述 → evidence_type=indirect + 推断依据。

## 维护信息

版本 1.0（2026-11-26），为玻尔高校挑战赛北化分站赛第一期「Nanopublication」题开发。
