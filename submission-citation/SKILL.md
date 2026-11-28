---
name: citation-guardian
description: 对学术稿件做引用管理：文献库解析与去重（可解释合并判据）、正文引用编号连锁更新、GB/T 7714 与 APA 格式渲染、DOI 形态与正文—文献表一致性校验。当任务涉及参考文献整理、引用编号、文献去重、引文格式转换、引用核验，或给出 .bib / RIS / 文献列表 + 稿件要求同步时触发。不处理润色、翻译、从零写作。
---

# 引用管家（citation guardian）

把"稿件 + 文献库"变成编号连续、条目不重复、格式合规、每条引用可回溯的成品，并且**每一步合并与重排都带理由**。

## 适用边界

- 适用：参考文献格式整理、编号重排、去重合并、BibTeX/GB/T 7714/APA 转换、引用核验。
- 不适用：文本润色、全文翻译、内容问答。
- 输入定位：先读 `/input/case.json` 与 `/input/task.md`，确认稿件文件、文献库文件（.bib / .ris / 纯文本列表）、目标格式（默认 GB/T 7714—2015 顺序编码制）与引用样式（数字 / 著者-出版年 / LaTeX key）。找不到文件 → `blocked` 并说明。

## 阶段 0：解析（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/parse_bibliography.py <文献库文件> --out /app/work/entries.json
```

支持 BibTeX（`@article{}` 等全部类型，字段不敏感）与纯文本编号列表（`[1] 作者. 题名[J]. 来源, 年.`）两种输入。输出统一字段：`key, title, authors(list), year, venue, doi, arxiv, type, lang, raw`。DOI 与 arXiv 号用正则从任意字段抽取；年份缺失记 `null`。

## 阶段 1：去重与归并（脚本，判据可解释）

```bash
python3 /skills/weekly-skill/scripts/dedupe_and_sync.py /app/work/entries.json <稿件文件> --out /app/work/synced.json
```

**合并判据（按优先级，全部满足才合并，理由写入 `merge_reason`）**：

1. DOI 相同 → 合并（强判据）；
2. arXiv 号相同 → 合并，并保留正式版字段（venue 非空者优先）；
3. 规范化标题相似度 ≥ 0.90 **且** 第一作者姓相同 **且** 年份差 ≤ 1 → 合并；
4. 其他情况一律不合并，只标记 `possible_duplicate` 供人工判断。

字段合并策略：逐字段取"更完整"的值（DOI/venue/页码非空优先），不丢弃任何来源，被合并条目的原 key 保留在 `aliases` 中，正文引用不受影响。

## 阶段 2：正文—文献表同步（脚本）

`dedupe_and_sync.py` 同时完成：

- 识别正文引用标记：LaTeX `\cite{key}` / 数字 `[n]` / 著者-出版年 `(Author, Year)` 三种模式自动检测（票数最高者为当前样式，同文混用在样式后标 `+mixed`）；
- 数字模式编号映射：文献库为编号列表解析产物时按 `ref{n}` 键对应；文献库为 BibTeX 时回退为"条目顺序 = 原始编号 [1..N]"，越界编号列入 `unresolved_markers`；
- **连锁重排**：按首次出现顺序重新编号，正文标记、文末列表、图表注同步更新（数字模式直接改写正文；key 模式输出"建议顺序"不重写 key；著者-出版年输出核对表）；
- 一致性报告：未解析的引用标记、未被引用的条目、编号断档、DOI 形态校验（`10.\d{4,9}/\S+`，离线无法解析时标 `doi_unresolved_offline`）、key 冲突。

## 阶段 3：论断—文献匹配核验（1 次模型请求）

Agent 逐条阅读文献库的 `title/venue/abstract`（若有）与正文引用点的上下文句，输出 `match_report`：

- `supported`：文献主题与引用句论断相符（依据写入 `evidence`：来自条目哪个字段）；
- `partial`：文献相关但不直接支撑该句（说明差距）；
- `insufficient`：条目元数据不足（无摘要/无全文），无法判断——**如实标注，禁止编造核验结论**；
- `mismatch`：明显不相关，建议人工复核。

## 阶段 4：格式渲染（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/render_formats.py /app/work/synced.json --style gb7714 --out /app/output/references_gb7714.txt
python3 /skills/weekly-skill/scripts/render_formats.py /app/work/synced.json --style apa7 --out /app/output/references_apa7.txt
```

GB/T 7714—2015 顺序编码制与 APA 7 两种渲染，文献类型标识 `[J]/[C]/[M]/[D]/[EB/OL]` 按条目字段推断（见 `references/format_spec.md`）。中英文混排按条目 `lang` 分别套用标点规则。

## 阶段 5：输出（必须完成）

`/app/output/` 下：

1. `result.json`：`case_id` + output_contract 全部字段 + `status` + `uncertainty` + `change_records`；
2. `manuscript_synced.txt`：编号已更新的正文（数字模式）；
3. `references_formatted.txt`：目标格式文献表；
4. `citation_report.json/.md`：合并记录（含理由）、一致性检查结果、match_report、未解决项。

**预算兜底**：请求不足时跳过阶段 3（match_report 记 `not_run` + 原因），其余脚本产物照常输出，`status: "partial"`。

## 失败自查清单

- [ ] 每条正文引用标记都能解析到条目？每个条目都被引用或显式标 `uncited`？
- [ ] 合并都带 `merge_reason`，高风险合并（仅标题相似）是否已降级为 possible_duplicate？
- [ ] 数字模式正文与列表编号严格一致、连续？
- [ ] match_report 没有编造？insufficient 条目是否如实标注？
