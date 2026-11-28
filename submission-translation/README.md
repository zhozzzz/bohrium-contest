# 使用说明：bilingual-paper-translator

## 这个 Skill 做什么

把英文学术文献（PDF/文本）翻译成**段落级双语对照**成品，并保证：术语全篇同一译名（术语表强制）、长文不漏段不错位（段号与原文一一对应）、数字/单位/公式/引用/否定逐项可核验、译不准的地方明确标注而不是含混带过。

## 与基础 Agent 的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 分段 | 凭视觉切，常漏段/错位 | 语义边界切段，段号 P001… 稳定锚定，跨页段自动拼接，覆盖率自检 |
| 术语 | 提示词里写"注意术语一致"，实际全篇漂移 | 术语表抽取+锁定，机器核验每段是否使用锁定译名 |
| 公式引用 | 翻译时常被改写或丢失 | 翻译前锁定为 ⟦Fn⟧/⟦Rn⟧/⟦En⟧ 占位符，译后逐枚核验还原 |
| 质量 | "翻完了"，无证据 | 六维机器核验（数字/单位/占位符/否定/术语/未译），issue 带段号进 needs_human |

## 调用步骤

```bash
# 0. 抽取+分段+锁定（零模型请求）
python3 scripts/extract_text.py paper.pdf --out work/pages.json
python3 scripts/segment_text.py work/pages.json --out work/segments.json
python3 scripts/protect.py lock work/segments.json --out work/segments_locked.json
# 1. 术语表（脚本；候选需 Agent 确认译名）
python3 scripts/extract_terms.py work/segments.json --out work/glossary.json
# 2. 逐段翻译（模型请求，携带术语表与上下文）
# 3. 核验（零模型请求）
python3 scripts/protect.py unlock work/aligned.json --out work/unlock_report.json
python3 scripts/verify_translation.py work/aligned.json --glossary work/glossary.json --out work/issues.json
# 4. 组装 bilingual.md / result.json / issues.json / translation_report.md
```

## 依赖

- Python 3.9+，无第三方依赖（PDF 抽取优先 PyMuPDF，缺失时回退 pypdf / 外部 pdftotext）。
- 模型请求仅阶段 2 使用；预算与降级策略见 SKILL.md 阶段 2。

## 输入要求

- 材料：PDF（需有文字层；扫描件如实降级标注）或 UTF-8 文本。
- 可选：已有术语表 TSV（`英文<TAB>中文`，每行一条）。
- 正文请勿依赖页眉页脚信息；跨栏双栏 PDF 的栏序以抽取器输出为准，coverage < 0.85 时应人工检查。

## 输出契约

- `bilingual.md`：逐段 `[Pxxx | page n | type]` + 原文 + 译文。
- `issues.json`：六维核验 issue、needs_human 清单、统计。
- `result.json`：case_id、status、uncertainty、sources。

## 失败处理

- 材料缺失/无文字层 → `blocked` 或 `partial`，说明原因与人工接管方式；
- 预算耗尽 → 已译段照常交付，未译段列 needs_human；
- 核验发现高危违例（占位符缺失/术语违例）→ 在 translation_report 置顶并建议人工复核该段。

## 维护信息

版本 1.0（2026-11-25），为玻尔高校挑战赛北化分站赛第一期「文献翻译」题开发。核验规则细节见 `references/verification_rules.md`，输出模板见 `templates/`。
