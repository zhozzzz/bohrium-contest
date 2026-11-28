#!/usr/bin/env python3
"""render_formats.py — 把合并后的条目渲染为 GB/T 7714-2015 或 APA 7 格式。

用法: python3 render_formats.py synced.json --style gb7714|apa7 --out refs.txt
编号顺序使用 synced.json 的 suggested_order（缺省按条目顺序从 1 起）。
文献类型标识按字段推断: venue含 conference/proceedings -> [C]；有 publisher 无 venue -> [M]；
arxiv 且无 venue -> [EB/OL]；其余 -> [J]（中文）或 [J]（英文）。
"""
import argparse
import json
import os
import re

TYPE_MAP = [
    (re.compile(r"conference|proceedings|symposium|workshop|\bCVPR\b|\bICCV\b|\bNeurIPS\b|\bICML\b|\bACL\b", re.I), "C"),
    (re.compile(r"thesis|dissertation|学位论文", re.I), "D"),
    (re.compile(r"preprint|arxiv", re.I), "EB/OL"),
]


def entry_type(e):
    if e.get("type_tag"):
        return e["type_tag"]
    if e.get("arxiv") and not e.get("venue"):
        return "EB/OL"
    venue = e.get("venue") or ""
    for pat, t in TYPE_MAP:
        if pat.search(venue):
            return t
    if e.get("publisher") and not e.get("venue"):
        return "M"
    return "J"


def fmt_authors_zh(authors):
    return ", ".join(a.replace(",", "") for a in authors) if authors else ""


def fmt_authors_en(authors):
    if not authors:
        return ""

    def fmt_one(a):
        if "," in a:
            return a.strip()  # 已是 "Surname, First" 形态
        parts = a.split()
        if len(parts) >= 2 and re.fullmatch(r"[A-Z]\.?", parts[-1]):
            return a.strip()  # "He K" 形态（姓前名后缩写），原样保留
        if len(parts) == 1:
            return a.strip()
        return f"{parts[-1]}, " + " ".join(p[0] + "." for p in parts[:-1])

    if len(authors) > 3:
        return fmt_one(authors[0]) + ", et al"
    return ", ".join(fmt_one(a) for a in authors)


def render_gb(e, idx):
    tag = entry_type(e)
    zh = e.get("lang") == "zh"
    authors = fmt_authors_zh(e["authors"]) if zh else fmt_authors_en(e["authors"])
    parts = [authors]
    if e.get("title"):
        parts.append(f"{e['title']}[{tag}]" if zh else f"{e['title']}[{tag}]")
    src = e.get("venue") or ""
    if e.get("volume"):
        src += f", {e['volume']}"
    if e.get("pages"):
        src += f": {e['pages']}" if not zh else f": {e['pages']}"
    if e.get("year"):
        src += f", {e['year']}" if src else e["year"]
    if e.get("arxiv") and not src:
        src = f"arXiv: {e['arxiv']}"
    if src:
        parts.append(src.rstrip(", "))
    if e.get("doi"):
        parts.append(f"DOI: {e['doi']}")
    line = ". ".join(p.rstrip(".") for p in parts if p).rstrip(".") + "."
    return f"[{idx}] {line}"


def render_apa(e):
    authors = fmt_authors_en(e["authors"]) if e.get("lang") != "zh" else ", ".join(e["authors"])
    year = f"({e['year']})." if e.get("year") else "(n.d.)."
    title = f"{e['title']}." if e.get("title") else ""
    src = ""
    if e.get("venue"):
        src = f"*{e['venue']}*"
        if e.get("volume"):
            src += f", *{e['volume']}*"
        if e.get("pages"):
            src += f", {e['pages']}"
        src += "."
    elif e.get("arxiv"):
        src = f"arXiv:{e['arxiv']}."
    if e.get("doi"):
        src += f" https://doi.org/{e['doi']}"
    line = " ".join(x for x in (authors, year, title, src) if x)
    return line.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("synced_json")
    ap.add_argument("--style", choices=["gb7714", "apa7"], default="gb7714")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data = json.load(open(args.synced_json, encoding="utf-8"))
    entries = data.get("entries", [])
    order = data.get("suggested_order") or [e["key"] for e in entries]
    by_key = {}
    for e in entries:
        by_key[e["key"]] = e
        for a in e.get("aliases", []):
            by_key[a] = e

    lines, seen = [], set()
    idx = 0
    for k in order:
        e = by_key.get(k)
        if not e or id(e) in seen:
            continue
        seen.add(id(e))
        idx += 1
        lines.append(render_gb(e, idx) if args.style == "gb7714" else render_apa(e))
    # 未引用条目附在末尾并标注
    for e in entries:
        if id(e) not in seen:
            lines.append(f"[uncited] {render_gb(e, '-') if args.style == 'gb7714' else render_apa(e)}")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"rendered {idx} entries ({args.style})")


if __name__ == "__main__":
    main()
