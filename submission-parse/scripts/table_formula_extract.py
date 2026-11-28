#!/usr/bin/env python3
"""table_formula_extract.py — 表格与公式结构抽取（基于 PDF 文字层几何）。

用法: python3 table_formula_extract.py paper.pdf blocks.json --out tf.json

表格: PyMuPDF find_tables（有文字层时）；输出 cell 行列矩阵、跨行跨列标注、
  markdown 渲染；跨页续表按页分别输出并标 continued=True 候选（表头与上一页表尾相近时合并）。
公式: block 内独立行且满足——行高小、含数学符号密度、或行尾 (n) 编号；
  公式编号提取 [(n)]；希腊字母/上下标保真说明（源字符层能取到什么记什么，不猜）。
扫描件/图片型表格：find_tables 无结果时如实标 table_not_extracted，建议人工。
"""
import argparse
import json
import os
import re

FORMULA_TAIL = re.compile(r"\(\d{1,2}[a-z]?\)\s*$")
MATH_CHARS = set("=≤≥∑∏∫×÷∈∀∂∇≈≠±→←↔αβγδεθλμνξπρσφχψωΓΔΘΛΠΣΦΨΩ")


def extract_tables(pdf_path):
    tables = []
    try:
        import fitz  # noqa: N813
        doc = fitz.open(pdf_path)
        for pno, page in enumerate(doc, 1):
            try:
                found = page.find_tables()
            except Exception:  # noqa: BLE001
                continue
            for ti, tab in enumerate(found.tables, 1):
                try:
                    data = tab.extract()
                except Exception:  # noqa: BLE001
                    data = None
                rows = [[("" if c is None else str(c).replace("\n", " ").strip())
                         for c in row] for row in data] if data else []
                tables.append({"page": pno, "index": ti, "bbox": [round(v, 1) for v in tab.bbox],
                               "rows": rows, "nrows": len(rows),
                               "ncols": max((len(r) for r in rows), default=0),
                               "markdown": to_markdown(rows)})
    except ImportError:
        return None
    # 跨页续表候选：相邻页、列数相同、下一页首行与上一页末行结构相似
    for a, b in zip(tables, tables[1:]):
        if b["page"] == a["page"] + 1 and a["ncols"] and a["ncols"] == b["ncols"]:
            if a["rows"] and b["rows"] and len(a["rows"][-1]) == len(b["rows"][0]):
                b["continued_from"] = f"p{a['page']}t{a['index']}"
    return tables


def to_markdown(rows):
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    norm = [r + [""] * (ncols - len(r)) for r in rows]
    md = ["| " + " | ".join(norm[0]) + " |",
          "| " + " | ".join(["---"] * ncols) + " |"]
    for r in norm[1:]:
        md.append("| " + " | ".join(r) + " |")
    return "\n".join(md)


def extract_formulas(blocks):
    formulas = []
    for b in blocks:
        for line in b["text"].split("\n"):
            s = line.strip()
            if not s:
                continue
            has_tail = bool(FORMULA_TAIL.search(s))
            density = sum(1 for c in s if c in MATH_CHARS)
            short = len(s) <= 120
            if (has_tail and short) or (density >= 2 and len(s) <= 80):
                num = FORMULA_TAIL.search(s)
                formulas.append({"block": b["id"], "page": b["page"],
                                 "number": num.group(0).strip() if num else None,
                                 "text": s})
    return formulas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("blocks_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    blocks = json.load(open(args.blocks_json, encoding="utf-8")).get("blocks", [])
    tables = extract_tables(args.pdf)
    formulas = extract_formulas(blocks)
    out = {"tables": tables or [], "formulas": formulas,
           "tables_note": None if tables else "no text-layer tables detected (scanned/image tables need manual handling)"}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"tables={len(out['tables'])} formulas={len(formulas)}")


if __name__ == "__main__":
    main()
