#!/usr/bin/env python3
"""figure_check.py — 出图复核（单/多面板）。

F1 导出件/非空白；F2 轴标目/单位；F3 图注（SD/n/方法/面板）；F4 数值回算；
F5 Okabe-Ito/灰度；F6 字号；F7 画布/dpi；F8 图型；F9 CJK 字体；
F10 统计量回算一致（p/检验/相关）；F11 多面板编号；F12 数据 sha；
F13 真实文字包围盒重叠（make_figure 渲染后用 matplotlib 计算）。
"""
import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402
import input_resolver  # noqa: E402
import panel_logic  # noqa: E402

OKABE = {c.lower() for c in ["#0072b2", "#e69f00", "#009e73", "#cc79a7", "#d55e00",
                             "#56b4e9", "#f0e442", "#000000"]}


def rel_luminance(hexc):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(u):
        return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _close(a, b, rel=1e-6):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) <= max(1e-9, abs(float(b)) * rel)


def _cmp_computed(chart, meta_c, new_c, errors):
    if chart in ("bar", "barh", "grouped_bar", "heatmap", "line"):
        mm = {(str(c.get("x")), c.get("hue")): c for c in meta_c}
        nn = {(str(c.get("x")), c.get("hue")): c for c in new_c}
        if set(mm) != set(nn):
            errors.append("F4 group keys mismatch: meta=%s recomputed=%s" % (sorted(mm), sorted(nn)))
            return
        for key in nn:
            a, b = mm[key], nn[key]
            if a.get("n") != b.get("n") or not _close(a.get("mean"), b.get("mean")) or not _close(a.get("sd"), b.get("sd")):
                errors.append("F4 group %s mismatch: meta n=%s mean=%s sd=%s vs recomputed n=%s mean=%s sd=%s" % (
                    key, a.get("n"), a.get("mean"), a.get("sd"), b.get("n"), b.get("mean"), b.get("sd")))
    elif chart == "scatter":
        a = (meta_c or [{}])[0]
        b = (new_c or [{}])[0]
        if a.get("n_points") != b.get("n_points"):
            errors.append("F4 scatter n_points mismatch")
        for k in ("pearson_r", "pearson_p", "spearman_rho", "spearman_p"):
            if not _close(a.get(k), b.get(k)):
                errors.append("F4 scatter %s mismatch" % k)
    elif chart == "hist":
        a = (meta_c or [{}])[0]
        b = (new_c or [{}])[0]
        if a.get("n_points") != b.get("n_points") or not _close(a.get("min"), b.get("min")) or not _close(a.get("max"), b.get("max")):
            errors.append("F4 hist summary mismatch")


