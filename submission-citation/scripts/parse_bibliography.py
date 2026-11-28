#!/usr/bin/env python3
"""parse_bibliography.py — 解析文献库为统一 entries.json。

支持:
1. BibTeX（@type{key, field = {...} or field = value, ...}，支持嵌套括号）
2. 纯文本编号列表（[1] 作者. 题名[标识]. 来源, 2020. 或 GB/T 7714 行）

输出 entries.json:
{"entries": [{"key","title","authors":[...],"year","venue","doi","arxiv","type","lang","raw"}],
 "parse_notes": [...], "error": null}
"""
import argparse
import json
import os
import re

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'>,;]+", re.I)
ARXIV_RE = re.compile(r"arXiv[:.]?\s*(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
YEAR_RE = re.compile(r"(19|20)\d{2}")


def norm_doi(v):
    m = DOI_RE.search(v or "")
    return m.group(0).rstrip(".") if m else None


def norm_arxiv(v):
    v = v or ""
    m = ARXIV_RE.search(v)
    if m:
        return m.group(1)
    # eprint 字段等场合只有裸编号 "1706.03762"
    m = re.fullmatch(r"\s*(\d{4}\.\d{4,5}(?:v\d+)?)\s*", v)
    return m.group(1) if m else None


def detect_lang(text):
    return "zh" if re.search(r"[\u4e00-\u9fff]", text or "") else "en"


def parse_bibtex(text):
    entries = []
    notes = []
    # 按 @ 切分条目
    for m in re.finditer(r"@([A-Za-z]+)\s*\{\s*([^,]+),", text):
        etype, key = m.group(1).lower(), m.group(2).strip()
        start = m.end()
        depth, i = 1, start
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[start:i - 1]
        fields = {}
        for fm in re.finditer(r"([A-Za-z]+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,]+)\s*,?", body):
            k = fm.group(1).lower()
            v = fm.group(2).strip().strip("{}\"'").replace("\n", " ")
            if k not in fields:
                fields[k] = v
        authors = [a.strip() for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()]
        year = fields.get("year") or ""
        ym = YEAR_RE.search(year) or YEAR_RE.search(" ".join([fields.get("journal", ""), fields.get("booktitle", "")]))
        entry = {
            "key": key, "type": etype,
            "title": (fields.get("title") or "").rstrip("."),
            "authors": authors,
            "year": ym.group(0) if ym else None,
            "venue": fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or fields.get("journaltitle") or None,
            "volume": fields.get("volume") or None,
            "pages": fields.get("pages") or None,
            "doi": norm_doi(fields.get("doi", "")) or norm_doi(fields.get("url", "")) or norm_doi(body),
            "arxiv": norm_arxiv(fields.get("eprint", "")) or norm_arxiv(fields.get("journal", "")) or norm_arxiv(body),
            "lang": detect_lang(fields.get("title", "")),
            "raw": f"@{etype}{{{key}, ...}}",
        }
        entries.append(entry)
    return entries, notes


GB_LINE_RE = re.compile(r"^\s*\[(\d+)\]\s*(.+?)\s*$", re.M)
TYPE_TAG_RE = re.compile(r"\[([JCMDRPSNOL/EB]+)\]")


def parse_plain_list(text):
    entries = []
    notes = []
    lines = GB_LINE_RE.findall(text)
    for num, content in lines:
        ttype = None
        tm = TYPE_TAG_RE.search(content)
        if tm:
            ttype = tm.group(1)
        year = None
        ym = YEAR_RE.search(content)
        if ym:
            year = ym.group(0)
        doi = norm_doi(content)
        arxiv = norm_arxiv(content)
        # 作者：取题名前的一段（第一个 '.' 或 '．' 之前且像人名列表）
        head = re.split(r"[.．]", content, 1)
        authors = []
        if len(head) == 2:
            authors = [a.strip() for a in re.split(r"[,，、]", head[0]) if a.strip() and len(a.strip()) <= 40]
        title = ""
        tm2 = re.match(r"[^.．]+[.．]\s*(.+?)(?:\[([A-Z/]+)\])?[.．,，]", content)
        if tm2:
            title = tm2.group(1).strip().rstrip(".")
        # 来源项：类型标识之后、年份之前的片段
        venue = None
        tail = TYPE_TAG_RE.split(content, maxsplit=1)
        if len(tail) == 3:
            vm = re.match(r"\s*[.．]?\s*(.+?)[,，]\s*(?:19|20)\d{2}", tail[2])
            if vm:
                cand = vm.group(1).strip().rstrip(".")
                if cand and len(cand) > 2 and not DOI_RE.search(cand):
                    venue = cand
        entries.append({
            "key": f"ref{num}", "type": None, "title": title,
            "authors": authors, "year": year,
            "venue": venue, "volume": None, "pages": None,
            "doi": doi, "arxiv": arxiv,
            "type_tag": ttype, "lang": detect_lang(content),
            "raw": content[:300],
        })
    if not entries:
        notes.append("no numbered reference lines matched [n] pattern")
    return entries, notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    result = {"entries": [], "parse_notes": [], "error": None}
    if not os.path.exists(args.source):
        result["error"] = f"file not found: {args.source}"
        _write(args.out, result)
        return
    text = open(args.source, encoding="utf-8", errors="replace").read()
    if not text.strip():
        result["error"] = "empty bibliography"
        _write(args.out, result)
        return

    if "@" in text and re.search(r"@[A-Za-z]+\s*\{", text):
        entries, notes = parse_bibtex(text)
        notes.append("parsed as BibTeX")
    else:
        entries, notes = parse_plain_list(text)
        notes.append("parsed as plain numbered list")
    result["entries"] = entries
    result["parse_notes"] = notes
    _write(args.out, result)


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
