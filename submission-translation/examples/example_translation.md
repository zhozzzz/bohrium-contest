# 最小调用示例（示意输出，非正式案例结果）

输入：一段材料 paper.pdf + 已有术语表 glossary.tsv

```bash
python3 scripts/extract_text.py paper.pdf --out work/pages.json
python3 scripts/segment_text.py work/pages.json --out work/segments.json
python3 scripts/protect.py lock work/segments.json --out work/segments_locked.json
python3 scripts/extract_terms.py work/segments.json --glossary glossary.tsv --out work/glossary.json
# —— 模型逐段翻译（携带术语表与上下文），写回每段的 translation 字段，得到 aligned.json ——
python3 scripts/protect.py unlock work/aligned.json --out work/unlock_report.json
python3 scripts/verify_translation.py work/aligned.json --glossary work/glossary.json --out work/issues.json
```

示意片段（bilingual.md）：

**[P012 | page 3 | paragraph]**
- 原文：The diffusion model⟦R3⟧ denoises x_t step by step at 3.2×10^5 steps and 0.001 eV precision, which is not trivial.
- 译文：扩散模型⟦R3⟧以 3.2×10^5 步、0.001 eV 的精度对 x_t 逐步去噪，这并不简单。

核验输出示意（issues.json，均为示意）：

```json
{"segment_id": "P015", "kind": "term_lock", "detail": "术语 diffusion model → 译文未用锁定译名「扩散模型」"}
{"segment_id": "P018", "kind": "negation_check", "detail": "源文 2 处否定/限定，译文未见否定词，需人工确认"}
```
