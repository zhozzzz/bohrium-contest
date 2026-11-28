---
name: anchored-paper-notes
description: 将单篇学术论文转换为章节对齐、字段齐备、每条结论带来源锚点的结构化笔记（论文卡片 + 章节摘要 + 知识点清单）。当任务要求对论文做文献总结、结构化笔记、论文卡片、章节摘要或知识点提取并保留原文定位时触发。输入为一篇论文 PDF（路径由 case.json 或 /input 目录给出），输出机读 notes.json、人读 notes.md 与 result.json。不处理整篇翻译、PPT 生成和自由写作任务。
---

# 锚定式论文结构化笔记

把一个"给论文、出笔记"的请求，变成可核验的结构化产物：骨架与论文章节对齐、关键字段齐备、每条笔记能按锚点回到原文。

## 适用边界

- 适用：文献总结、结构化笔记、论文卡片、章节摘要、知识点提取、证据定位类任务。
- 不适用：全文翻译、演示文稿生成、论文章节代写——那些在别的 Skill 里做，本 Skill 不抢。
- 输入假设：`/input/` 下有 `case.json`（含 `case_id`，可能含 `output_contract` 与材料路径）和 `task.md`，以及论文 PDF（先 `ls /input` 找 `.pdf` 文件，不要凭标签猜内容）。

## 阶段 0：环境检查（不消耗模型请求）

1. `cat /input/case.json` 与 `cat /input/task.md`：记录 `case_id`、`output_contract` 要求的字段名、材料文件路径。
2. 若存在 `environment/resources.yaml`，读取其中预装的 PDF 工具路径备用。
3. 确认工作目录 `/app/work` 与输出目录 `/app/output` 存在。

## 阶段 1：文本提取（脚本完成，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/extract_pdf.py <PDF路径> --out /app/work/pages.json
```

- 输出 `pages.json`：逐页文本块，含字号信息与页码（1 起始）。
- 脚本自带三级回退：PyMuPDF → pypdf → 系统 `pdftotext`；全部失败时输出明确的 `error` 字段。
- **异常处置**：PDF 加密/权限受限 → 在 `/app/work/status.json` 记 `blocked` 及原因，跳到阶段 4 输出拒答说明；扫描件（几乎无可提取文本）→ 记 `scanned_pdf`，提示需 OCR 工具并在不确定性中声明。

## 阶段 2：章节切分（脚本完成，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/segment_sections.py /app/work/pages.json --out /app/work/sections.json
```

- 基于字号突变与编号标题正则（`1.`、`1.1`、`I.`、`附录` 等）识别章节，保留层级与顺序、章节起始页。
- 识别不出章节时：整篇记为单一章节 `whole_document`，在 `uncertainty` 中声明"章节切分未识别，按全文处理"。

## 阶段 3：结构化笔记（1–2 次模型请求，尽早落盘）

先读 `references/field_dictionary.md`（字段模板与填写规则）和 `references/anchor_format.md`（锚点格式）。

**第一次请求**：按字段模板产出：

1. `paper_card`：研究问题、数据/材料、方法及前提条件、主要发现（关键数值必须带单位）、局限。找不到的字段写 `"not_reported"`，禁止推测。
2. `section_summaries`：对每个识别出的章节写 2–4 句摘要（该章目的 / 方法或论据 / 结果 / 与下一章的承接），不得脱离章节结构写通篇摘要。
3. `knowledge_points`：8–15 条可检索条目（概念、变量、方法、结论），处理缩写与同义表述。

**每条笔记必须携带锚点**：`{"page": <1起始页码>, "section": "<章节路径>", "paragraph": <章节内段序号>, "quote": "<原文逐字前40字>"}`。规则：

- `quote` 必须逐字复制自 `pages.json` 的提取文本（校验方法见 anchor_format.md）；复制不出原文的条目标 `"uncertainty": "anchor_unverified"`。
- 数值、变量名、方法名与结论表述必须与原文一致；原文未报告的内容写 `not_reported`，不得编造。
- 材料内部冲突时，两个说法都记录并标注冲突位置。

先把结果写入 `/app/work/notes.json`（**尽早落盘**，防止预算中断丢失）。若预算充足，可第二次请求做一致性复核（检查锚点 quote 与页码是否匹配、数值是否被改写），复核结论写入 `notes.json` 的 `review` 字段。

## 阶段 4：输出（必须完成）

按 `templates/result.template.json` 生成 `/app/output/result.json`：

- 必含 `case_id`（取自 case.json）、`output_contract` 中列出的**全部字段名**（逐字保留）、`status`（`completed` / `partial` / `blocked`，诚实标注）、`sources`（锚点清单）、`uncertainty`（未报告/无法判断项）、`change_records`。
- 同时输出 `/app/output/notes.md`（人读版，含锚点标注）与 `/app/output/notes.json`（机读版）。

**预算兜底**：剩余模型请求不足时，优先保证 `paper_card` + 主要章节摘要已落盘 `/app/work/notes.json`，并据此生成 `status: "partial"` 的 result.json，说明缺了什么、人工可在哪里接管。

## 失败自查清单

- [ ] result.json 的字段名与 case.json 的 output_contract 完全一致？
- [ ] 每条关键笔记都有 page + quote 锚点，quote 逐字来自提取文本？
- [ ] 所有"找不到"的字段写的是 not_reported 而不是推测？
- [ ] status 与实际完成度一致（partial/blocked 也是合法结果）？
