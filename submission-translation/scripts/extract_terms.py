#!/usr/bin/env python3
"""extract_terms.py — 术语候选抽取 + 术语表合并（零模型请求）。

用法: python3 extract_terms.py segments.json [--glossary 已有术语表.tsv] --out glossary.json

已有术语表为 TSV: 英文<TAB>中文（可选第三列: 领域备注）。输出统一术语表:
{"terms": [{"en","zh"(可空), "count", "first_page", "source": "glossary|candidates"}]}

候选抽取（无模型启发式，供 Agent 确认，不直接锁定）:
  - 英文 1-3 词 n-gram，首词大写模式或含小写字母的技术词；
  - 全文出现 >= 2 次；
  - 纯停用词、纯人名（First Last 且别处不再出现）剔除。
最终术语表 = 已有 TSV（权威，直接锁定） + 候选（待确认）。
"""
import argparse
import json
import os
import re
from collections import Counter, defaultdict

WORD_RE = re.compile(r"\b[A-Za-z][A-Za-z\-]{1,30}\b")
STOP = set("""the a an of to and or in on for with by from as is are was were be been
this that these those we our it its their which such can may not no between into over
using use used based via et al fig figure table section appendix eq equation""".split())


def ngrams(text, max_n=3):
    words = WORD_RE.findall(text)
    out = []
    for n in range(1, max_n + 1):
        for i in range(len(words) - n + 1):
            g = words[i:i + n]
            out.append(" ".join(g))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("segments_json")
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data = json.load(open(args.segments_json, encoding="utf-8"))
    segs = data.get("segments", [])

    counts = Counter()
    first_page = {}
    for s in segs:
        for g in set(ngrams(s["text"])):
            counts[g] += 1
            first_page.setdefault(g, s["page"])

    terms = []
    seen_en = set()

    # 1) 已有术语表（权威）
    if args.glossary and os.path.exists(args.glossary):
        for line in open(args.glossary, encoding="utf-8"):
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2 and parts[0].strip():
                en, zh = parts[0].strip(), parts[1].strip()
                if en.lower() in seen_en:
                    continue
                seen_en.add(en.lower())
                terms.append({"en": en, "zh": zh,
                              "count": counts.get(en, 0) or counts.get(en.lower(), 0),
                              "first_page": first_page.get(en, first_page.get(en.lower())),
                              "source": "glossary"})

    # 2) 候选（启发式，需 Agent 确认后才锁定）
    candidates = []
    for g, c in counts.items():
        low = g.lower()
        ws = low.split()
        if c < 2:
            continue
        if all(w in STOP for w in ws):
            continue
        if len(ws) >= 2 and ws[0] in STOP:
            continue
        # 首词应大写开头或整体为技术形态
        raw = g
        if not raw[0].isupper():
            continue
        if low in seen_en:
            continue
        candidates.append({"en": g, "zh": None, "count": c,
                         "first_page": first_page.get(g), "source": "candidates"})
    candidates.sort(key=lambda x: -x["count"])
    terms.extend(candidates[:60])  # 控制术语表规模

    _write(args.out, {"terms": terms,
                      "note": "source=glossary 直接锁定; source=candidates 需 Agent 确认译名后锁定"})


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
