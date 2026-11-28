# 最小调用示例（示意输出，非正式案例结果）

```bash
python3 scripts/extract_source.py paper.pdf --out work/source.json
# → {title, authors, year, arxiv:2302.05543v1, confidence: high}
# 阶段 1（模型拆解）→ work/claims.json
python3 scripts/claim_quality.py work/claims.json paper_fulltext.txt --vocab references/relations.csv --source work/source.json --out work/quality.json
# → claims=12 issues=3 kinds={granularity:1, verbatim:1, qualifier_risk:1} pass=0.75
python3 scripts/export_nanopub.py work/claims.json --source work/source.json --outdir output/
# → exported 12 claims (jsonld/trig/csv)
```

claims.json 片段（示意）：

```json
{
  "id": "C001",
  "subject": "ControlNet",
  "predicate": "enables",
  "object": "conditional control of pretrained large diffusion models",
  "qualifier": "without retraining the base model",
  "assertion": "ControlNet 能够在不重训基础模型的条件下为预训练大型扩散模型加入条件控制。",
  "evidence_quote": "We present a neural network structure, ControlNet, to control pretrained large diffusion models to support additional input conditions.",
  "evidence_loc": {"page": 1, "block": "B0005"},
  "evidence_type": "direct",
  "confidence": "high",
  "confidence_basis": "摘要直述，来源链齐全"
}
```

quality.json 典型违例（示意）：

```json
{"claim": "C004", "kind": "verbatim", "detail": "证据片段不是材料逐字子串，禁止改写原文"}
{"claim": "C007", "kind": "granularity", "detail": "含并列连接「并且」，疑似塞入两条事实，应拆分"}
{"claim": "C009", "kind": "qualifier_risk", "detail": "断言含全称/最优表述但 qualifier 为空"}
```
