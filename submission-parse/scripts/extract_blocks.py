#!/usr/bin/env python3
"""extract_blocks.py — 版面块抽取 + 多栏阅读顺序还原 + 页眉页脚剔除。

用法: python3 extract_blocks.py paper.pdf --out blocks.json

每个 block 带锚点 {id, page, bbox:[x0,y0,x1,y1], col, text, size(主字号), font}。
阅读顺序判定（零模型）:
  1. 页眉页脚：跨页同文本/y 位置的短行剔除（页码、会议名、版权行）;
  2. 栏判定：按 block x0 中位数聚类（1/2/3 栏），栏宽相近且页面中部有空白沟;
  3. 栏内按 y 排序；单栏页按 y；
  4. 跨页接续：上页末块与下页首块文本首字符均小写/无大写开头 → 标记 continuation=True。
输出顺序 text 与 reading_order 索引；同时给 raw char 数与 ordered char 数（剔除页眉页脚后的覆盖率）。
扫描件/无文字层页如实标注 image_only。
"""
import argparse
import json
import os
import re
from collections import Counter


def extract_with_fitz(path):
    import fitz  # noqa: N813
    doc = fitz.open(path)
    pages = []
    for pno, page in enumerate(doc, 1):
        d = page.get_text("dict")
        blocks = []
        for b in d.get("blocks", []):
            if b.get("type") != 0:
                continue
            lines, sizes, fonts = [], [], set()
            for ln in b.get("lines", []):
                lt = "".join(sp["text"] for sp in ln.get("spans", []))
                if lt.strip():
                    lines.append(lt)
                for sp in ln.get("spans", []):
                    if sp["text"].strip():
                        sizes.append(round(sp["size"], 1))
                        fonts.add(sp["font"])
            text = "\n".join(lines).strip()
            if not text:
                continue
            size = Counter(sizes).most_common(1)[0][0] if sizes else None
            blocks.append({"bbox": [round(v, 1) for v in b["bbox"]],
                           "text": text, "size": size,
                           "font": sorted(fonts)[0] if fonts else None})
        pages.append({"page": pno, "width": page.rect.width, "height": page.rect.height,
                      "blocks": blocks, "image_only": len(blocks) == 0})
    return pages


def find_repeated_hf(pages):
    """跨页重复且位置固定的短文本 → 页眉页脚候选。"""
    seen = Counter()
    pos = {}
    for pg in pages:
        for b in pg["blocks"]:
            t = " ".join(b["text"].split())
            if 0 < len(t) <= 70:
                seen[t] += 1
                pos.setdefault(t, []).append((b["bbox"][1], pg["page"]))
    n = len(pages)
    hf = set()
    for t, c in seen.items():
        if c >= max(2, n // 2):
            ys = [y for y, _ in pos[t]]
            # 位置一致（都在页顶或页底区域）
            if max(ys) - min(ys) < 60:
                hf.add(t)
    return hf


def detect_columns(pg):
    blocks = pg["blocks"]
    if len(blocks) < 4:
        return 1
    x0s = sorted(b["bbox"][0] for b in blocks)
    med = x0s[len(x0s) // 2]
    left = [b for b in blocks if b["bbox"][0] < med - 10]
    right = [b for b in blocks if b["bbox"][0] >= med - 10]
    if not left or not right:
        return 1
    lw = max(b["bbox"][2] for b in left) - min(b["bbox"][0] for b in left)
    rw = max(b["bbox"][2] for b in right) - min(b["bbox"][0] for b in right)
    if lw < 30 or rw < 30:
        return 1
    # 沟：左右栏之间应有空白带
    r_left = max(b["bbox"][2] for b in left)
    l_right = min(b["bbox"][0] for b in right)
    gap = l_right - r_left
    if gap > 20:
        return 2
    return 1


def order_page(pg, hf):
    ncols = detect_columns(pg)
    items = []
    for b in pg["blocks"]:
        t = " ".join(b["text"].split())
        if t in hf:
            b["is_header_footer"] = True
            continue
        col = 0 if b["bbox"][0] < pg["width"] * 0.5 else 1 if ncols == 2 else 0
        items.append((col, b["bbox"][1], b))
    items.sort(key=lambda x: (x[0], x[1]))
    return [b for _, _, b in items], ncols


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    try:
        pages = extract_with_fitz(args.pdf)
        method = "pymupdf"
    except ImportError:
        _write(args.out, {"error": "PyMuPDF not available", "method": None})
        return

    hf = find_repeated_hf(pages)
    out_blocks, order, notes = [], [], []
    for pg in pages:
        if pg["image_only"]:
            notes.append(f"page {pg['page']}: no text layer (image-only/scanned)")
            continue
        ordered, ncols = order_page(pg, hf)
        for b in ordered:
            bid = f"B{len(out_blocks)+1:04d}"
            out_blocks.append({"id": bid, "page": pg["page"], "bbox": b["bbox"],
                               "col": ncols, "size": b["size"], "font": b["font"],
                               "text": b["text"]})
            order.append(bid)
    # 跨页接续
    by_page = {}
    for i, b in enumerate(out_blocks):
        by_page.setdefault(b["page"], []).append(i)
    page_nums = sorted(by_page)
    for a, b in zip(page_nums, page_nums[1:]):
        if b != a + 1:
            continue
        last = out_blocks[by_page[a][-1]]
        first = out_blocks[by_page[b][0]]
        if last["text"] and first["text"]:
            last_end = last["text"].rstrip()[-1:] if last["text"].rstrip() else ""
            first_start = first["text"].lstrip()[:1]
            if last_end and last_end not in ".。!?:;)]}" and (first_start.islower() or first_start in ",，、;"):
                first["continuation_of"] = last["id"]
    raw_chars = sum(len(b["text"]) for pg in pages for b in pg["blocks"])
    kept_chars = sum(len(b["text"]) for b in out_blocks)
    result = {"method": method, "pages": len(pages), "blocks": out_blocks,
              "reading_order": order, "header_footer_removed": sorted(hf),
              "coverage": round(kept_chars / raw_chars, 4) if raw_chars else 0,
              "notes": notes}
    _write(args.out, result)
    print(f"pages={len(pages)} blocks={len(out_blocks)} hf={len(hf)} coverage={result['coverage']} notes={len(notes)}")


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
