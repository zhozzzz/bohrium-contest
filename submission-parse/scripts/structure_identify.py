#!/usr/bin/env python3
"""structure_identify.py — 章节层级识别 + 标题树（基于字号与编号模式）。

用法: python3 structure_identify.py blocks.json --out structure.json

输入 extract_blocks.py 产物。规则:
  - 每页最大字号块（且页码 1）→ title（可多行合并；arXiv 页眉行 ^arXiv: 排除）；
  - 页 1 上 title 之后的非正文块（作者/单位）→ authors；
  - Abstract/摘要 字号≥正文 → abstract 区域（到下一个标题为止）；
  - heading 判定：字号 > 正文中位数 +0.8，或编号模式 ^数字(\\.数字)* 或 ^罗马数字\\. ；
  - 层级 = 编号深度（1 → H1，1.1 → H2，1.1.1 → H3；无编号大字号 → H1）；
  - References/参考文献 → 进入 refs 区，逐条切分（[n] 或 悬挂缩进）。
输出 title/authors/abstract/sections(树)/refs + 每节 block id 范围，可整体回查。
"""
import argparse
import json
import os
import re
from collections import Counter

NUM_HEAD_RE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\s+(\S.{0,100})$")
ROMAN_HEAD_RE = re.compile(r"^([IVX]{1,4})\.\s+(\S.{1,100})$")
PLAIN_HEAD_CAND = re.compile(r"^(abstract|introduction|conclusion|references|bibliography|摘要|引言|结论|参考文献|related work|method|experiment|results?|discussion|acknowledg|appendix)\b", re.I)
REF_START_RE = re.compile(r"^(\[\d+\]|\d+\.|\d+\))\s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("blocks_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    data = json.load(open(args.blocks_json, encoding="utf-8"))
    blocks = data["blocks"]
    sizes = [b["size"] for b in blocks if b.get("size")]
    body_size = Counter(sizes).most_common(1)[0][0] if sizes else 10.0

    result = {"title": None, "authors": None, "abstract": None,
              "sections": [], "refs": [], "body_size": body_size, "notes": []}
    if not blocks:
        result["notes"].append("no blocks")
        _write(args.out, result)
        return

    # title: 第一页最大字号（排除 arXiv 页眉行）
    p1 = [b for b in blocks if b["page"] == 1]
    ARXIV_HEAD_RE = re.compile(r"^arXiv:|\[[a-z\-]+\.[a-z]+\]\s*\d{1,2}\s+\w+\s+20\d\d", re.I)
    if p1:
        # 从页顶向下取连续的大字号块（≥ 正文字号+2），arXiv 页眉行排除
        thr = body_size + 2.0
        title_parts = []
        for b in sorted(p1, key=lambda x: x["bbox"][1]):
            if (b["size"] or 0) >= thr:
                if not ARXIV_HEAD_RE.search(" ".join(b["text"].split())):
                    title_parts.append(b)
                continue
            if title_parts:
                break  # 大字号段已结束
        if not title_parts:  # 兜底：全页最大字号
            max_size = max(b["size"] or 0 for b in p1)
            title_parts = [b for b in p1 if (b["size"] or 0) >= max_size - 0.5
                           and not ARXIV_HEAD_RE.search(" ".join(b["text"].split()))]
        result["title"] = " ".join(" ".join(b["text"].split()) for b in title_parts)
        rest = [b for b in p1 if b not in title_parts]
        # authors: title 之后、正文字号或更大、在 abstract 之前的 1-3 块
        cand = []
        for b in sorted(rest, key=lambda x: x["bbox"][1]):
            t = " ".join(b["text"].split())
            if PLAIN_HEAD_CAND.match(t) or NUM_HEAD_RE.match(t):
                break
            if ARXIV_HEAD_RE.search(t):
                continue
            if (b["size"] or body_size) >= body_size - 0.5 and len(t) < 200 and b["bbox"][1] < 400:
                cand.append(b)
        if cand:
            result["authors"] = " | ".join(" ".join(b["text"].split()) for b in cand[:3])

    # 逐块分类
    in_refs = False
    abstract_buf = []
    in_abstract = False
    sections = []
    cur = None
    for b in blocks:
        t = " ".join(b["text"].split())
        first_line = t.split("\n")[0]
        if PLAIN_HEAD_CAND.match(first_line) or NUM_HEAD_RE.match(first_line) or ROMAN_HEAD_RE.match(first_line):
            big = (b["size"] or body_size) > body_size + 0.8
            m = NUM_HEAD_RE.match(first_line)
            if m:
                depth = m.group(1).count(".") + 1
                head_type = "heading"
            elif ROMAN_HEAD_RE.match(first_line):
                depth = 1
                head_type = "heading"
            elif big or PLAIN_HEAD_CAND.match(first_line).group(1).lower() in (
                    "abstract", "references", "bibliography", "摘要", "参考文献"):
                head_type = "special"
                depth = 1
            else:
                head_type = None
                depth = 0
            if head_type:
                name = PLAIN_HEAD_CAND.match(first_line).group(1).lower() if PLAIN_HEAD_CAND.match(first_line) else ""
                if name in ("references", "bibliography", "参考文献"):
                    in_refs = True
                    in_abstract = False
                    cur = None
                    continue
                if name in ("abstract", "摘要"):
                    in_abstract = True
                    cur = None
                    continue
                cur = {"id": f"S{len(sections)+1:02d}", "depth": min(depth, 4),
                       "title": first_line[:120], "page": b["page"],
                       "blocks": [b["id"]], "word_count": 0}
                sections.append(cur)
                in_abstract = False
                continue
        if in_abstract:
            abstract_buf.append(t)
            continue
        if in_refs:
            if REF_START_RE.match(t):
                result["refs"].append({"n": len(result["refs"]) + 1, "text": t[:500], "block": b["id"], "page": b["page"]})
            elif result["refs"]:
                result["refs"][-1]["text"] += " " + t[:500]
            continue
        if cur:
            cur["blocks"].append(b["id"])
            cur["word_count"] += len(t.split())
    result["abstract"] = " ".join(abstract_buf)[:3000] or None
    # 兜底：无显式 Abstract 标题时，页 1 第一个标题之前的 >=150 字符段视为摘要
    if not result["abstract"]:
        for b in sorted((x for x in blocks if x["page"] == 1), key=lambda x: x["bbox"][1]):
            t = " ".join(b["text"].split())
            if NUM_HEAD_RE.match(t.split("\n")[0]) or PLAIN_HEAD_CAND.match(t.split("\n")[0]):
                break
            if len(t) >= 150:
                result["abstract"] = t[:3000]
                break
    result["sections"] = sections

    # 未归属正文统计
    assigned = set()
    for s in sections:
        assigned.update(s["blocks"])
    orphan = [b for b in blocks if b["id"] not in assigned and not in_refs and b["page"] > 0]
    result["notes"].append(f"unassigned body blocks: {len(orphan)} (title page/abstract/refs 之外未落入任何章节)")
    result["total_refs"] = len(result["refs"])
    _write(args.out, result)
    print(f"title={bool(result['title'])} sections={len(sections)} refs={len(result['refs'])} body_size={body_size}")


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
