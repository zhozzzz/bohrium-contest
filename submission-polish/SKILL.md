---
name: conservative-academic-polish
description: 对学术稿件进行中英文语言润色，交付"润色后完整文本＋逐句修改说明"，并自动校验限定强度、数据单位、引用编号与术语一致性不被改动。当任务要求润色、修改、校对学术文本（摘要、段落、章节、审稿回复、中英互译后的稿件）并保留修改记录时触发。不处理从零写作、翻译整篇、文献笔记类任务。输入为 case.json / task.md 指定的稿件文本（Markdown、LaTeX 或纯文本）。
---

# 保守式学术润色（conservative academic polish）

润色的第一原则是**没改坏**：原意、限定强度、数据、单位、引用编号、图表指向在润色前后逐字守恒；第二原则是**讲得清**：每一处修改都有原文、改文、类型、理由。

## 适用边界

- 适用：学术文本的语言润色/校对/改写，含中英双语稿件；输入可能是纯文本、Markdown 或 LaTeX 片段。
- 不适用：从零写作、整篇翻译、内容问答——触发前先看 task.md 是否要求"润色/修改/校对/polish/edit"。
- 输入定位：先 `cat /input/case.json` 与 `cat /input/task.md`，从中找到稿件文件路径或内嵌文本、目标文体（期刊论文/学位论文/基金/审稿回复/英文摘要）、语言方向与任何术语表。不要凭文件名猜内容。

## 阶段 0：保护性预处理（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/protect_and_segment.py <稿件文件> --out /app/work/units.json
```

脚本会锁定以下元素为**不可编辑占位符**（`⟦P0⟧`、`⟦P1⟧`…）：

- LaTeX 行内/行间公式（`$...$`、`$$...$$`、`\[...\]`）、`\cite{...}`、`\ref{...}`、`\label{...}`；
- 数字与单位（`3.5 mm`、`98.2%`、`10^4`、`±` 组合）、版本号、模型名中的数字；
- 图表指向（`Figure 3`、`Fig. 2(a)`、`Table 1`、`图 3`、`表 2`）；
- URL、DOI、邮箱、代码块。

随后把可编辑文本切成句子单元（保留段落归属与占位符位置）。**稿件缺文件或为空** → status 记 `blocked` 并说明，跳到阶段 4。

## 阶段 1：术语表构建（脚本为主）

`protect_and_segment.py` 同时输出初筛术语候选：重复出现 2 次以上的多词技术短语、缩写及其首次出现位置。Agent 通读后按 `references/style_guide.md` 的术语表格式确定**唯一标准形**（大小写、连字符、中英对应、缩写首次出现形式），写入 `/app/work/term_table.json`。task.md 自带术语表时以它为准并合并。

## 阶段 2：最小编辑改写（1 次模型请求）

按 `references/style_guide.md` 的分句级编辑策略，对 units.json 中的**可编辑句子**逐句处理：

- 只改六类问题：语法句法错误、搭配与用词错误、标点、长句切分、语域不符（口语化/宣传化/绝对化）、中式英语与直译腔。
- **不得**：改动占位符内容；替换专业术语（用术语表标准形）；增强或削弱限定词（may/might/suggest/提示/可能/有望 等强度守恒，见 style_guide.md 限定词映射表）；改变否定范围、因果与相关性的表述；调整数据、单位、引用编号。
- 对拿不准的句子，保留原文并在 change_log 里标 `type: "kept_uncertain"` + 理由。

输出 `/app/work/edits.json`，逐条：`{unit_id, paragraph, original, revised, type, reason}`，`type` 取值见 style_guide.md 的修改类型表（grammar / collocation / punctuation / sentence_split / register / chinglish / terminology / kept_uncertain）。

## 阶段 3：守恒校验（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/conservation_check.py /app/work/edits.json --out /app/work/conservation.json
```

自动检查并产出报告：

1. **占位符守恒**：每个 ⟦Pn⟧ 在改后文本中逐字存在、顺序一致、数量相等；
2. **数值与引用守恒**：从原文抽取的所有数字/单位/引用标记，改后必须一一对应；
3. **限定强度守恒**：逐句比对限定词映射表，强度只允许按映射等价替换，不允许升级（might→must）或消失；
4. **术语一致性**：改后全文所有术语出现处必须等于术语表标准形。

检查失败的条目自动**回退为原文**并在 change_log 中记 `type: "auto_reverted"` + 失败原因。这一步的结果直接写入 conservation.json，是"可核验性"的证据。

## 阶段 4：审校回读（1 次模型请求，可选）

预算允许时，通读改写后全文，专查三类残余问题：术语是否仍有漂移、限定强度是否仍有偏移、改后句子之间逻辑连接是否通顺。发现问题直接修正 edits.json 并追加记录。预算不足则跳过，在 uncertainty 中声明"未做二审"。

## 阶段 5：输出（必须完成）

生成 `/app/output/` 下四个文件：

1. `result.json`：`case_id` + output_contract 全部字段 + `status` + `uncertainty` + `change_records`；
2. `polished.txt`：润色后完整文本（占位符已还原为原内容，可直接使用）；
3. `change_log.json` / `change_log.md`：逐句修改说明（原文→改文→类型→理由），含 auto_reverted 与 kept_uncertain 条目。

**预算兜底**：请求不足时，优先保证 polished.txt（即使只完成了部分句子的润色）+ partial 的 change_log + status 为 `partial` 的 result.json，说明未完成范围与人工接管点。

## 失败自查清单

- [ ] polished.txt 中所有公式、引用、数字单位与原文逐字一致（conservation.json 全部通过）？
- [ ] change_log 每条都有 original / revised / type / reason 四要素？
- [ ] 术语表确定且全文统一？限定词没有升级或消失？
- [ ] result.json 字段名与 output_contract 完全一致，status 诚实？
