---
name: paper-structure-parser
description: 文献 PDF 结构化解析：版面块抽取 + 多栏阅读顺序还原 + 页眉页脚剔除、章节层级（标题树/摘要/参考文献）识别、文字层表格矩阵提取（含跨页续表候选与 Markdown 渲染）、公式行与公式编号抽取、解析质量可核验报告（锚点完整性/顺序合理性/编号缺口/稀疏表格风险）。当任务涉及 PDF 转结构化文本、双栏阅读顺序修正、表格结构还原、章节层级识别、公式提取，或给出论文 PDF 要求可回查的解析结果时触发。不做 OCR 猜测，读不出的部分如实标注。
---

# 文献解析器（paper structure parser）

把一份论文 PDF 解析成**每个结果都能指回页码与区块**的结构化产物：阅读顺序正确的正文流、章节层级树、摘要、参考文献条目、表格矩阵、公式行。核心机制：**几何版面分析 + 全锚点输出 + 质量风险清单**，不猜、不补、不乱序。

## 适用边界

- 适用：有文字层的论文 PDF（单栏/双栏/多栏）；章节结构识别；表格矩阵提取；公式与编号定位。
- 不适用：扫描版 OCR 猜测（如实标 image_only，可接外部 OCR 后仍用本套结构工具）；图表科学内容理解。
- 输入定位：读 `/input/case.json` 与 `/input/task.md`，定位 PDF 文件。找不到 → `blocked`。

## 阶段 0：版面抽取与阅读顺序（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/extract_blocks.py paper.pdf --out /app/work/blocks.json
```

- 块级抽取（PyMuPDF dict，含 bbox/字号/字体）→ 跨页重复短行判页眉页脚剔除 → x 中位数聚类判栏 → 栏内 y 排序 → 跨页续接标记（continuation_of）；
- 每个块带 `id(B0001) + page + bbox` 锚点；`coverage` = 剔除页眉页脚后字符占比。

## 阶段 1：结构与公式表格（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/structure_identify.py work/blocks.json --out work/structure.json
python3 /skills/weekly-skill/scripts/table_formula_extract.py paper.pdf work/blocks.json --out work/tf.json
python3 /skills/weekly-skill/scripts/quality_report.py work/blocks.json work/structure.json work/tf.json --out work/quality.json
```

- `structure_identify.py`：title（第一页最大字号）/authors/abstract/章节树（编号深度 = 层级，H1-H3）/参考文献逐条切分，每节带 block id 范围；
- `table_formula_extract.py`：PyMuPDF find_tables → 行列矩阵 + Markdown；行尾 (n) 或数学符号密度的独立行判公式，提取公式编号；
- `quality_report.py`：锚点完整性、阅读顺序页码回退检查、重复块、公式编号缺口、稀疏表格风险——全部带 block id 可回查。

## 阶段 2：正文流组装（脚本 + 可选模型）

按 `reading_order` 输出 `fulltext_ordered.md`：
- 每块前插锚注 `<!-- B0123 p3 [x0,y0,x1,y1] col1 -->`（可折叠，不影响阅读）；
- 章节标题按 structure.json 的层级树转为 Markdown 标题；续接块之间不空行；
- 表格与公式在正文原位插入 `[[TABLE p2t1]]` / `[[FORMULA B0045 #2]]` 占位并附全文末附录。

**预算兜底**：以上全部零模型请求；若 case 要求问答/摘要，用剩余预算做（每问 ≤4 次请求），答案必须引用 `[[Bxxxx]]` 锚点。

## 阶段 3：交付（必须完成）

`/app/output/` 下：

1. `fulltext_ordered.md`：阅读顺序修正后的全文（含锚注）；
2. `structure.json`：标题树/摘要/参考文献（每节 block 范围）；
3. `tables.md` + `tables.json`：表格矩阵与 Markdown；
4. `formulas.json`：公式行 + 编号 + 锚点；
5. `quality.json`：风险清单（image_only 页、顺序回退、编号缺口、稀疏表格）；
6. `result.json`：`case_id` + output_contract 全部字段 + status + uncertainty（未决风险）。

## 失败自查清单

- [ ] 每块/节/表/公式都有 page（+bbox）锚点？
- [ ] coverage ≥ 0.9？页眉页脚剔除列表可见？
- [ ] 阅读顺序页码回退已解释（跨栏归并 or 人工复核）？
- [ ] 公式编号缺口、稀疏表格已列入风险而非静默？
- [ ] image_only 页如实标注并给处置建议？
- [ ] 未猜测任何读不出的字符？
