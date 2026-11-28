#!/usr/bin/env python3
"""segment_sections.py — 把 pages.json 切分为论文章节树（v2）。

改进点:
- 合并同一页内连续的标题候选行（解决 "1." + "Introduction" / 多行标题被拆开）。
- 排除 arXiv 编号行、图表题注等伪标题。
- 段落归属用 (page, y0) 位置二分，修正多页章节的段落错配。

输出 JSON:
{
  "sections": [
    {"id": "s1", "title": "1. Introduction", "level": 1, "start_page": 1, "start_y": 123.4,
     "end_page": 3, "paragraphs": ["...", "..."]}
  ],
  "whole_document_fallback": false,
  "notes": []
}
"""
import argparse
import bisect
import json
import re

HEADING_RE = re.compile(
    r"^(?:"
    r"\d{1,2}(?:\.\d{1,2}){0,3}[.\s]+\S"          # 1. / 1.1 / 2.3.1
    r"|第[一二三四五六七八九十百]+[章节篇部分]\s*\S"
    r"|(?:Appendix|APPENDIX|附录)\s*[A-Z]?"
    r"|[IVX]{1,5}[.\s]+\S"                          # I. Introduction
    r")"
)
EXCLUDE_RE = re.compile(r"^(arXiv:|Figure\s*\d|Fig\.?\s*\d|Table\s*\d|IEEE|ISBN|DOI[:：]|http)", re.I)
NUMBER_ONLY_RE = re.compile(r"^\d{1,2}(?:\.\d{1,2}){0,3}\.?$")
STOP_SECTION_RE = re.compile(r"^(references|bibliography|acknowledg)", re.I)


def body_size(pages):
    from collections import Counter
    c = Counter()
    for p in pages:
        for b in p["blocks"]:
            if len(b["text"]) > 40 and b["size"] > 0:
                c[b["size"]] += len(b["text"])
    return c.most_common(1)[0][0] if c else None


def is_heading(block, bsize):
    text = block["text"].strip()
    if not (1 <= len(text) <= 120):
        return False
    if EXCLUDE_RE.match(text):
        return False
    if text.endswith((",", ";")):
        return False
    size = block["size"]
    if NUMBER_ONLY_RE.match(text):
        return True
    if size > 0 and bsize and size >= bsize + 1.0 and not text.endswith("."):
        return True
    if HEADING_RE.match(text) and (len(text) < 80 and text.count(".") <= 3):
        return True
    return False


def collect_headings(pages, bsize):
    """返回 [(page, y0, title)]：剔除页眉页脚页码，合并"编号+标题"与多行标题。"""
    headings = []
    for p in pages:
        height = p.get("height") or 0
        items = []  # (y0, size, text)
        for b in p["blocks"]:
            y0 = b["bbox"][1] if len(b["bbox"]) >= 4 else 0.0
            y1 = b["bbox"][3] if len(b["bbox"]) >= 4 else 0.0
            text = b["text"].strip()
            m_int = re.match(r"^(\d{1,3})\.?$", text)
            if m_int and height and (
                    y1 < height * 0.07 or y0 > height * 0.92 or int(m_int.group(1)) == p["page"]):
                continue
            items.append((y0, b["size"], text))
        items.sort(key=lambda t: t[0])

        line_h = bsize * 1.9 if bsize else 40.0
        i = 0
        while i < len(items):
            y0, size, text = items[i]
            if not is_heading({"text": text, "size": size, "bbox": [0, y0, 0, y0]}, bsize):
                i += 1
                continue
            merged = text
            last_y = y0
            j = i + 1
            while j < len(items):
                ny, ns, nt = items[j]
                if ny - last_y > line_h * 3:
                    break
                if NUMBER_ONLY_RE.match(nt):
                    break
                is_cand_next = is_heading({"text": nt, "size": ns, "bbox": [0, ny, 0, ny]}, bsize)
                if NUMBER_ONLY_RE.match(merged):
                    # 编号后跟标题文字（任何字号，如 "2.1 HyperNetworks..."）
                    if len(nt.split()) > 15 or nt.endswith("."):
                        break  # 是正文句子，不是标题
                    merged = f"{merged} {nt}".strip()
                    last_y = ny
                    j += 1
                elif is_cand_next and len(merged.split()) <= 8:
                    merged = f"{merged} {nt}".strip()
                    last_y = ny
                    j += 1
                else:
                    break
            headings.append((p["page"], y0, merged))
            i = j if j > i else i + 1
    # 去重相邻同文本
    out = []
    for h in headings:
        if out and out[-1][2] == h[2] and out[-1][0] == h[0]:
            continue
        out.append(h)
    return out


def level_of(title):
    m = re.match(r"^(\d{1,2}(?:\.\d{1,2}){0,3})", title)
    return m.group(1).count(".") + 1 if m else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pages_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.pages_json, encoding="utf-8") as f:
        data = json.load(f)

    if data.get("error"):
        _write(args.out, {"sections": [], "whole_document_fallback": True,
                          "notes": [f"extract error: {data['error']}"]})
        return

    pages = data["pages"]
    bsize = body_size(pages) if data.get("extractor") == "pymupdf" else None
    headings = collect_headings(pages, bsize)

    # 构造位置键 (page, y0)，y 缺失时退化为页内顺序号
    def pos_key(page, y):
        return (page, y if y else 0.0)

    sections = []
    if len(headings) >= 2:
        for idx, (pg, y0, title) in enumerate(headings):
            sections.append({
                "id": f"s{idx+1}", "title": title, "level": level_of(title),
                "start_page": pg, "start_y": round(y0, 1),
                "end_page": None, "paragraphs": [],
            })
        # 段落归属：对每个文本块找位置不超过它的最后一个标题
        keys = [pos_key(h[0], h[1]) for h in headings]

        def block_y(b):
            return b["bbox"][1] if len(b.get("bbox", [])) >= 4 else 0.0

        for p in pages:
            for b in p["blocks"]:
                k = pos_key(p["page"], block_y(b))
                si = bisect.bisect_right(keys, k) - 1
                if si < 0:
                    si = 0
                t = b["text"].strip()
                if t == sections[si]["title"]:
                    continue
                # 标题行自己的归属修正：若该行就是某节标题，跳过
                sections[si]["paragraphs"].append(t)
        # end_page = 下一节 start_page - 1（跨页则钳制）
        for idx, s in enumerate(sections):
            if idx + 1 < len(sections):
                nxt = sections[idx + 1]
                s["end_page"] = nxt["start_page"] - 1 if nxt["start_page"] > s["start_page"] else s["start_page"]
            else:
                s["end_page"] = pages[-1]["page"]
    else:
        paras = [b["text"].strip() for p in pages for b in p["blocks"]]
        sections = [{"id": "s1", "title": "whole_document", "level": 1,
                     "start_page": pages[0]["page"], "start_y": 0.0,
                     "end_page": pages[-1]["page"], "paragraphs": paras}]

    notes = []
    for s in sections:
        s["paragraphs"] = [x for x in s["paragraphs"] if x]
        if STOP_SECTION_RE.match(s["title"]):
            notes.append(f"section '{s['title']}' looks like back matter (references/acknowledgments)")

    fallback = len(headings) < 2
    if fallback:
        notes.append("section headings not reliably detected; whole document treated as one section")

    _write(args.out, {"sections": sections, "whole_document_fallback": fallback, "notes": notes})


def _write(path, obj):
    import os
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
