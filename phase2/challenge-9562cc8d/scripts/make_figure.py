#!/usr/bin/env python3
"""make_figure.py — 按 chart_plan.json 出图：均值±SD、组内 n、单位标目、色盲友好配色、300dpi PNG + 矢量 PDF。

用法:
  python scripts/make_figure.py --plan work/chart_plan.json --out-dir out/ [--stem figure] [--data path.csv]

产出:
  out/<stem>.png (>=300 dpi)  out/<stem>.pdf (矢量)  [out/<stem>.svg 若 plan.formats 含 svg]
  out/figure_caption.txt      图注（含误差线定义、n、统计方法、数据来源）
  out/figure_meta.json        计算值（每组的 n/mean/sd）、配色与字号记录、数据 sha256（供 figure_check 复核）

说明: 数值聚合（mean/sd）在脚本里现算并写入 meta，图上的每个高度/误差线都来自它；不做任何“手改数字”。
"""
import argparse
import datetime
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

OKABE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00", "#56B4E9", "#F0E442", "#000000"]
CJK_CANDIDATES = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC", "WenQuanYi Zen Hei",
                  "WenQuanYi Micro Hei", "Microsoft YaHei", "SimHei", "SimSun", "Arial Unicode MS"]
STEM_FRAME = ("x_label", "y_label", "chart", "palette")


def pick_cjk_font():
    names = {f.name for f in font_manager.fontManager.ttflist}
    for c in CJK_CANDIDATES:
        if c in names:
            return c
    return None


