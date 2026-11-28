#!/usr/bin/env python3
"""extract_source.py — 来源元数据抽取：论文标识 + 作者 + 年份 + DOI/arXiv。

用法: python3 extract_source.py <paper.pdf 或 metadata.json/.bib> --out source.json

输出 Nanopublication 来源链所需字段:
{"title","authors":[...],"year","doi","arxiv","venue","version_hint",
 "source_uri","retrieved_from","license_note"(留空需人工),"confidence"}
PDF 路线：第一页文字 + 正则；.bib 路线：解析@条目；metadata.json 路线：直读。
抽不到的字段留 null，不编造；version_hint 从 arXiv 号 vN 或日期推断。
"""
import argparse
import json
import os
import re

ARXIV_RE = re.compile(r"arXiv[:.]?\s*(\d{4}\.\d{4,5}(v\d+)?)", re.I)
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'>,;]+", re.I)
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
EMAIL_SPLIT = re.compile(r"\s*[,;]\s*|\s+and\s+|\s*;\s*")


def from_pdf(path):
    import fitz  # noqa: N813
    doc = fitz.open(path)
    text = doc[0].get_text("text") + "\n" + (doc[1].get_text("text") if len(doc) > 1 else "")
    meta = doc.metadata or {}
    return text, meta


def parse_bib(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    m = re.search(r"@(\w+)\s*\{\s*([^,]+),", text)
    if not m:
        return {}
    body = text[m.end():]
    def field(name):
        fm = re.search(name + r"\s*=\s*\{((?:[^{}]|\{[^{}]*\})*)\}", body, re.I)
        return fm.group(1).replace("\n", " ").strip() if fm else None
    ym = YEAR_RE.search(field("year") or "")
    return {"title": (field("title") or "").rstrip("."),
            "authors": [a.strip() for a in re.split(r"\s+and\s+", field("author") or "") if a.strip()],
            "year": ym.group(0) if ym else None,
            "venue": field("journal") or field("booktitle"),
            "doi": (DOI_RE.search(field("doi") or body) or [None])[0] if DOI_RE.search(field("doi") or body) else None,
            "arxiv": None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    ext = os.path.splitext(args.source)[1].lower()
    out = {"title": None, "authors": [], "year": None, "doi": None, "arxiv": None,
           "venue": None, "version_hint": None, "source_uri": os.path.basename(args.source),
           "retrieved_from": None, "license_note": None, "confidence": "high"}
    if ext == ".pdf":
        try:
            text, meta = from_pdf(args.source)
        except Exception as e:  # noqa: BLE001
            out["confidence"] = "low"
            out["error"] = f"pdf read failed: {e}"
            _write(args.out, out)
            return
        am = ARXIV_RE.search(text)
        if am:
            out["arxiv"] = am.group(1)
            if am.group(2):
                out["version_hint"] = am.group(2)
        dm = DOI_RE.search(text)
        out["doi"] = dm.group(0).rstrip(".") if dm else None
        ym = YEAR_RE.search(text[:3000])
        out["year"] = ym.group(0) if ym else None
        if meta.get("title"):
            out["title"] = meta["title"].strip()
        if meta.get("author"):
            out["authors"] = [a.strip() for a in EMAIL_SPLIT.split(meta["author"]) if a.strip()]
        if not out["title"]:
            # 兜底：首页前 8 行里第一行大写起头且非 arXiv 页眉的 ≥20 字符行（论文标题惯例在页首）
            for line in text.splitlines()[:8]:
                s = line.strip()
                if len(s) > 20 and not s.lower().startswith("arxiv:") and s[:1].isupper():
                    out["title"] = s
                    break
            out["confidence"] = "medium"
        if not out["authors"]:
            out["confidence"] = "medium"
    elif ext == ".bib":
        b = parse_bib(args.source)
        out.update({k: v for k, v in b.items() if v})
        dm = DOI_RE.search(open(args.source, encoding="utf-8").read())
        if dm and not out["doi"]:
            out["doi"] = dm.group(0).rstrip(".")
    elif ext == ".json":
        d = json.load(open(args.source, encoding="utf-8"))
        for k in ("title", "authors", "year", "doi", "arxiv", "venue"):
            if d.get(k):
                out[k] = d[k]
    missing = [k for k in ("title", "year") if not out.get(k)]
    if missing:
        out["missing_fields"] = missing
        if out["confidence"] == "high":
            out["confidence"] = "medium"
    _write(args.out, out)


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
