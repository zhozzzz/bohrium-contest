#!/usr/bin/env python3
"""contribution_check.py — 贡献条目与本文证据对齐：每条贡献须指回具体节/图/表。

用法: python3 contribution_check.py manuscript.md --inv inventory.json --out contribution_check.json

约定：贡献条目写法（成稿模板见 templates/）：
  - C1: ……（贡献描述）→ 证据：第 3.2 节方法 / Fig. 4 / Table 2
脚本抽取贡献条目（C1./(1)/贡献列表项）中的节号、图号、表号，
与 inventory 中实际存在的 headings/figures/tables 比对；指向不存在 → needs_human。
"""
import argparse
import json
import os
import re

CONTRIB_LINE_RE = re.compile(r"^\s*(?:[-*]|\d+\.|[（(]\d+[)）]|C\d+[:.、])\s*(.{10,400})$", re.M)
SEC_PTR_RE = re.compile(r"(?:第\s*)?(\d+(?:\.\d+)?)\s*节|Section\s+(\d+(?:\.\d+)?)", re.I)
FIG_PTR_RE = re.compile(r"(?:Fig\.?|Figure|图)\s*(\d+[a-z]?)", re.I)
TAB_PTR_RE = re.compile(r"(?:Table|表)\s*(\d+[a-z]?)", re.I)


def normalize_fig(x):
    return x.lower().rstrip("ab") if x else x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manuscript")
    ap.add_argument("--inv", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    text = open(args.manuscript, encoding="utf-8", errors="replace").read() if os.path.exists(args.manuscript) else ""
    inv = json.load(open(args.inv, encoding="utf-8"))
    draft = inv.get("draft", {})
    heads = [re.sub(r"^#+\s*", "", h) for h in draft.get("headings", [])]
    figs = set(normalize_fig(x) for x in draft.get("figures", []))
    tabs = set(normalize_fig(x) for x in draft.get("tables", []))

    items = []
    # 定位贡献段落：优先在 "贡献" 标题之后
    contrib_block = ""
    m = re.search(r"#{1,4}[^\n]*(贡献|Contribution)[^\n]*\n(.+?)(?:\n#{1,4}|\Z)", text, re.I | re.S)
    if m:
        contrib_block = m.group(2)
    for lm in CONTRIB_LINE_RE.finditer(contrib_block or text):
        line = lm.group(1).strip()
        secs = [a or b for a, b in SEC_PTR_RE.findall(line)]
        figs_p = [normalize_fig(x) for x in FIG_PTR_RE.findall(line)]
        tabs_p = [normalize_fig(x) for x in TAB_PTR_RE.findall(line)]
        has_ptr = bool(secs or figs_p or tabs_p)
        missing = []
        for s in secs:
            if not any(re.match(rf"^{re.escape(s)}(\D|$)", h) or h.startswith(s + " ") for h in heads):
                missing.append(f"第{s}节不存在")
        for f in figs_p:
            if figs and f not in figs:
                missing.append(f"Fig.{f} 不在图表清单")
        for t in tabs_p:
            if tabs and t not in tabs:
                missing.append(f"Table{t} 不在图表清单")
        items.append({"contribution": line[:200], "pointers": {"sections": secs, "figs": figs_p, "tables": tabs_p},
                      "has_evidence_pointer": has_ptr, "missing_evidence": missing})
    no_ptr = [i for i, items_ in enumerate(items) if not items_["has_evidence_pointer"]]
    result = {"contributions": items, "total": len(items),
              "without_pointer": len(no_ptr),
              "needs_human": [{"item": i, "reason": "contribution_without_evidence_pointer"} for i in no_ptr]
              + [{"item": idx, "reason": e} for idx, it in enumerate(items) for e in it["missing_evidence"]],
              "note": "图表清单为空时（PDF 未解析），指针存在即视为通过，人工复核" if not figs and not tabs else ""}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(f"contributions={len(items)} without_pointer={len(no_ptr)} needs_human={len(result['needs_human'])}")


if __name__ == "__main__":
    main()
