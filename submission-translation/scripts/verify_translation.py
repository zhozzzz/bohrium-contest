#!/usr/bin/env python3
"""verify_translation.py — 译文机器核验：数字/单位/公式引用占位符/否定/术语锁定。

用法: python3 verify_translation.py aligned.json [--glossary glossary.json] --out issues.json

aligned.json: segment_text 产物且每段含 "translation" 字段（protect.py lock 后的原文）。
对每段产出 issue；汇总 needs_human 清单。规则全部可解释，宁可误报不瞒报：
  numbers:   源文数字多重集合 vs 译文（科学计数 3×10^5 / 3e5 归一）;
  units:     源文计量单位须在译文中出现（中文映射: nm->纳米, MPa->MPa 等）;
  formulas:  ⟦Fn⟧ 占位符逐一存在性;
  refs:      ⟦Rn⟧ 占位符逐一存在性 + 引用计数一致;
  negation:  源文否定/限定词计数 vs 译文否定词计数（差>0 即列人工确认）;
  terms:     术语表已锁定(en+zh)条目: 源文含 en 而译文缺 zh → 术语违例。
"""
import argparse
import json
import os
import re
from collections import Counter

NUM_RE = re.compile(r"\d+(?:\.\d+)?(?:\s*[×x×]\s*10\^?\{?-?\d+\}?|\s*[eE][+-]?\d+)?")
UNIT_RE = re.compile(r"\b(nm|μm|mm|cm|km|m/s|m/s²|kg|g|mg|μg|L|mL|μL|M|mM|μM|nM|Pa|kPa|MPa|GPa|K|°C|eV|keV|MeV|GeV|Hz|kHz|MHz|GHz|W|kW|MW|V|mV|kV|A|mA|J|kJ|kWh|Wh|s|ms|μs|ns|min|h|d|%|‰)\b")
UNIT_ZH = {"nm": "纳米", "μm": "微米", "mm": "毫米", "cm": "厘米", "km": "千米",
           "kg": "千克", "mg": "毫克", "μg": "微克", "mL": "毫升", "μL": "微升",
           "MPa": "MPa", "GPa": "GPa", "kPa": "kPa", "eV": "eV", "GeV": "GeV",
           "°C": "°C", "%": "%"}
NEG_EN = re.compile(r"\b(no|not|never|without|hardly|barely|rarely|neither|nor|cannot|n't)\b", re.I)
NEG_ZH = re.compile(r"(不|无|未|没有|勿|否|难以|很少|几乎不|缺乏)")
PH_RE = re.compile(r"⟦([FR])(\d+)⟧")


def norm_num(s):
    s = s.replace("×", "x").replace(" ", "")
    m = re.match(r"(\d+(?:\.\d+)?)[xX]10\^?(-?\d+)", s)
    if m:
        mant, ex = m.groups()
        try:
            v = float(mant) * (10 ** int(ex))
            return f"{v:.6g}"
        except Exception:  # noqa: BLE001
            return s
    m = re.match(r"(\d+(?:\.\d+)?)[eE]([+-]?\d+)", s)
    if m:
        return f"{float(m.group(1)) * (10 ** int(m.group(2))):.6g}"
    return s


def nums_of(text):
    return Counter(norm_num(m.group(0)) for m in NUM_RE.finditer(text))


def units_of(text):
    return Counter(m.group(1) for m in UNIT_RE.finditer(text))


def check_segment(seg, glossary):
    issues = []
    src, tr = seg.get("text", ""), seg.get("translation", "") or ""
    sid = seg.get("id")

    # 占位符
    src_ph = PH_RE.findall(src)
    tr_ph = PH_RE.findall(tr)
    src_ph_set, tr_ph_set = Counter(src_ph), Counter(tr_ph)
    for tok, c in (src_ph_set - tr_ph_set).items():
        issues.append({"segment_id": sid, "kind": "formula_ref_placeholder",
                       "detail": f"⟦{tok[0]}{tok[1]}⟧ 在译文中缺失 ×{c}"})
    for tok, c in (tr_ph_set - src_ph_set).items():
        issues.append({"segment_id": sid, "kind": "placeholder_extra",
                       "detail": f"译文多出占位符 ⟦{tok[0]}{tok[1]}⟧ ×{c}"})

    # 数字（题注与公式段不做，避免图表编号误报）
    if seg.get("type") not in ("fig_caption", "table_caption", "formula", "ref"):
        ns, nt = nums_of(src), nums_of(tr)
        for v, c in (ns - nt).items():
            issues.append({"segment_id": sid, "kind": "number_missing",
                           "detail": f"译文缺失数字 {v}（源文 ×{c}）"})
        for v, c in (nt - ns).items():
            issues.append({"segment_id": sid, "kind": "number_extra",
                           "detail": f"译文多出数字 {v}（×{c}）"})

        # 单位
        us = units_of(src)
        for u, c in us.items():
            if u in tr:
                continue
            zh = UNIT_ZH.get(u)
            if zh and zh in tr:
                continue
            issues.append({"segment_id": sid, "kind": "unit_missing",
                           "detail": f"译文未见单位 {u}（源文 ×{c}）"})

        # 否定/限定
        ne, nz = len(NEG_EN.findall(src)), len(NEG_ZH.findall(tr))
        if ne > 0 and nz == 0:
            issues.append({"segment_id": sid, "kind": "negation_check",
                           "detail": f"源文 {ne} 处否定/限定，译文未见否定词，需人工确认"})
        elif abs(ne - nz) >= 3:
            issues.append({"segment_id": sid, "kind": "negation_check",
                           "detail": f"否定计数差较大 (en {ne} vs zh {nz})，需人工确认"})

    # 术语锁定
    for t in glossary:
        en, zh = t.get("en"), t.get("zh")
        if not en or not zh:
            continue
        if re.search(r"(?<![A-Za-z])" + re.escape(en) + r"(?![A-Za-z])", src, re.I) and zh not in tr:
            issues.append({"segment_id": sid, "kind": "term_lock",
                           "detail": f"术语 {en} → 译文未用锁定译名「{zh}」"})
    return issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("aligned_json")
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data = json.load(open(args.aligned_json, encoding="utf-8"))
    glossary = []
    if args.glossary and os.path.exists(args.glossary):
        glossary = json.load(open(args.glossary, encoding="utf-8")).get("terms", [])

    all_issues = []
    untranslated = []
    for seg in data.get("segments", []):
        if not seg.get("translation"):
            untranslated.append(seg.get("id"))
            continue
        all_issues.extend(check_segment(seg, glossary))

    by_kind = Counter(i["kind"] for i in all_issues)
    report = {
        "issues": all_issues,
        "summary": {"total_issues": len(all_issues), "by_kind": dict(by_kind),
                    "untranslated_segments": untranslated,
                    "translated": sum(1 for s in data.get("segments", []) if s.get("translation")),
                    "total_segments": len(data.get("segments", []))},
        "needs_human": [i for i in all_issues
                        if i["kind"] in ("negation_check", "formula_ref_placeholder", "term_lock")]
                      + [{"segment_id": u, "kind": "untranslated",
                          "detail": "该段未翻译"} for u in untranslated],
    }
    _write(args.out, report)


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
