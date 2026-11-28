#!/usr/bin/env python3
"""verify_anchors.py — 校验 notes.json 中每条笔记的锚点是否真实。

用法: python3 verify_anchors.py notes.json pages.json --out notes_review.json

校验规则:
1. quote 必须逐字出现在所标注 page 的提取文本中（归一化空白后子串匹配）。
2. quote 出现在该 page 的文本里但标注页不符 → anchor_page_mismatch。
3. quote 完全找不到 → anchor_unverified。
4. 每条笔记补充 quote_found: true/false。

输出: 在 notes.json 基础上增加 review 字段并写回新文件。
"""
import argparse
import json
import re


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("notes_json")
    ap.add_argument("pages_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    notes = json.load(open(args.notes_json, encoding="utf-8"))
    pages = json.load(open(args.pages_json, encoding="utf-8"))

    page_text = {}
    for p in pages.get("pages", []):
        page_text[p["page"]] = norm(" ".join(b["text"] for b in p["blocks"]))
    all_text = norm(" ".join(page_text.values()))

    def check(item):
        q = norm(item.get("quote", ""))
        if not q:
            item["quote_found"] = False
            item["anchor_status"] = "missing_quote"
            return
        pg = item.get("page")
        if pg in page_text and q in page_text[pg]:
            item["quote_found"] = True
            item["anchor_status"] = "verified"
        elif q in all_text:
            item["quote_found"] = True
            item["anchor_status"] = "anchor_page_mismatch"
        else:
            item["quote_found"] = False
            item["anchor_status"] = "anchor_unverified"

    counters = {"verified": 0, "anchor_page_mismatch": 0,
                "anchor_unverified": 0, "missing_quote": 0}

    for coll_key in ("section_summaries", "knowledge_points"):
        for it in notes.get(coll_key, []):
            check(it)
            counters[it["anchor_status"]] += 1
    card = notes.get("paper_card", {})
    for k, it in card.items():
        if isinstance(it, dict) and "quote" in it:
            check(it)
            counters[it["anchor_status"]] += 1

    notes["review"] = {
        "anchor_check": counters,
        "rule": "quote must be a verbatim substring of the extracted text of the claimed page",
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(notes, f, ensure_ascii=False, indent=1)
    print(json.dumps(counters, ensure_ascii=False))


if __name__ == "__main__":
    main()
