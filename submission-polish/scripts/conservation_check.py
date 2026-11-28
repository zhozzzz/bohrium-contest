#!/usr/bin/env python3
"""conservation_check.py — 润色守恒校验。

检查 edits.json 中每条 original→revised：
1. 占位符守恒（⟦Pn⟧ 逐字、同序、同数）；
2. 数值与引用标记守恒；
3. 限定强度守恒（映射表内等价替换才允许）；
4. 术语标准形一致（若有 term_table）。

不通过的条目 revised 回退为 original，type 改为 auto_reverted 并记录原因。

用法: python3 conservation_check.py edits.json --out conservation.json [--terms term_table.json]
edits.json: {"edits": [{unit_id, paragraph, original, revised, type, reason}], ...}
输出 conservation.json: {"checks": [...], "reverted": [...], "passed": true/false}
并把回退后的结果写回 edits.json（in-place 更新 revised/type/reason）。
"""
import argparse
import json
import os
import re

PH_RE = re.compile(r"\u27e6(P\d+)\u27e7")
NUM_RE = re.compile(r"[±~≈≥≤]?\s*-?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:[×x·*]\s*10\^?\{?-?\d+\}?|%|℃|°C|K|mm|cm|m|km|nm|μm|µm|ms|s|min|h|d|yr|GHz|MHz|kHz|Hz|GB|MB|KB|dB|eV|Pa|MPa|GPa|N|J|W|kW|MW|V|mV|kV|A|mA|g|kg|mg|μg|L|mL|mol|M)?")

# 限定强度档位: 0 最强(必然), 3 最弱(推测)。只允许同档或映射内替换。
HEDGE_GROUPS = [
    {"must", "shall", "必然", "一定", "证实", "证明"},                                  # 0
    {"indicate", "show", "demonstrate", "表明", "显示", "说明", "证实"},                # 1
    {"suggest", "imply", "提示", "暗示", "意味着"},                                      # 2
    {"may", "might", "could", "possibly", "perhaps", "believe", "expect", "likely",
     "可能", "或许", "有望", "或", "预计", "有望"},                                    # 3
]
HEDGE_LEVEL = {w: i for i, g in enumerate(HEDGE_GROUPS) for w in g}
# 允许的中英等价替换（跨语言润色时强度视为等价）
HEDGE_EQUIV = [("may", "可能"), ("might", "可能"), ("could", "可能"), ("suggest", "提示"),
               ("indicate", "表明"), ("show", "显示"), ("possibly", "或许"), ("must", "必须")]


def hedge_levels(text):
    lows = text.lower()
    return sorted(HEDGE_LEVEL[w] for w in HEDGE_LEVEL if re.search(r"\b" + re.escape(w) + r"\b", lows)
                   or w in text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("edits_json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--terms", default=None)
    args = ap.parse_args()

    edits_data = json.load(open(args.edits_json, encoding="utf-8"))
    edits = edits_data.get("edits", [])
    terms = []
    if args.terms and os.path.exists(args.terms):
        t = json.load(open(args.terms, encoding="utf-8"))
        terms = [x.get("canonical") or x.get("term") for x in t.get("term_table", []) if x]

    checks = []
    reverted = []

    for e in edits:
        if not e.get("revised") or e.get("revised") == e.get("original"):
            e.setdefault("type", "kept")
            continue
        orig, rev = e["original"], e["revised"]
        problems = []

        # 1. 占位符守恒
        ph_o, ph_r = PH_RE.findall(orig), PH_RE.findall(rev)
        if ph_o != ph_r:
            problems.append(f"placeholder mismatch: {ph_o} vs {ph_r}")

        # 2. 数值守恒（占位符内不算）
        def strip_ph(t):
            return NUM_RE.findall(PH_RE.sub(" ", t))
        num_o, num_r = strip_ph(orig), strip_ph(rev)
        if num_o != num_r:
            problems.append(f"number/unit mismatch: {num_o} vs {num_r}")

        # 3. 限定强度守恒
        lo, lr = hedge_levels(orig), hedge_levels(rev)
        if lo != lr:
            problems.append(f"hedge strength changed: {lo} -> {lr}")

        # 4. 术语标准形
        if terms:
            for t in terms:
                if not t:
                    continue
                var_pat = re.compile(re.escape(t), re.I)
                if var_pat.search(orig) and not var_pat.search(rev):
                    problems.append(f"canonical term dropped: {t}")

        if problems:
            e["revised"] = e["original"]
            e["type"] = "auto_reverted"
            e["reason"] = (e.get("reason", "") + " | reverted: " + "; ".join(problems)).strip(" |")
            reverted.append({"unit_id": e.get("unit_id"), "problems": problems})
        checks.append({"unit_id": e.get("unit_id"), "ok": not problems, "problems": problems})

    edits_data["conservation"] = {"reverted_count": len(reverted)}
    with open(args.edits_json, "w", encoding="utf-8") as f:
        json.dump(edits_data, f, ensure_ascii=False, indent=1)

    _write(args.out, {
        "passed": not reverted,
        "total": len(checks),
        "reverted_count": len(reverted),
        "reverted": reverted,
        "checks": checks,
        "rule": "placeholders, numbers/units, hedge strength and canonical terms must be conserved",
    })


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
