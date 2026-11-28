#!/usr/bin/env python3
"""dedupe_and_sync.py — 文献去重（可解释判据）+ 正文引用连锁重排 + 一致性检查。

用法: python3 dedupe_and_sync.py entries.json <稿件文件> --out synced.json

合并判据（写入 merge_reason）:
  doi_equal / arxiv_equal（强判据，自动合并）
  title_fuzzy + first_author + year±1（弱判据，需全满足）
  其余仅标 possible_duplicate。

正文标记模式: cite_key（\\cite{...}）/ numeric（[n]）/ authoryear（(Author, Year)），自动检测。
数字模式直接改写正文编号；cite_key 输出建议顺序；authoryear 输出核对表。
"""
import argparse
import difflib
import json
import os
import re

CITE_KEY_RE = re.compile(r"\\cite[tp]?\*?(?:\[[^\]]*\])?\{([^{}]+)\}")
NUMERIC_RE = re.compile(r"\[(\d{1,3})\]")
AUTHORYEAR_RE = re.compile(r"\((([A-Z][A-Za-z\-']+(?:\s+et\s+al\.?)?),?\s+(19|20)\d{2}[a-z]?)\)")


def norm_title(t):
    t = (t or "").lower()
    t = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", t)
    return " ".join(t.split())


def first_surname(authors):
    if not authors:
        return ""
    a = authors[0]
    if "," in a:
        return a.split(",")[0].strip().lower()
    return a.split()[0].strip().lower()


def dedupe(entries):
    merged, notes = [], []
    used = [False] * len(entries)

    def merge_into(dst, src, reason):
        for f in ("title", "year", "venue", "volume", "pages", "doi", "arxiv", "type", "type_tag"):
            if not dst.get(f) and src.get(f):
                dst[f] = src[f]
        dst.setdefault("aliases", []).append(src["key"])
        dst.setdefault("merge_reason", []).append(f"{src['key']}: {reason}")

    # 强判据：DOI / arXiv
    for i, e in enumerate(entries):
        if used[i]:
            continue
        used[i] = True
        for j in range(i + 1, len(entries)):
            if used[j]:
                continue
            o = entries[j]
            reason = None
            if e.get("doi") and o.get("doi") and e["doi"].lower() == o["doi"].lower():
                reason = "doi_equal"
            elif e.get("arxiv") and o.get("arxiv") and e["arxiv"] == o["arxiv"]:
                reason = "arxiv_equal"
            if reason:
                merge_into(e, o, reason)
                used[j] = True
        merged.append(e)

    # 弱判据：标题模糊 + 第一作者 + 年份
    final = []
    for e in merged:
        target = None
        for f in final:
            same_auth = first_surname(f["authors"]) and first_surname(f["authors"]) == first_surname(e["authors"])
            sim = difflib.SequenceMatcher(None, norm_title(f.get("title")), norm_title(e.get("title"))).ratio()
            try:
                ydiff = abs(int(f.get("year") or 0) - int(e.get("year") or 0)) <= 1
            except ValueError:
                ydiff = False
            if same_auth and sim >= 0.90 and ydiff:
                target = f
                break
            if sim >= 0.90:
                e.setdefault("flags", []).append(f"possible_duplicate_of:{f['key']}(title sim {sim:.2f}, 作者/年份未同时满足)")
        if target:
            merge_into(target, e, "title_fuzzy+first_author+year±1")
        else:
            final.append(e)
    return final, notes


