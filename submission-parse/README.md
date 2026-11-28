# 使用说明：paper-structure-parser

## 这个 Skill 做什么

把论文 PDF 解析成带全锚点的结构化结果：**多栏阅读顺序还原**（栏聚类 + 栏内排序 + 跨页接续标记）、页眉页脚剔除（跨页重复短行）、章节层级树（编号深度=层级）、摘要/标题/作者识别、参考文献逐条切分、文字层表格矩阵（跨页续表候选 + Markdown 渲染）、公式行与 (n) 编号抽取、解析质量风险清单。

## 与基础 Agent 的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 顺序 | 按 PDF 原始块序拼接，双栏必串 | 栏聚类后栏内排序，跨页接续显式标记 |
| 页眉页脚 | 混入正文 | 跨页重复短行自动剔除（剔除列表可见） |
| 表格 | 贴一段"看起来像表格"的文本 | 行列矩阵 + 空单元格比例风险 + 跨页续表候选 |
| 核验 | "解析完成" | 每块 page+bbox 锚点；顺序回退/编号缺口/重复块进风险清单 |

## 调用步骤

```bash
python3 scripts/extract_blocks.py paper.pdf --out work/blocks.json
python3 scripts/structure_identify.py work/blocks.json --out work/structure.json
python3 scripts/table_formula_extract.py paper.pdf work/blocks.json --out work/tf.json
python3 scripts/quality_report.py work/blocks.json work/structure.json work/tf.json --out work/quality.json
# 组装 fulltext_ordered.md → output/
```

## 依赖

- Python 3.9+ + PyMuPDF（表格检测用 `page.find_tables`，旧版本无该 API 时表格项如实降级）。
- 零模型请求。

## 输入要求

- 有文字层的 PDF（单/双/多栏均可）；扫描件如实标 image_only。

## 输出契约

- `fulltext_ordered.md`（带块锚注）、`structure.json`、`tables.md/json`、`formulas.json`、`quality.json`、`result.json`。

## 失败处理

- PyMuPDF 缺失 → blocked + 依赖说明；
- 无文字层 → image_only 标注 + 建议外部 OCR；
- 表格抽取失败 → table_not_extracted 标注，不编造矩阵。

## 维护信息

版本 1.0（2026-11-26），为玻尔高校挑战赛北化分站赛第一期「文献文档解析」题开发。
