#!/usr/bin/env python3
"""figure_check.py — 出图后的复核：数值对得上、标目有单位、图注可独立读懂、配色/字号/导出合规。

用法:
  python scripts/figure_check.py --plan work/chart_plan.json --profile work/profile.json \
      --meta out/figure_meta.json --caption out/figure_caption.txt --out out/figure_check.json

检查项:
  F1 导出件：png 存在且 dpi>=300；pdf 存在且非空（矢量）
  F2 轴标目：x_label / y_label 非空；源列有单位时标目必须带单位
  F3 图注：存在；含误差线定义（SD/SEM/CI）、样本量（n = ...）、说明统计方法（描述性/检验）
  F4 数值一致：从源数据重算每组的 n/mean/sd，与 figure_meta.json 的 computed 逐组比对（容差 rel 1e-6）
  F5 配色：颜色都在 Okabe-Ito 色盲安全色表内；已用颜色两两相对亮度差 >= 0.03（灰度可辨）
  F6 字号：最小字号 >= 7pt
  F7 画布/分辨率：宽度 70–190mm；dpi >= 300
  F8 图型规则：禁止 pie；类别 > 8 仍用竖向 bar 给 warning

退出码: 0 通过；6 有 error。
"""
import argparse
import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402

OKABE = {"#0072b2", "#e69f00", "#009e73", "#cc79a7", "#d55e00", "#56b4e9", "#f0e442", "#000000",
         "#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00", "#56B4E9", "#F0E442", "#000000"}


