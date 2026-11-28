# 最小调用示例（示意输出，非正式案例结果）

```bash
python3 scripts/extract_blocks.py paper.pdf --out work/blocks.json
# → pages=33 blocks=412 hf=3 coverage=0.986 notes=[]
python3 scripts/structure_identify.py work/blocks.json --out work/structure.json
# → title=True sections=26 refs=44 body_size=9.0
python3 scripts/table_formula_extract.py paper.pdf work/blocks.json --out work/tf.json
# → tables=2 formulas=37
python3 scripts/quality_report.py work/blocks.json work/structure.json work/tf.json --out work/quality.json
# → risks=2 kinds={formula_numbering_gap:1, table_sparse:1}
```

fulltext_ordered.md 片段（示意）：

```markdown
<!-- B0001 p1 [72,80,540,120] col0 -->
# Adding Conditional Control to Text-to-Image Diffusion Models

<!-- B0005 p1 col0 -->
**Abstract** — We present a neural network structure, ControlNet, to control ...

<!-- B0088 p3 col0 -->
## 1. Introduction

<!-- B0120 p4 col0 -->
...task-specific conditions in a diffusion model [[B0120]].
```

quality.json 风险片段（示意）：

```json
{"kind": "formula_numbering_gap", "missing": [7]}
{"kind": "table_sparse", "page": 17, "index": 1, "empty_ratio": 0.62}
```