def _cmp_stats(meta_st, new_st, errors, prefix):
    if meta_st is None and new_st is None:
        return
    if meta_st is None:
        if new_st and new_st.get("p") is not None:
            errors.append("%s missing stats in meta; recomputed p=%s" % (prefix, new_st.get("p")))
        return
    # 允许 not applicable 的明确原因
    if meta_st.get("method") == "not applicable":
        return
    if not _close(meta_st.get("p"), (new_st or {}).get("p"), rel=1e-5):
        errors.append("%s p mismatch: meta=%s recomputed=%s" % (prefix, meta_st.get("p"), (new_st or {}).get("p")))
    for k in ("statistic", "df1", "df2", "df", "z"):
        if k in meta_st and not _close(meta_st.get(k), (new_st or {}).get(k), rel=1e-5):
            errors.append("%s %s mismatch: meta=%s recomputed=%s" % (prefix, k, meta_st.get(k), (new_st or {}).get(k)))
    if (meta_st.get("posthoc") or []) or ((new_st or {}).get("posthoc") or []):
        mp = {(p["pair"][0], p["pair"][1]): p for p in meta_st.get("posthoc") or []}
        np_ = {(p["pair"][0], p["pair"][1]): p for p in (new_st or {}).get("posthoc") or []}
        if set(mp) != set(np_):
            errors.append("%s posthoc pairs mismatch" % prefix)
        else:
            for key in np_:
                if not _close(mp[key].get("p_adj"), np_[key].get("p_adj"), rel=1e-5):
                    errors.append("%s posthoc %s p_adj mismatch" % (prefix, key))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--caption", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = json.load(open(args.plan, encoding="utf-8-sig"))
    rawprof = json.load(open(args.profile, encoding="utf-8-sig"))
    prof = rawprof["profiles"][0] if isinstance(rawprof, dict) and rawprof.get("profiles") else rawprof[0]
    meta = json.load(open(args.meta, encoding="utf-8-sig"))
    cap = open(args.caption, encoding="utf-8").read() if args.caption and os.path.exists(args.caption) else ""
    panels = plan.get("panels") or [plan]
    errors, warnings, stats = [], [], {}

    # F1 导出件 + 非空白
    files = meta.get("files", {})
    png, pdf = files.get("png"), files.get("pdf")
    if not png or not os.path.exists(png):
        errors.append("F1 png missing")
    else:
        try:
            from PIL import Image  # type: ignore
            im = Image.open(png)
            dpi = im.info.get("dpi", (0, 0))
            stats["png_dpi"] = [round(float(x), 1) for x in dpi]
            stats["png_px"] = list(im.size)
            if max(dpi) < 299:
                errors.append("F1 png dpi %s < 300" % (stats["png_dpi"],))
            rgb = im.convert("RGB")
            ext = rgb.getextrema()
            if all(ex[0] == ex[1] for ex in ext):
                errors.append("F1 png is a single blank color")
            stats["image_nonblank"] = True
        except ImportError:
            warnings.append("F1 PIL unavailable; cannot verify png dpi/blank")
    if not pdf or not os.path.exists(pdf) or os.path.getsize(pdf) < 2000:
        errors.append("F1 pdf missing or too small")
    else:
        stats["pdf_bytes"] = os.path.getsize(pdf)
    if len(panels) > 1:
        stats["n_panels"] = len(panels)

    # F2 轴标目 + 单位（每面板）
    for p in panels:
        xl, yl = p.get("x_label", ""), p.get("y_label", "")
        if not xl.strip() and p.get("chart") != "hist":
            errors.append("F2 panel %s x_label empty" % p.get("id"))
        if not yl.strip():
            errors.append("F2 panel %s y_label empty" % p.get("id"))
        for colname, label in ((p.get("x"), xl), (p.get("y"), yl)):
            if p.get("chart") == "hist" and colname == p.get("y"):
                label = xl
            c = next((c for c in prof["columns"] if c["name"] == colname), None)
            if c and c.get("unit") and c["unit"] not in label:
                errors.append("F2 label %r missing unit %r" % (label, c["unit"]))

    # F3 图注
    stats["caption_len"] = len(cap)
    if not cap.strip():
        errors.append("F3 caption missing")
    else:
        if not any(k in cap for k in ("SD", "sd", "标准差")) and not any(k in cap for k in ("SEM", "CI", "置信区间")):
            errors.append("F3 caption lacks error-bar definition")
        if "n =" not in cap and "n=" not in cap:
            errors.append("F3 caption lacks sample size (n = ...)")
        if not any(k in cap for k in ("描述性", "mean", "均值", "检验", "统计方法", "相关")):
            errors.append("F3 caption lacks statistical method")
        if "Holm" not in cap:
            warnings.append("F3 caption does not mention Holm correction")
        if "A." not in cap:
            warnings.append("F3 caption may lack panel labels")

    # 源数据加载（用于 F4/F10/F12）
    case = input_resolver.load_case(case_path=plan.get("case_path") or "")[0] if plan.get("case_path") else {}
    path = meta.get("data") or plan.get("dataset")
    rows = []
    if path and os.path.exists(path):
        t = dataio.load_table(path, plan.get("table"), case=case, query=plan.get("query"))
        rows = t["rows"]
        if meta.get("data_sha256"):
            actual = hashlib.sha256(open(path, "rb").read()).hexdigest()
            if actual != meta["data_sha256"]:
                errors.append("F12 data sha256 mismatch vs meta")
        stats["rows"] = len(rows)
    else:
        errors.append("F4 source data missing")

    meta_panels = meta.get("panels") or []
    if len(meta_panels) != len(panels):
        errors.append("F11 meta panels %d != plan panels %d" % (len(meta_panels), len(panels)))
    for i, p in enumerate(panels):
        if len(panels) > 1 and not p.get("id"):
            errors.append("F11 panel %d has no label" % i)
        recalc = panel_logic.compute_panel(p, rows)
        mp = meta_panels[i] if i < len(meta_panels) else {}
        _cmp_computed(p.get("chart"), mp.get("computed") or [], recalc.get("computed") or [], errors)
        if p.get("chart") in ("bar", "barh", "grouped_bar", "heatmap", "line"):
            if p.get("hue") and p.get("chart") == "grouped_bar":
                # 比较各 hue 的 p，而不是整体
                for j, st in enumerate(recalc.get("hue_tests") or []):
                    mst = ((mp.get("hue_tests") or [{}])[j]) if j < len(mp.get("hue_tests") or []) else {}
                    _cmp_stats(mst, st, errors, "F10 panel %s hue %s" % (p.get("id"), st.get("hue")))
            else:
                _cmp_stats(mp.get("stats"), recalc.get("stats"), errors, "F10 panel %s" % p.get("id"))
        elif p.get("chart") == "scatter":
            mc = (mp.get("correlation") or {})
            nc = recalc.get("correlation") or {}
            for k in ("pearson_r", "pearson_p", "spearman_rho", "spearman_p", "n"):
                if not _close(mc.get(k), nc.get(k), rel=1e-5):
                    errors.append("F10 panel %s correlation %s mismatch" % (p.get("id"), k))
            if nc.get("pearson_p") is not None and "p=" not in cap and "p =" not in cap:
                warnings.append("F3 caption lacks correlation p value")
        # 显著性标记：bar 面板必须在 caption/meta 中有 p 或 reason
        if p.get("chart") in ("bar", "barh", "grouped_bar") and p.get("significance", True):
            st = mp.get("stats") or {}
            if st and st.get("method") == "not applicable":
                warnings.append("F10 panel %s not tested: %s" % (p.get("id"), st.get("reason")))
            elif st and st.get("p") is not None:
                if "p=" not in cap and "p =" not in cap:
                    errors.append("F10 panel %s has p but caption has no p annotation" % p.get("id"))
        # 彩色色标范围检查
        if mp.get("colorbar"):
            cb = mp["colorbar"]
            if cb.get("vmin") != cb.get("source_min") or cb.get("vmax") != cb.get("source_max"):
                errors.append("F10 panel %s colorbar range not aligned with source" % p.get("id"))

    # F5 配色
    colors = meta.get("palette_colors", [])
    bad = [c for c in colors if c.lower() not in OKABE]
    if bad:
        errors.append("F5 non-Okabe-Ito colors: %s" % bad)
    lums = sorted(rel_luminance(c) for c in colors[:4])
    mingap = min((b - a) for a, b in zip(lums, lums[1:])) if len(lums) > 1 else 0
    stats["min_luminance_gap_first4"] = round(mingap, 4)
    if len(lums) > 1 and mingap < 0.03:
        errors.append("F5 grayscale-distinguishable gap %.3f < 0.03" % mingap)

    # F6 字号 / F7 画布
    rc = meta.get("rc", {})
    minfs = min([v for v in rc.values() if isinstance(v, (int, float)) and v < 100] or [0])
    stats["min_font_pt"] = minfs
    if minfs and minfs < 7:
        errors.append("F6 min font size %.1f < 7pt" % minfs)
    w = meta.get("width_mm")
    if w and not (70 <= w <= 190):
        errors.append("F7 width %.0f mm outside 70-190" % w)
    if (rc.get("savefig.dpi") or plan.get("dpi", 0)) < 300:
        errors.append("F7 dpi < 300")

    # F8 图型
    for p in panels:
        if p.get("chart") == "pie":
            errors.append("F8 pie chart not allowed for unordered categories")
        if p.get("chart") == "bar":
            xc = next((c for c in prof["columns"] if c["name"] == p.get("x")), None)
            if xc and xc.get("unique", 0) > 8:
                warnings.append("F8 panel %s bar with %d categories (>8): consider barh" % (p.get("id"), xc["unique"]))
    if meta.get("missing_cjk_glyphs"):
        warnings.append("F9 CJK font missing in matplotlib; Chinese labels may render as boxes - install/point a CJK font")
    # F11 面板编号
    if len(panels) > 1:
        for p in panels:
            if p.get("id") and (p["id"] + ".") not in cap:
                warnings.append("F11 caption may lack panel label %s" % p.get("id"))
        labels = [p.get("id") for p in panels]
        if labels != [chr(ord("A") + i) for i in range(len(labels))]:
            warnings.append("F11 panel labels not A/B/C order: %s" % labels)

    # F13 真实文字 bbox 重叠（来自 make_figure 渲染后审计）
    layout = meta.get("layout")
    if layout is None:
        errors.append("F13 no text-bbox layout audit in figure_meta")
    else:
        overlaps = layout.get("overlaps") or []
        stats["text_count"] = layout.get("text_count")
        stats["text_overlaps"] = len(overlaps)
        if overlaps:
            errors.append("F13 text bbox overlaps (%d): %s" % (
                len(overlaps), "; ".join("%r x %r" % (o.get("a"), o.get("b")) for o in overlaps[:6])))

    rep = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings, "stats": stats,
           "chart": plan.get("chart"), "files": files, "panels": len(panels)}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("figure_check: %s | errors=%d warnings=%d panels=%d" % (
        "PASS" if rep["ok"] else "FAIL", len(errors), len(warnings), len(panels)))
    for e in errors[:20]:
        print("  -", e)
    sys.exit(0 if rep["ok"] else 6)


if __name__ == "__main__":
    main()
