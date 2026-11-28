---
name: bilingual-paper-translator
description: 学术文献中英双语对照翻译：逐页抽取与语义分段（段号与原文一一对应）、公式/引用/图表编号锁定保护、术语表驱动的全篇译名一致、逐段翻译与段落级双语对照、数字/单位/否定/术语六维机器核验并给出需人工确认清单。当任务涉及论文翻译、双语对照、术语一致性、长文分段续译、译文核验，或给出学术 PDF/文本与术语表要求产出可核验译文时触发。不处理摘要式改写、不做无原文依据的编译。
---

# 双语论文翻译台（bilingual paper translator）

把一篇真实学术文献变成**段段可指回原文、术语全篇一致、数字公式引用逐项可核验**的双语对照成品。核心原则：先锁定、再翻译、后核验；每一句译文都能给出段号与依据。

## 适用边界

- 适用：英文学术文献（PDF 或纯文本）译成中文并产出段落级双语对照；术语表驱动的译名统一；译文质量机器核验。
- 不适用：脱离原文的摘要/编译；不做 OCR（扫描件如实降级处理，见失败分支）。
- 输入定位：读 `/input/case.json` 与 `/input/task.md`，确认材料文件（PDF/txt/md/tex）、已有术语表（若有）、目标范围（全文或指定段落区间）。找不到材料 → `blocked` 并说明。

## 阶段 0：抽取与分段（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/extract_text.py <材料文件> --out /app/work/pages.json
python3 /skills/weekly-skill/scripts/segment_text.py /app/work/pages.json --out /app/work/segments.json
python3 /skills/weekly-skill/scripts/protect.py lock /app/work/segments.json --out /app/work/segments_locked.json
```

- 每段获得稳定段号 `P001…` 与 `page/page_end`；`segment_text.py` 自检覆盖率写入 `coverage`，低于 0.85 时检查页眉页脚误吃与跨栏问题。
- `protect.py lock` 把公式、引用标记、图表编号替换为 `⟦F1⟧ ⟦R2⟧ ⟦E3⟧` 占位符——**翻译时占位符原样保留，禁止翻译或改写**。

## 阶段 1：术语表（脚本 + 模型确认）

```bash
python3 /skills/weekly-skill/scripts/extract_terms.py /app/work/segments.json [--glossary 已有.tsv] --out /app/work/glossary.json
```

- `source=glossary`（用户给定 TSV）直接锁定；`source=candidates`（启发式抽取）由模型确认译名后进入锁定表。
- 锁定规则：同一术语在标题、摘要、正文、图注、结论中**必须**使用同一译名；术语表中每个条目给出来源（glossary/candidates）。

## 阶段 2：逐段翻译（模型请求，主消耗）

- 按段号顺序逐段翻译，每次请求携带：该段原文（已锁定占位符）、锁定术语表（en→zh）、前后各一段已译译文的前两句作为上下文衔接。
- 输出要求（写进每次请求）：①占位符原样保留；②数字与单位照搬；③否定与限定条件不得弱化或反转；④译文末尾用一行 `⟦END⟧` 结束，便于校验完整性。
- **预算规则**：设总段数 N、预算 64 次。若 N ≤ 56：逐段 1 次请求。若 N 更大：前半逐段精译，后半按"每请求 2-3 个相邻短段"合批翻译（上下文仍连续）；必须保证所有段落都有译文或被显式标 untranslated，**禁止静默漏段**。剩余请求留给阶段 3 复核关键段（摘要/结论/含公式引用密集段优先）。

## 阶段 3：核验（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/protect.py unlock /app/work/aligned.json --out /app/work/unlock_report.json
python3 /skills/weekly-skill/scripts/verify_translation.py /app/work/aligned.json --glossary /app/work/glossary.json --out /app/work/issues.json
```

六维核验（规则见 `references/verification_rules.md`）：数字多重集合、计量单位（含中文映射）、公式/引用占位符还原、否定与限定保留、术语锁定执行、未译段清单。所有 issue 带段号与可解释细节；`negation_check / placeholder / term_lock / untranslated` 进入 `needs_human`。

## 阶段 4：组装输出（必须完成）

`/app/output/` 下：

1. `result.json`：`case_id` + output_contract 全部字段 + `status` + `uncertainty` + `sources`（段号/页码）；
2. `bilingual.md`：按 `templates/bilingual.template.md`，逐段 `**[P001 | page 3 | paragraph]**` + 原文 + 译文对照，未译段显式标注；
3. `issues.json`：六维核验全部 issue 与 `needs_human`；
4. `glossary_used.json`：最终锁定术语表；
5. `translation_report.md`：覆盖率、术语一致率（锁定条目违例数/总出现数）、issue 统计、未译与降级原因。

**预算兜底**：翻译请求耗尽时，已译段落照常交付，`status: "partial"`，未译段列入 `needs_human` 并说明人工接管方式。

## 失败自查清单

- [ ] 段号连续、每段有 page 定位，覆盖率 ≥ 0.85？
- [ ] 每个 ⟦F⟧/⟦R⟧/⟦E⟧ 占位符在译文中原样出现？
- [ ] 数字多重集合逐段一致（科学计数已归一）？
- [ ] 术语锁定条目全篇统一译名？
- [ ] 否定/限定未被弱化？issue 全部带段号？
- [ ] 未译/降级/无法判断项是否如实列出而非含混带过？
