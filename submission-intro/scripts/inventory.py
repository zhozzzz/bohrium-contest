#!/usr/bin/env python3
"""inventory.py — 材料盘点：把 case.json 指向的材料整理成结构化清单。

用法: python3 inventory.py /input/case.json --out /app/work/inventory.json

输出:
{"case_id", "materials": [{"path","kind","exists","bytes"}],
 "draft": {"text","headings":[...],"figures":[...],"tables":[...],"word_count","lang"},
 "bibliography": {"entries":[{"key","title","authors","year","venue"}],"count","parse_notes"},
 "target": {"venue": null, "language": null, "format_notes": []},
 "missing": [...], "notes": [...]}

文献库解析逻辑与 biblio 解析一致：BibTeX 或纯文本编号列表，字段缺失不补造。
"""
import argparse
import json
import os
import re

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'>,;]+", re.I)
ARXIV_RE = re.compile(r"arXiv[:.]?\s*(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
YEAR_RE = re.compile(r"(19|20)\d{2}")
FIG_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|Figure|图)\s*(\d+[a-z]?)", re.I)
TAB_RE = re.compile(r"\bTable\s*(\d+[a-z]?)|表\s*(\d+[a-z]?)", re.I)
HEAD_RE = re.compile(r"^(#{1,4}\s+.+|\d{1,2}(?:\.\d{1,2})?\s+[A-Z].{1,80})$", re.M)


def parse_bibtex(text):
    entries = []
    for m in re.finditer(r"@([A-Za-z]+)\s*\{\s*([^,]+),", text):
        etype, key = m.group(1).lower(), m.group(2).strip()
        start, depth, i = m.end(), 1, m.end()
        while i < len(text) and depth:
            depth += 1 if text[i] == "{" else (-1 if text[i] == "}" else 0)
            i += 1
        body = text[start:i - 1]
        fields = {}
        for fm in re.finditer(r"([A-Za-z]+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,]+)\s*,?", body):
            k = fm.group(1).lower()
            if k not in fields:
                fields[k] = fm.group(2).strip().strip("{}\"'").replace("\n", " ")
        ym = YEAR_RE.search(fields.get("year", ""))
        dm = DOI_RE.search(" ".join(fields.values())) or None
        am = ARXIV_RE.search(" ".join(fields.values())) or None
        entries.append({
            "key": key, "type": etype,
            "title": (fields.get("title") or "").rstrip("."),
            "authors": [a.strip() for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()],
            "year": ym.group(0) if ym else None,
            "venue": fields.get("journal") or fields.get("booktitle") or None,
            "doi": dm.group(0).rstrip(".") if dm else None,
            "arxiv": am.group(1) if am else None,
        })
    return entries


def parse_plain(text):
    entries = []
    for m in re.finditer(r"^\s*\[(\d+)\]\s*(.+?)\s*$", text, re.M):
        num, content = m.groups()
        ym = YEAR_RE.search(content)
        entries.append({"key": f"ref{num}", "type": None, "title": content[:120],
                        "authors": [], "year": ym.group(0) if ym else None,
                        "venue": None, "doi": None, "arxiv": None})
    return entries


def parse_bibliography(path):
    if not path or not os.path.exists(path):
        return {"entries": [], "count": 0, "parse_notes": ["bibliography file not found"]}
    text = open(path, encoding="utf-8", errors="replace").read()
    if not text.strip():
        return {"entries": [], "count": 0, "parse_notes": ["empty bibliography"]}
    if "@" in text and re.search(r"@[A-Za-z]+\s*\{", text):
        entries, note = parse_bibtex(text), "bibtex"
    else:
        entries, note = parse_plain(text), "plain list"
    missing_meta = [e["key"] for e in entries if not e.get("year") or not e.get("authors")]
    return {"entries": entries, "count": len(entries), "parse_notes": [note],
            "entries_missing_metadata": missing_meta}


def sniff_case(case_path):
    data = json.load(open(case_path, encoding="utf-8"))
    case_id = data.get("case_id") or data.get("id") or "unknown"
    base = os.path.dirname(os.path.abspath(case_path))
    materials = []
    candidates = []

    def add(path, kind):
        if not path:
            return
        p = path if os.path.isabs(path) else os.path.join(base, path)
        candidates.append((p, kind))

    for k in ("materials", "files", "inputs", "attachments"):
        v = data.get(k)
        if isinstance(v, list):
            for item in v:
                if isinstance(item, str):
                    add(item, "unknown")
                elif isinstance(item, dict):
                    add(item.get("path") or item.get("file"), item.get("type") or "unknown")
        elif isinstance(v, str):
            add(v, "unknown")
    for k in ("draft", "manuscript", "paper", "pdf", "document", "bibliography", "refs", "task_file"):
        if isinstance(data.get(k), str):
            add(data[k], k)
    if not candidates:  # 兜底：输入目录下常见扩展名
        for f in sorted(os.listdir(base)):
            if os.path.splitext(f)[1].lower() in (".pdf", ".md", ".tex", ".txt", ".bib"):
                add(f, "auto")

    seen = set()
    for p, kind in candidates:
        if p in seen:
            continue
        seen.add(p)
        materials.append({"path": p, "kind": kind, "exists": os.path.exists(p),
                          "bytes": os.path.getsize(p) if os.path.exists(p) else 0})

    draft = {"text": "", "headings": [], "figures": [], "tables": [], "word_count": 0, "lang": None}
    bib = {"entries": [], "count": 0, "parse_notes": ["no bibliography located"]}
    for m in materials:
        if not m["exists"]:
            continue
        ext = os.path.splitext(m["path"])[1].lower()
        if ext in (".md", ".tex", ".txt"):
            t = open(m["path"], encoding="utf-8", errors="replace").read()
            if len(t) > len(draft["text"]):
                draft["text"] = t
                draft["headings"] = HEAD_RE.findall(t)[:80]
                draft["figures"] = sorted(set(FIG_RE.findall(t)))
                draft["tables"] = sorted(set(x for x, y in TAB_RE.findall(t)))
                draft["word_count"] = len(t.split())
                draft["lang"] = "zh" if re.search(r"[\u4e00-\u9fff]", t) else "en"
        elif ext == ".bib":
            bib = parse_bibliography(m["path"])
    missing = [m["path"] for m in materials if not m["exists"]]
    notes = []
    if not draft["text"]:
        notes.append("no draft text located; PDF-only cases need extraction first (see SKILL.md stage 0 fallback)")
    if bib["count"] == 0:
        notes.append("no usable bibliography; citation audit will be metadata-only")
    return {"case_id": case_id, "materials": materials, "draft": draft,
            "bibliography": bib, "missing": missing, "notes": notes,
            "target": {"venue": data.get("venue") or data.get("target_venue"),
                       "language": data.get("language") or data.get("lang"),
                       "format_notes": data.get("format_notes", [])}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result = sniff_case(args.case_json)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(f"case_id={result['case_id']} materials={len(result['materials'])} "
          f"bib={result['bibliography']['count']} notes={len(result['notes'])}")


if __name__ == "__main__":
    main()
