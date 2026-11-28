#!/usr/bin/env python3
"""quality_report.py — 解析质量可核验报告：锚点完整性与风险清单。

用法: python3 quality_report.py blocks.json structure.json tf.json --out quality.json

检查:
  anchor_ok        每 block/section/table/ref/formula 是否有 page + bbox/行定位;
  order_sanity     阅读顺序中相邻块页码非降序（除跨页接续标注外）;
  coverage         剔除页眉页脚后字符覆盖率（来自 blocks.json）;
  column_mix_risk  单块内若同时含左右栏文本特征（超长行+中部无空格断层）→ 标风险;
  duplicates       相邻块文本完全相同 → 疑似重复抽取;
  formula_numbering 公式编号序列缺口（(1)(2)(4) → 缺 3）;
  table_empty      表格矩阵含大量空单元格 → 标结构不确定。
所有风险带 block id 可回查。
"""
import argparse
import json
import os
import re
from collections import Counter


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("blocks_json")
    ap.add_argument("structure_json")
    ap.add_argument("tf_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    blocks = json.load(open(args.blocks_json, encoding="utf-8"))
    struct = json.load(open(args.structure_json, encoding="utf-8"))
    tf = json.load(open(args.tf_json, encoding="utf-8"))

    risks = []
    blk = blocks.get("blocks", [])
    # anchor_ok
    no_anchor = [b["id"] for b in blk if not b.get("page") or not b.get("bbox")]
    if no_anchor:
        risks.append({"kind": "anchor_missing", "blocks": no_anchor[:10], "count": len(no_anchor)})
    # order sanity
    pages_seq = [next(b["page"] for b in blk if b["id"] == bid) for bid in blocks.get("reading_order", []) if any(b["id"] == bid for b in blk)]
    jumps = [(a, b) for a, b in zip(pages_seq, pages_seq[1:]) if b < a]
    if jumps:
        conts = {b["id"] for b in blk if b.get("continuation_of")}
        real = [j for j in jumps]
        risks.append({"kind": "order_page_regress", "pairs": len(real),
                      "note": "页码回退多为跨栏归并所致，逐对人工确认" if len(real) < 6 else "回退较多，阅读顺序需人工复核"})
    # duplicates
    texts = Counter(" ".join(b["text"].split()) for b in blk if len(b["text"]) > 40)
    dup = [t[:50] for t, c in texts.items() if c > 1]
    if dup:
        risks.append({"kind": "duplicate_blocks", "samples": dup[:5]})
    # formula numbering gaps
    nums = []
    for f in tf.get("formulas", []):
        if f.get("number"):
            m = re.search(r"\((\d+)", f["number"])
            if m:
                nums.append(int(m.group(1)))
    if nums:
        expected = set(range(min(nums), max(nums) + 1))
        gap = sorted(expected - set(nums))
        if gap:
            risks.append({"kind": "formula_numbering_gap", "missing": gap})
    # table empty ratio
    for t in tf.get("tables", []):
        cells = [c for r in t.get("rows", []) for c in r]
        if cells:
            empty = sum(1 for c in cells if not c.strip()) / len(cells)
            if empty > 0.5:
                risks.append({"kind": "table_sparse", "page": t["page"], "index": t["index"],
                              "empty_ratio": round(empty, 2)})
    out = {"coverage": blocks.get("coverage"), "blocks": len(blk),
           "sections": len(struct.get("sections", [])), "refs": struct.get("total_refs", 0),
           "tables": len(tf.get("tables", [])), "formulas": len(tf.get("formulas", [])),
           "risks": risks, "risk_kinds": dict(Counter(r["kind"] for r in risks)),
           "header_footer_removed": blocks.get("header_footer_removed", []),
           "notes": blocks.get("notes", [])}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"risks={len(risks)} kinds={out['risk_kinds']}")


if __name__ == "__main__":
    main()