def detect_style(text):
    k = len(CITE_KEY_RE.findall(text))
    n = len(NUMERIC_RE.findall(text))
    a = len(AUTHORYEAR_RE.findall(text))
    votes = {"cite_key": k, "numeric": n, "authoryear": a}
    style = max(votes, key=votes.get)
    if votes[style] == 0:
        return "none", votes
    others = [s for s, c in votes.items() if s != style and c > 0]
    return style + ("+mixed" if others else ""), votes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("entries_json")
    ap.add_argument("manuscript")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data = json.load(open(args.entries_json, encoding="utf-8"))
    entries = data.get("entries", [])
    text = open(args.manuscript, encoding="utf-8", errors="replace").read() if os.path.exists(args.manuscript) else ""

    merged, notes = dedupe(entries)
    style, votes = detect_style(text)
    notes.append(f"citation style detected: {style} (votes {votes})")

    report = {"unresolved_markers": [], "uncited_entries": [], "numbering_gaps": [],
              "doi_invalid": [], "key_conflicts": [], "merged": []}
    order, text_updated = [], text

    key2entry = {}
    for e in merged:
        for k in [e["key"]] + e.get("aliases", []):
            if k in key2entry:
                report["key_conflicts"].append(k)
            key2entry[k] = e

    if style.startswith("cite_key"):
        for m in CITE_KEY_RE.finditer(text):
            for k in [x.strip() for x in m.group(1).split(",")]:
                if k not in key2entry:
                    report["unresolved_markers"].append(k)
        order = [e["key"] for e in merged if e["key"] in text or any(a in text for a in e.get("aliases", []))]
        cited_keys = set(order)
        for e in merged:
            if e["key"] not in cited_keys:
                report["uncited_entries"].append(e["key"])

    elif style.startswith("numeric"):
        nums_in_text = list(dict.fromkeys(NUMERIC_RE.findall(text)))
        # 编号→条目映射：优先 ref{n} 键（编号列表解析产物）；
        # 否则按文献表条目顺序视为原始编号 [1..N]（BibTeX 库 + 数字正文场景）
        if any(f"ref{n}" in key2entry for n in nums_in_text):
            num2key = {n: f"ref{n}" for n in nums_in_text if f"ref{n}" in key2entry}
        else:
            num2key = {str(i + 1): e["key"] for i, e in enumerate(merged)}
        for n in nums_in_text:
            if n not in num2key:
                report["unresolved_markers"].append(n)
        # 连锁重排：按首次出现顺序
        order_seq = []
        remap = {}
        for m in NUMERIC_RE.finditer(text_updated):
            n = m.group(1)
            if n not in remap:
                remap[n] = len(remap) + 1
                order_seq.append(n)
        for old, new in remap.items():
            text_updated = re.sub(r"\[" + re.escape(old) + r"\]", f"⟦TMP{new}⟧", text_updated)
        for new in range(1, len(remap) + 1):
            text_updated = text_updated.replace(f"⟦TMP{new}⟧", f"[{new}]")
        order = [num2key[n] for n in order_seq if n in num2key]
        for e in merged:
            if e["key"] not in order:
                report["uncited_entries"].append(e["key"])
        uniq_sorted = sorted(set(int(x) for x in NUMERIC_RE.findall(text_updated)))
        if uniq_sorted and uniq_sorted != list(range(1, len(uniq_sorted) + 1)):
            report["numbering_gaps"].append(f"after remap: {uniq_sorted[:20]}")

    else:  # authoryear / none
        for m in AUTHORYEAR_RE.finditer(text):
            surname = re.split(r"\s+et\s+al", m.group(2))[0].strip().lower()
            hit = [e for e in merged if first_surname(e["authors"]) == surname]
            if not hit:
                report["unresolved_markers"].append(m.group(1))

    for e in merged:
        if e.get("doi") and not re.fullmatch(r"10\.\d{4,9}/\S+", e["doi"]):
            report["doi_invalid"].append({"key": e["key"], "doi": e["doi"]})

    for e in merged:
        if e.get("merge_reason"):
            report["merged"].append({"kept": e["key"], "aliases": e.get("aliases", []),
                                     "reasons": e["merge_reason"]})

    out = {
        "entries": merged,
        "citation_style": style,
        "suggested_order": order,
        "manuscript_synced": text_updated,
        "report": report,
        "notes": notes,
    }
    _write(args.out, out)


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