def rel_luminance(hexc):
    h = hexc.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(u):
        return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def ranks(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    r = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(a, b):
    n = len(a)
    if n < 2:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    return None if da == 0 or db == 0 else num / (da * db)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--stem", default="figure")
    ap.add_argument("--data", default="")
    args = ap.parse_args()

    plan = json.load(open(args.plan, encoding="utf-8-sig"))
    if plan.get("errors"):
        print("plan has errors:", plan["errors"])
        sys.exit(4)
    path = args.data or plan["dataset"]
    if not os.path.exists(path):
        print("INPUT_MISSING:", path)
        sys.exit(3)
    t = dataio.load_table(path, plan.get("table"))
    rows = t["rows"]
    xcol, ycol, hcol = plan["x"], plan["y"], plan.get("hue")
    chart = plan["chart"]
    os.makedirs(args.out_dir, exist_ok=True)

    # ---------- 聚合 ----------
    def pair(v):
        return dataio.to_float(v)

    if chart in ("bar", "barh", "grouped_bar", "heatmap"):
        groups = {}
        order = []
        for r in rows:
            yv = pair(r.get(ycol))
            if yv is None:
                continue
            xv = str(r.get(xcol))
            hv = str(r.get(hcol)) if hcol else "__all__"
            key = (xv, hv)
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(yv)
        computed = []
        for (xv, hv) in order:
            vs = groups[(xv, hv)]
            n = len(vs)
            mean = sum(vs) / n
            sd = (sum((v - mean) ** 2 for v in vs) / (n - 1)) ** 0.5 if n > 1 else None
            computed.append({"x": xv, "hue": None if hv == "__all__" else hv,
                             "n": n, "mean": mean, "sd": sd})
        if hcol is None:
            if chart == "barh":
                computed.sort(key=lambda d: -d["mean"])
            # bar: 保持数据里首次出现的组顺序（如 Control→Low→High），不按字母重排
    elif chart == "line":
        buckets = {}
        for r in rows:
            yv = pair(r.get(ycol))
            if yv is None:
                continue
            xv = r.get(xcol)
            buckets.setdefault(str(xv), []).append(yv)
        computed = []
        for k in sorted(buckets, key=lambda s: float(s) if s.replace(".", "", 1).lstrip("-").isdigit() else s):
            vs = buckets[k]
            n = len(vs)
            mean = sum(vs) / n
            sd = (sum((v - mean) ** 2 for v in vs) / (n - 1)) ** 0.5 if n > 1 else None
            computed.append({"x": k, "hue": None, "n": n, "mean": mean, "sd": sd})
    elif chart == "scatter":
        pts = []
        for r in rows:
            xv, yv = pair(r.get(xcol)), pair(r.get(ycol))
            if xv is None or yv is None:
                continue
            pts.append((xv, yv, str(r.get(hcol)) if hcol else None))
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        rho = pearson(ranks(xs), ranks(ys))
        computed = [{"n_points": len(pts), "spearman_rho": rho}]
    else:  # hist
        ys = [pair(r.get(ycol)) for r in rows]
        ys = [v for v in ys if v is not None]
        computed = [{"n_points": len(ys), "min": min(ys), "max": max(ys)}]

    # ---------- 画图 ----------
    cjk = pick_cjk_font()
    fams = [cjk] if cjk else []
    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": fams + ["DejaVu Sans", "Arial"],
        "font.size": 8, "axes.titlesize": 9, "axes.labelsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
        "axes.linewidth": 0.8, "xtick.major.width": 0.8, "ytick.major.width": 0.8,
        "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": plan.get("dpi", 300),
        "savefig.dpi": plan.get("dpi", 300), "pdf.fonttype": 42, "ps.fonttype": 42,
        "axes.unicode_minus": False,
    })
    missing_glyph_chars = [c for c in (plan["x_label"] + plan["y_label"] + plan.get("title", ""))
                           if ord(c) > 127 and cjk is None]
    w_in = plan.get("width_mm", 85) / 25.4
    h_in = plan.get("height_mm", 60) / 25.4
    fig, ax = plt.subplots(figsize=(w_in, h_in))

    def annotate_n(xpos, ytop, n):
        ax.annotate("n=%d" % n, (xpos, ytop), xytext=(0, 2), textcoords="offset points",
                    ha="center", va="bottom", fontsize=6.5, color="#333333")

    if chart in ("bar", "barh"):
        xs = [d["x"] for d in computed]
        means = [d["mean"] for d in computed]
        errs = [d["sd"] or 0 for d in computed]
        if chart == "bar":
            pos = range(len(xs))
            ax.bar(pos, means, yerr=[(min(e, m) if e else 0) for e, m in zip(errs, means)], capsize=3,
                   color=OKABE[0], width=0.65, error_kw={"elinewidth": 0.9, "ecolor": "#333333"})
            ax.set_xticks(list(pos))
            ax.set_xticklabels(xs, rotation=0)
            for i, d in enumerate(computed):
                annotate_n(i, d["mean"] + (d["sd"] or 0), d["n"])
        else:
            pos = list(range(len(xs)))[::-1]
            ax.barh(pos, means, xerr=errs, capsize=3, color=OKABE[0], height=0.65,
                    error_kw={"elinewidth": 0.9, "ecolor": "#333333"})
            ax.set_yticks(pos)
            ax.set_yticklabels(xs)
            for i, d in enumerate(computed):
                ax.annotate("n=%d" % d["n"], (d["mean"] + (d["sd"] or 0), pos[i]), xytext=(2, 0),
                            textcoords="offset points", va="center", fontsize=6.5, color="#333333")
    elif chart == "grouped_bar":
        xs = sorted({d["x"] for d in computed})
        hues = sorted({d["hue"] for d in computed})
        k = max(1, len(hues))
        width = 0.8 / k
        for j, hv in enumerate(hues):
            means = []
            errs = []
            ns = []
            for xv in xs:
                d = next((c for c in computed if c["x"] == xv and c["hue"] == hv), None)
                means.append(d["mean"] if d else 0)
                errs.append((d["sd"] or 0) if d else 0)
                ns.append(d["n"] if d else 0)
            pos = [i - 0.4 + width * (j + 0.5) for i in range(len(xs))]
            ax.bar(pos, means, width=width, yerr=errs, capsize=2.5, label="%s" % hv,
                   color=OKABE[j % len(OKABE)], error_kw={"elinewidth": 0.8, "ecolor": "#333333"})
        ax.set_xticks(range(len(xs)))
        ax.set_xticklabels(xs)
        ax.legend(frameon=False, ncol=min(4, k), loc="best")
    elif chart == "heatmap":
        xs = sorted({d["x"] for d in computed})
        hues = sorted({d["hue"] for d in computed})
        M = []
        for hv in hues:
            M.append([next((c["mean"] for c in computed if c["x"] == xv and c["hue"] == hv), float("nan")) for xv in xs])
        im = ax.imshow(M, aspect="auto", cmap="viridis")
        ax.set_xticks(range(len(xs)))
        ax.set_xticklabels(xs)
        ax.set_yticks(range(len(hues)))
        ax.set_yticklabels(hues)
        for i in range(len(hues)):
            for j in range(len(xs)):
                ax.text(j, i, "%.1f" % M[i][j], ha="center", va="center", fontsize=6.5, color="white")
        cb = fig.colorbar(im, ax=ax, fraction=0.05, pad=0.03)
        cb.set_label(plan["y_label"], fontsize=7)
        cb.ax.tick_params(labelsize=6.5)
    elif chart == "line":
        xs = [d["x"] for d in computed]
        ys = [d["mean"] for d in computed]
        errs = [d["sd"] or 0 for d in computed]
        ax.errorbar(range(len(xs)), ys, yerr=errs, marker="o", ms=3.5, lw=1.1, capsize=2.5,
                    color=OKABE[0], ecolor="#333333", elinewidth=0.8)
        ax.set_xticks(range(len(xs)))
        ax.set_xticklabels(xs)
    elif chart == "scatter":
        hs = sorted({p[2] for p in pts if p[2] is not None}) if hcol else []
        if hs:
            for j, hv in enumerate(hs):
                sub = [p for p in pts if p[2] == hv]
                ax.scatter([p[0] for p in sub], [p[1] for p in sub], s=13, alpha=0.75,
                           color=OKABE[j % len(OKABE)], label=hv, edgecolors="none")
            ax.legend(frameon=False, loc="best")
        else:
            ax.scatter(xs, ys, s=13, alpha=0.75, color=OKABE[0], edgecolors="none")
        rho = computed[0]["spearman_rho"]
        if rho is not None:
            ax.annotate("Spearman ρ = %.2f (n = %d)" % (rho, len(pts)), (0.02, 0.96),
                        xycoords="axes fraction", va="top", fontsize=7)
    else:  # hist
        ax.hist(ys, bins="auto", color=OKABE[0], edgecolor="white", linewidth=0.4)
        ax.annotate("n = %d" % len(ys), (0.98, 0.96), xycoords="axes fraction", ha="right", va="top", fontsize=7)

    if chart not in ("heatmap",):
        ax.set_xlabel(plan["x_label"] if chart not in ("hist",) else plan["y_label"])
        ax.set_ylabel(plan["y_label"] if chart not in ("hist",) else "Count")
    ax.set_title(plan.get("title", ""), pad=6)
    ax.margins(x=0.06)
    fig.tight_layout()

    stem = args.stem
    files = {}
    fmts = plan.get("formats", ["png", "pdf"])
    for f in fmts:
        fp = os.path.join(args.out_dir, "%s.%s" % (stem, f))
        fig.savefig(fp, dpi=plan.get("dpi", 300), bbox_inches="tight")
        files[f] = os.path.abspath(fp)
    plt.close(fig)

    # ---------- 图注 / meta ----------
    ns = [d.get("n") for d in computed if d.get("n")]
    n_desc = ("n = %s" % ("/".join(str(n) for n in sorted(set(ns))))) if ns else ("n = %d" % computed[0].get("n_points", 0))
    caption = (plan.get("caption_template") or "").replace("n = 每组样本数（见柱上标注）", n_desc)
    if not caption:
        caption = "%s；误差线为 SD；%s。" % (plan.get("title", ""), n_desc)
    open(os.path.join(args.out_dir, "figure_caption.txt"), "w", encoding="utf-8").write(
        caption + "\n\n[统计方法] 描述性统计（mean ± SD），未做假设检验。[误差线] SD（样本标准差）。[样本量] %s" % n_desc)

    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    lum = {c: round(rel_luminance(c), 4) for c in OKABE[:4]}
    meta = {"plan": plan, "stem": stem, "data": os.path.abspath(path), "data_sha256": sha,
            "files": files, "computed": computed,
            "rc": {"font.size": 8, "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
                   "legend.fontsize": 7, "savefig.dpi": plan.get("dpi", 300)},
            "palette_colors": OKABE, "cjk_font": cjk,
            "missing_cjk_glyphs": bool(missing_glyph_chars),
            "luminance": lum,
            "width_mm": plan.get("width_mm"), "height_mm": plan.get("height_mm"),
            "created": datetime.datetime.now().isoformat(timespec="seconds")}
    json.dump(meta, open(os.path.join(args.out_dir, "figure_meta.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("make_figure: %s | files=%s | groups=%d | cjk_font=%s | missing_glyphs=%s"
          % (chart, list(files), len(computed), cjk, bool(missing_glyph_chars)))
    sys.exit(0)


if __name__ == "__main__":
    main()
