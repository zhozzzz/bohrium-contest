# 使用说明：anchored-paper-notes

## 这个 Skill 做什么

给一篇论文 PDF，产出三样东西：

1. **论文卡片**（paper_card）：研究问题、数据、方法及前提条件、主要发现（数值带单位）、局限——同一个领域的多篇论文可以并排比较。
2. **章节摘要**（section_summaries）：跟随论文自身章节顺序，每章 2–4 句，保留章节间承接关系。
3. **知识点清单**（knowledge_points）：8–15 条可检索条目，处理缩写与同义表述。

每条关键内容都带**锚点**（页码 + 章节 + 段落序号 + 原文逐字 quote），可以用 `verify_anchors.py` 机器校验锚点真实性。

## 调用步骤

```bash
# 1. 提取（零模型请求）
python3 scripts/extract_pdf.py paper.pdf --out work/pages.json
# 2. 章节切分（零模型请求）
python3 scripts/segment_sections.py work/pages.json --out work/sections.json
# 3. 按 references/field_dictionary.md 的模板，由 Agent 阅读 sections.json 填写 work/notes.json
# 4. 锚点机器校验
python3 scripts/verify_anchors.py work/notes.json work/pages.json --out work/notes_review.json
# 5. 按 templates/result.template.json 生成 output/result.json，并导出 notes.md / notes.json
```

## 依赖

- Python 3.9+，无需第三方包即可运行（PyMuPDF / pypdf / pdftotext 三级回退，至少命中一级）。
- 模型请求只发生在阶段 3（填写与复核笔记），预算紧张时先落盘 paper_card 与主要章节摘要。

## 适用范围与限制

- 适用于有文字层的论文 PDF（单栏/双栏均可，双栏按阅读顺序提取后切分）。
- 扫描件、加密 PDF 会被识别并明确报 `blocked`/`scanned`，不产出猜测性内容。
- 章节标题识别依赖字号或编号模式；识别失败时整体按单章节处理并声明不确定性。
- 本 Skill 只做阅读与结构化，不做翻译、不做写作、不做 PPT。

## 失败处理

- 提取失败 → result.json `status: "blocked"` + 原因 + 人工接管建议（如提供 OCR 版本）。
- 部分字段缺失 → 写 `not_reported`，`status: "partial"`。
- 复核发现锚点不实 → 修正或删除该条后再输出。

## 维护信息

版本 1.0（2026-11-25），为玻尔高校挑战赛北化分站赛第一期「文献总结与结构化笔记」题开发。字段字典与锚点格式见 `references/`，输出契约见 `templates/result.template.json`。
