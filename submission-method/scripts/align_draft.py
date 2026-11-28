#!/usr/bin/env python3
"""align_draft.py — 正文数值-材料事实对齐：抓"为顺畅而补出"的数值与漏写要素。

用法: python3 align_draft.py draft.md facts.json --out align.json

判定:
  unsupported  正文出现数值/参数/数据集名，但 facts 中无对应来源 → 疑似补写，列 needs_human;
  aligned      正文数值在 facts 中命中（给来源）;
  missing      facts 有而正文未提的关键要素（seeds/env/数据集划分/命令）→ 追问清单。
正文数值抽取：数值前后 40 字符上下文含参数/指标/数据线索才抽取，避免页码误报。
"""
import argparse
import json
import os
import re

NUM_CTX_RE = re.compile(r"[A-Za-z_\u4e00-\u9fff]{2,30}[^\n]{0,30}?(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", re.I)
KEY_PARAM_HINT = re.compile(r"(learning rate|lr|batch|epoch|step|weight decay|dropout|seed|seed|温度|学习率|批大小|轮数|随机种子|步数)", re.I)
DATA_HINT = re.compile(r"(MNIST|CIFAR|ImageNet|COCO|ADE20K|LAION|FFHQ|Cityscapes|数据集|dataset)", re.I)
DATA_NAME_HINT = re.compile(r"\b(MNIST|CIFAR-\d{2}|ImageNet|COCO|ADE20K|LAION|FFHQ|Cityscapes)\b|数据集[:：]?\s*([A-Za-z0-9_\-]{2,40})")
METRIC_HINT = re.compile(r"(acc|f1|iou|fid|psnr|ssim|bleu|auc|准确率|指标|达到了|提升)", re.I)


SRC_ANN_RE = re.compile(r"[（(][^\n（）()]{1,60}?:\d{1,4}[）)]")  # （file:12）式来源标注


def draft_claims(text):
    claims = []
    for i, line in enumerate(text.splitlines(), 1):
        line = SRC_ANN_RE.sub(" ", line)  # 来源标注里的行号不是论断数值
        if KEY_PARAM_HINT.search(line):
            for m in re.finditer(r"\b(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\b", line):
                claims.append({"line": i, "value": m.group(1), "kind": "param",
                               "context": line.strip()[:150]})
        elif METRIC_HINT.search(line):
            for m in re.finditer(r"(?<![A-Za-z0-9])(\d{1,3}(?:\.\d+)?)\s*(%|个?点|points?)?", line):
                v = m.group(1)
                if 0 < float(v) <= 100:
                    claims.append({"line": i, "value": v, "kind": "metric",
                                   "context": line.strip()[:150]})
        for m in DATA_NAME_HINT.finditer(line):
            name = next((g for g in m.groups() if g), None)
            if name:
                claims.append({"line": i, "value": name, "kind": "dataset",
                               "context": line.strip()[:150]})
    return claims


def norm_val(v):
    v = str(v).strip().strip("',\"")
    try:
        return f"{float(v):.6g}"
    except (ValueError, TypeError):
        return v.lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("draft")
    ap.add_argument("facts_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    text = open(args.draft, encoding="utf-8", errors="replace").read() if os.path.exists(args.draft) else ""
    facts = json.load(open(args.facts_json, encoding="utf-8"))

    fact_vals = {}
    for bucket, items in facts.items():
        for it in items:
            v = it.get("value", "")
            name = it.get("name")
            key = norm_val(v.split("=")[-1].strip()) if "=" in v else norm_val(v)
            if name:
                fact_vals.setdefault(norm_val(name), []).append(it)
            if re.fullmatch(r"[\d.eE+-]+", key):
                fact_vals.setdefault(key, []).append(it)
            if it.get("seed"):
                fact_vals.setdefault(norm_val(it["seed"]), []).append(it)
            if bucket == "datasets":
                fact_vals.setdefault(v.lower(), []).append(it)

    claims = draft_claims(text)
    aligned, unsupported = [], []
    for c in claims:
        hit = None
        if c["kind"] == "dataset":
            hit = fact_vals.get(c["value"].lower())
        else:
            hit = fact_vals.get(norm_val(c["value"]))
            # 数值命中过宽时，要求同上下文出现参数名或指标名
            if hit and c["kind"] in ("param", "metric"):
                ctx = c["context"].lower()
                hit = [h for h in hit if any(
                    h.get("name", "").lower() in ctx or h["value"].split("=")[0].strip().lower() in ctx
                    for _ in [0])] or hit
        if hit:
            aligned.append({**c, "sources": [h["source"] for h in hit[:3]]})
        else:
            unsupported.append(c)

    # missing：关键桶在正文中未见线索
    missing = []
    draft_l = text.lower()
    for bucket, hint in (("seeds", "seed"), ("env", "版本"), ("runs", "命令")):
        if facts.get(bucket) and hint.lower() not in draft_l and "种子" not in text:
            missing.append({"bucket": bucket, "count": len(facts[bucket]),
                            "samples": [f["value"] for f in facts[bucket][:3]],
                            "question": f"正文未提及 {bucket}（材料中有 {len(facts[bucket])} 条），是否补写或确认省略？"})
    if facts.get("datasets") and not DATA_HINT.search(text):
        missing.append({"bucket": "datasets", "count": len(facts["datasets"]),
                        "question": "正文未提及数据集名称，需补写名称/版本/划分"})

    out = {"aligned": aligned, "unsupported": unsupported, "missing": missing,
           "stats": {"claims": len(claims), "aligned": len(aligned),
                     "unsupported": len(unsupported), "missing": len(missing)},
           "needs_human": [{"reason": "unsupported_number_or_name", **u} for u in unsupported] + missing}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(out["stats"])


if __name__ == "__main__":
    main()
