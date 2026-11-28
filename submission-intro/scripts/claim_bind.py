#!/usr/bin/env python3
"""claim_bind.py — 论断-引用绑定矩阵：成稿中每条论断必须带引用锚或显式标注。

成稿约定（SKILL.md 阶段 2 强制）：每个论断句以引用锚结尾：
  ……结论。[[C:he2016;lecun2015]]     —— 文献支撑的论断
  ……判断。[[A:作者判断]]              —— 无直接文献支撑，显式声明
  ……对应本文第 3 节实验。[[S:fig3;tab2]] —— 指向本文图表/章节的内部证据

用法: python3 claim_bind.py intro_related_work.md --out claims.json

输出 claims.json:
{"claims":[{"id","section","text","anchors","type"(literature/judgment/internal),
            "cited_keys"[...],"resolved"(bool)}],
 "stats": {...}, "unresolved_keys": [...], "uncited_entries": [...] (需 --bib inventory.json),
 "needs_human": [...]}
"""
import argparse
import json
import os
import re

ANCHOR_RE = re.compile(r"\[\[(C|A|S):([^\]]+)\]\]")
SECTION_RE = re.compile(r"^(#{1,4}\s+.+|##?\s*(研究背景|相关工作|研究空白|贡献|引言|Introduction|Related Work|Contribution))", re.M)
SENT_SPLIT = re.compile(r"(?<=[.!?。！？；;])\s+|\n+")


def parse(md_text, bib_keys=None):
    section = "unknown"
    claims = []
    for para in md_text.split("\n"):
        line = para.strip()
        if not line:
            continue
        hm = SECTION_RE.match(line)
        if hm:
            section = re.sub(r"^#+\s*", "", line)[:40]
            continue
        if line.startswith("#"):
            continue
        # 按句切，收集含锚点或像论断的句子
        for sent in SENT_SPLIT.split(line):
            sent = sent.strip()
            if len(sent) < 8:
                continue
            anchors = ANCHOR_RE.findall(sent)
            if not anchors:
                # 无锚点：只在像论断（含动词结论/发现/表明）时记为缺失绑定
                if re.search(r"(表明|显示|发现|证明|提出|实现|达到|优于|超过|significantly|show[ns]?|demonstrat|achiev|outperform|propose[sd]?)", sent, re.I):
                    claims.append({"id": f"K{len(claims)+1:03d}", "section": section,
                                   "text": sent[:300], "anchors": [], "type": "unbound",
                                   "cited_keys": [], "resolved": False})
                continue
            kinds = [k for k, _ in anchors]
            cited = []
            for k, body in anchors:
                if k == "C":
                    cited += [x.strip() for x in re.split(r"[;；,，]", body) if x.strip()]
            if "A" in kinds:
                ctype = "judgment"
            elif "S" in kinds and "C" not in kinds:
                ctype = "internal"
            else:
                ctype = "literature"
            resolved = all((not bib_keys) or (k in bib_keys) for k in cited)
            claims.append({"id": f"K{len(claims)+1:03d}", "section": section,
                           "text": re.sub(ANCHOR_RE, "", sent).strip()[:300],
                           "anchors": [f"{k}:{b}" for k, b in anchors], "type": ctype,
                           "cited_keys": cited, "resolved": resolved})
    return claims


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manuscript")
    ap.add_argument("--bib", default=None, help="inventory.json 路径")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    text = open(args.manuscript, encoding="utf-8", errors="replace").read() if os.path.exists(args.manuscript) else ""

    bib_keys = None
    uncited = []
    if args.bib and os.path.exists(args.bib):
        inv = json.load(open(args.bib, encoding="utf-8"))
        entries = inv.get("bibliography", {}).get("entries", [])
        bib_keys = {e["key"] for e in entries}
    claims = parse(text, bib_keys)
    unresolved = sorted({k for c in claims for k in c["cited_keys"] if bib_keys and k not in bib_keys})
    if bib_keys:
        cited = {k for c in claims for k in c["cited_keys"]}
        uncited = sorted(bib_keys - cited)

    from collections import Counter
    stats = Counter(c["type"] for c in claims)
    needs_human = ([{"claim": c["id"], "reason": "unbound_claim", "text": c["text"][:120]} for c in claims if c["type"] == "unbound"]
                   + [{"key": k, "reason": "citation_key_not_in_bibliography"} for k in unresolved]
                   + [{"key": k, "reason": "bib_entry_never_cited"} for k in uncited])
    out = {"claims": claims, "stats": dict(stats), "total_claims": len(claims),
           "unresolved_keys": unresolved, "uncited_entries": uncited, "needs_human": needs_human}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"claims={len(claims)} types={dict(stats)} unresolved={len(unresolved)} uncited={len(uncited)}")


if __name__ == "__main__":
    main()