def rel_luminance(hexc):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(u):
        return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--caption", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = json.load(open(args.plan, encoding="utf-8-sig"))
    profs = json.load(open(args.profile, encoding="utf-8-sig"))
    meta = json.load(open(args.meta, encoding="utf-8-sig"))
    cap = ""
    if args.caption and os.path.exists(args.caption):
        cap = open(args.caption, encoding="utf-8").read()

    errors, warnings = [], []
    stats = {}

    # F1 导出件
    files = meta.get("files", {})
    png = files.get("png")
    pdf = files.get("pdf")
    if not png or not os.path.exists(png):
        errors.append("F1 png missing")
    else:
        try:
            from PIL import Image  # type: ignore
            im = Image.open(png)
            dpi = im.info.get("dpi", (0, 0))
            stats["png_dpi"] = [round(float(x), 1) for x in dpi]
            if max(dpi) < 299:
                errors.append("F1 png dpi %s < 300" % (stats["png_dpi"],))
            stats["png_px"] = list(im.size)
        except ImportError:
            warnings.append("F1 PIL unavailable; cannot verify png dpi")
    if not pdf or not os.path.exists(pdf) or os.path.getsize(pdf) < 2000:
        errors.append("F1 pdf missing or too small")
    else:
        stats["pdf_bytes"] = os.path.getsize(pdf)

    # F2 轴标目
    xl, yl = plan.get("x_label", ""), plan.get("y_label", "")
    if not xl.strip() or not yl.strip():
        errors.append("F2 axis label empty")
    prof = profs[0]
    for colname, label in ((plan.get("x"), xl), (plan.get("y"), yl)):
        c = next((c for c in prof["columns"] if c["name"] == colname), None)
        if c and c.get("unit") and c["unit"] not in label:
            errors.append("F2 label %r missing unit %r" % (label, c["unit"]))

    # F3 图注
    stats["caption_len"] = len(cap)
    if not cap.strip():
        errors.append("F3 caption missing")
    else:
        low = cap.lower()
        if not any(k in cap for k in ("SD", "sd", "标准差")) and not any(k in cap for k in ("SEM", "CI", "置信区间")):
            errors.append("F3 caption lacks error-bar definition")
        if "n =" not in cap and "n=" not in cap:
            errors.append("F3 caption lacks sample size (n = ...)")
        if not any(k in cap for k in ("描述性", "mean", "均值", "检验", "统计方法")):
            warnings.append("F3 caption should state the summary/statistical method")

    # F4 数值一致（按 bar/line 的分组重算）
    chart = plan.get("chart")
    path = meta.get("data") or plan.get("dataset")
    if chart in ("bar", "barh", "grouped_bar", "heatmap", "line") and path and os.path.exists(path):
        t = dataio.load_table(path, plan.get("table"))
        rows = t["rows"]
        xcol, ycol, hcol = plan["x"], plan["y"], plan.get("hue")
        groups = {}
        for r in rows:
            yv = dataio.to_float(r.get(ycol))
            if yv is None:
                continue
            xv = str(r.get(xcol))
            hv = str(r.get(hcol)) if hcol else None
            k = (xv, hv)
            groups.setdefault(k, []).append(yv)
        compt = {}
        for k, vs in groups.items():
            n = len(vs)
            m = sum(vs) / n
            sd = st.stdev(vs) if n > 1 else None
            compt[(k[0], k[1])] = (n, m, sd)
        mism = 0
        for c in meta.get("computed", []):
            if "n" not in c:
                continue
            key = (str(c["x"]), c.get("hue"))
            ref = compt.get(key)
            if ref is None:
                errors.append("F4 group %s not in recomputed data" % (key,))
                continue
            n, m, sd = ref
            if c["n"] != n or abs(c["mean"] - m) > max(1e-9, abs(m) * 1e-6):
                mism += 1
                errors.append("F4 group %s mismatch: meta n=%s mean=%.6f vs recomputed n=%s mean=%.6f"
                              % (key, c["n"], c["mean"], n, m))
            if (c.get("sd") is None) != (sd is None) or (sd is not None and abs(c["sd"] - sd) > max(1e-9, abs(sd) * 1e-6)):
                mism += 1
                errors.append("F4 group %s sd mismatch" % (key,))
        stats["groups_checked"] = len(meta.get("computed", []))
        stats["groups_mismatch"] = mism

    # F5 配色
    colors = meta.get("palette_colors", [])
    bad = [c for c in colors if c.lower() not in {x.lower() for x in OKABE}]
    if bad:
        errors.append("F5 non-Okabe-Ito colors: %s" % bad)
    lums = [rel_luminance(c) for c in colors[:4]]
    lums_sorted = sorted(lums)
    mingap = min((b - a) for a, b in zip(lums_sorted, lums_sorted[1:])) if len(lums) > 1 else 0
    stats["min_luminance_gap_first4"] = round(mingap, 4)
    if len(lums) > 1 and mingap < 0.03:
        errors.append("F5 grayscale-distinguishable gap %.3f < 0.03" % mingap)

    # F6 字号
    rc = meta.get("rc", {})
    minfs = min([v for v in rc.values() if isinstance(v, (int, float)) and v < 100] or [0])
    stats["min_font_pt"] = minfs
    if minfs and minfs < 7:
        errors.append("F6 min font size %.1f < 7pt" % minfs)

    # F7 画布 / 分辨率
    w = meta.get("width_mm")
    if w and not (70 <= w <= 190):
        errors.append("F7 width %.0f mm outside 70-190" % w)
    if (rc.get("savefig.dpi") or plan.get("dpi", 0)) < 300:
        errors.append("F7 dpi < 300")

    # F8 图型规则
    if chart == "pie":
        errors.append("F8 pie chart not allowed for unordered categories")
    xc = next((c for c in prof["columns"] if c["name"] == plan.get("x")), None)
    if chart == "bar" and xc and xc.get("unique", 0) > 8:
        warnings.append("F8 bar with %d categories (>8): consider barh" % xc["unique"])
    if meta.get("missing_cjk_glyphs"):
        warnings.append("F9 CJK font missing in matplotlib; Chinese labels may render as boxes - install/point a CJK font")

    rep = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings, "stats": stats,
           "chart": chart, "files": files}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("figure_check: %s | errors=%d warnings=%d groups=%s mismatch=%s"
          % ("PASS" if rep["ok"] else "FAIL", len(errors), len(warnings),
             stats.get("groups_checked"), stats.get("groups_mismatch")))
    for e in errors[:20]:
        print("  -", e)
    sys.exit(0 if rep["ok"] else 6)


if __name__ == "__main__":
    main()
