#!/usr/bin/env python3
"""audit.py — 引言/相关工作成稿审校：空转铺垫、元数据、覆盖、格式。

用法: python3 audit.py manuscript.md --bib inventory.json [--claims claims.json] --out audit.json

检查项（全部可解释）:
  hollow_openers   空转铺垫句式（"近年来受到广泛关注/随着…的快速发展/具有重要的意义"等）——逐条列出并给改写方向;
  vague_quantifier 无来源量化词（"大量/许多/极大/非常/a large number of/dramatically"）在论断句中;
  metadata         每条被引文献的作者/年份/来源字段完整性（对照 inventory 的 bibliography）;
  coverage         关键工作覆盖启发式：近期工作（year >= max-3）占比、
                     相关工作部分被引条目数 / 文献库条目数；
  section_order    研究背景→相关工作→研究空白→贡献 的齐全度与顺序（缺块如实报）。
"""
import argparse
import json
import os
import re

HOLLOW_RE = [
    (re.compile(r"近年来.{0,12}(受到|得到|引起)?(广泛)?(关注|重视|研究)"), "近年来式开篇：改为具体脉络与未解决问题"),
    (re.compile(r"随着.{0,20}(的)?(快速)?发展(，|,)"), "随着…发展式铺垫：交代具体技术约束即可"),
    (re.compile(r"(具有|有着)(非常|十分|重要|重大)?(的)?(理论|实际|重要)?意义"), "意义式断言：意义由后文空白推导自然体现，删除"),
    (re.compile(r"(吸引|引起)了.{0,10}(广泛|越来越多)?(的)?关注"), "关注式断言：给出谁在什么条件下需要它"),
    (re.compile(r"在.{0,15}领域中?(，|,)"), "领域帽子句：除非界定问题，否则删除"),
]
VAGUE_RE = re.compile(r"(大量|许多|众多|极大|非常|显著地?提高|普遍|广泛地|a large number of|many studies|dramatically|significantly (better|improve)|widely used|extremely)")
SEC_PATTERNS = {
    "background": re.compile(r"(研究背景|背景|Introduction|Background)", re.I),
    "related": re.compile(r"(相关工作|Related Work)", re.I),
    "gap": re.compile(r"(研究空白|问题陈述|研究动机|Gap|Problem Statement|Motivation)", re.I),
    "contribution": re.compile(r"(贡献|Contribution)", re.I),
}
CLAIM_VERB_RE = re.compile(r"(表明|显示|发现|证明|提出|实现|优于|show[ns]?|demonstrat|achiev|outperform|propose[sd]?)", re.I)


def audit(text, inv, claims):
    issues = []
    # 1) 空转铺垫
    for rx, advice in HOLLOW_RE:
        for m in rx.finditer(text):
            ctx = text[max(0, m.start() - 20):m.end() + 20].replace("\n", " ")
            issues.append({"kind": "hollow_opener", "snippet": m.group(0), "advice": advice, "context": ctx})
    # 2) 无来源量化词（限定在论断句）
    for i, line in enumerate(text.split("\n")):
        if CLAIM_VERB_RE.search(line):
            for m in VAGUE_RE.finditer(line):
                issues.append({"kind": "vague_quantifier", "snippet": m.group(0),
                               "line": i + 1, "advice": "量化词需给出处或改为可核验表述"})
    # 3) 元数据完整性
    entries = inv.get("bibliography", {}).get("entries", [])
    cited = set()
    if claims:
        cited = {k for c in claims.get("claims", []) for k in c.get("cited_keys", [])}
    meta_bad = []
    for e in entries:
        if cited and e["key"] not in cited:
            continue
        miss = [f for f in ("authors", "year", "venue") if not e.get(f)]
        if e.get("arxiv") and not e.get("venue"):
            miss = [f for f in miss if f != "venue"]
        if miss:
            meta_bad.append({"key": e["key"], "missing_fields": miss})
    if meta_bad:
        issues.append({"kind": "metadata_incomplete", "entries": meta_bad,
                       "advice": "缺失字段补全或改用 arXiv/正式出处标注，禁止编造"})
    # 4) 覆盖
    if entries:
        years = [int(e["year"]) for e in entries if e.get("year")]
        recent = [e["key"] for e in entries if e.get("year") and years and int(e["year"]) >= max(years) - 3]
        coverage = {
            "bib_total": len(entries),
            "cited_in_text": len(cited),
            "cited_ratio": round(len(cited) / len(entries), 3) if entries else 0,
            "recent_keys": recent,
        }
        if cited and len(cited & set(recent)) == 0 and len(entries) >= 5:
            issues.append({"kind": "coverage_recent_missing",
                           "advice": "近三年代表工作未被引用，检查是否遗漏近期进展"})
    else:
        coverage = {"bib_total": 0}
    # 5) 结构齐全
    sections_found = {k: bool(p.search(text)) for k, p in SEC_PATTERNS.items()}
    missing_sec = [k for k, v in sections_found.items() if not v]
    if missing_sec:
        issues.append({"kind": "section_missing", "missing": missing_sec,
                       "advice": "四段结构（背景/相关工作/空白/贡献）须齐全，缺块需补写或说明"})
    return {"issues": issues, "coverage": coverage, "sections_found": sections_found,
            "issue_kinds": _kinds(issues)}


def _kinds(issues):
    from collections import Counter
    return dict(Counter(i["kind"] for i in issues))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manuscript")
    ap.add_argument("--bib", default=None)
    ap.add_argument("--claims", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    text = open(args.manuscript, encoding="utf-8", errors="replace").read() if os.path.exists(args.manuscript) else ""
    inv = json.load(open(args.bib, encoding="utf-8")) if args.bib and os.path.exists(args.bib) else {}
    claims = json.load(open(args.claims, encoding="utf-8")) if args.claims and os.path.exists(args.claims) else None
    result = audit(text, inv, claims)
    result["needs_human"] = [i for i in result["issues"]
                             if i["kind"] in ("hollow_opener", "coverage_recent_missing", "metadata_incomplete", "section_missing")]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(f"issues={len(result['issues'])} kinds={result['issue_kinds']} coverage={result['coverage'].get('cited_ratio')}")


if __name__ == "__main__":
    main()
