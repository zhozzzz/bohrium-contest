#!/usr/bin/env python3
"""make_figure.py — 多面板/单面板出图：均值±SD、n、显著性标记、图注、300dpi PNG + PDF。

数据全部从源表现算；支持 chart_plan.panels；每个 panel 记录 computed/stats 到 figure_meta.json。
"""
import argparse
import datetime
import hashlib
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402
import input_resolver  # noqa: E402
import panel_logic  # noqa: E402

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.text import Text  # noqa: E402

OKABE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00", "#56B4E9", "#F0E442", "#000000"]
CJK_CANDIDATES = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC", "WenQuanYi Zen Hei",
                  "WenQuanYi Micro Hei", "Microsoft YaHei", "SimHei", "SimSun", "Arial Unicode MS"]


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


def bar_text_color(bg="#0072B2"):
    return "#FFFFFF" if rel_luminance(bg) < 0.48 else "#111111"


def find_text_overlaps(fig):
    """真实绘图后的 text bbox 两两重叠（F13）。只收集实际可见的轴文本/刻度/图例/面板标注。"""
    fig.canvas.draw()
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    items = []
    seen = set()

    def add(t):
        if t is None or id(t) in seen:
            return
        seen.add(id(t))
        try:
            txt = t.get_text()
            if not t.get_visible() or not txt or not txt.strip():
                return
            bb = t.get_window_extent(renderer=renderer)
        except Exception:  # noqa: BLE001
            return
        if bb.width <= 0 or bb.height <= 0:
            return
        items.append((txt, bb, t))

    def in_view(v, lim):
        try:
            return min(lim) <= float(v) <= max(lim)
        except Exception:  # noqa: BLE001
            return True

    for ax in fig.axes:
        if not ax.get_visible():
            continue
        for t in ax.texts:
            add(t)
        for t in (ax.title, ax.xaxis.label, ax.yaxis.label,
                  ax.xaxis.get_offset_text(), ax.yaxis.get_offset_text()):
            add(t)
        for loc, lab in zip(ax.get_xticks(), ax.get_xticklabels()):
            if in_view(loc, ax.get_xlim()):
                add(lab)
        for loc, lab in zip(ax.get_yticks(), ax.get_yticklabels()):
            if in_view(loc, ax.get_ylim()):
                add(lab)
        leg = ax.get_legend()
        if leg is not None:
            for t in leg.get_texts():
                add(t)
    for t in fig.texts:
        add(t)
    overlaps = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            ta, a, ta_obj = items[i]
            tb, b, tb_obj = items[j]
            x0, x1 = max(a.x0, b.x0), min(a.x1, b.x1)
            y0, y1 = max(a.y0, b.y0), min(a.y1, b.y1)
            if x1 <= x0 or y1 <= y0:
                continue
            area = (x1 - x0) * (y1 - y0)
            minarea = min(a.width * a.height, b.width * b.height)
            if area > max(4.0, 0.08 * minarea):
                overlaps.append({"a": ta[:80], "b": tb[:80], "area": round(float(area), 1),
                                 "a_bbox": [round(float(v), 1) for v in (a.x0, a.y0, a.x1, a.y1)],
                                 "b_bbox": [round(float(v), 1) for v in (b.x0, b.y0, b.x1, b.y1)]})
    return {"text_count": len(items), "overlaps": overlaps[:20], "n_overlaps": len(overlaps)}


def _p(p):
    if p is None:
        return "NA"
    return ("%.2e" % p) if p < 0.001 else ("%.3f" % p)


def _method_stats_text(stats):
    if not stats:
        return "未做统计检验。"
    method = stats.get("method", "")
    if stats.get("p") is None:
        return "%s；未做/无法做检验：%s" % (method, stats.get("reason", "insufficient data"))
    text = "%s，p=%s（%s）" % (method, _p(stats.get("p")), "显著" if stats.get("p", 1) < 0.05 else "不显著")
    if stats.get("posthoc"):
        text += "；两两比较用 Holm 校正"
    if stats.get("letters"):
        text += "；柱上字母为紧凑字母显示（共享字母＝Holm 后不显著）"
    return text


def _panel_n(calc, chart):
    if chart in ("bar", "barh", "grouped_bar", "heatmap"):
        return [d.get("n") for d in calc.get("computed", [])]
    if chart == "scatter":
        return [calc.get("correlation", {}).get("n")]
    if chart == "hist":
        return [len(calc.get("hist") or [])]
    return [d.get("n") for d in calc.get("computed", [])]


def _draw_sig_vertical(ax, calc, stats):
    k = len(calc.get("groups") or [])
    if k < 2 or not stats or stats.get("p") is None:
        return
    tops = [(g.get("mean") or 0) + (g.get("sd") or 0) for g in calc["groups"]]
    ymax = max(tops) if tops else 1.0
    ymax = ymax if ymax > 0 else 1.0
    step = ymax * 0.12
    if k > 4 and stats.get("letters"):
        for i, g in enumerate(calc["groups"]):
            ax.text(i, tops[i] + step * 0.15, stats["letters"].get(g["name"], ""),
                    ha="center", va="bottom", fontsize=7, fontweight="bold")
        ax.text(0.02, 0.97, "global p=%s" % _p(stats.get("p")), transform=ax.transAxes,
                va="top", fontsize=7)
        return
    pairs = stats.get("posthoc") or []
    pairs = [p for p in pairs if p.get("p_adj") is not None][:6]
    if not pairs:
        return
    placed = []
    for p in sorted(pairs, key=lambda x: (x["pair"][1] - x["pair"][0], x["pair"][0], x["pair"][1])):
        i, j = p["pair"]
        lvl = 0
        while any(q["lvl"] == lvl and not (j < q["i"] or i > q["j"]) for q in placed):
            lvl += 1
        y = ymax * 1.08 + lvl * step
        ax.plot([i, i, j, j], [tops[i] + step * 0.2, y, y, tops[j] + step * 0.2],
                color="#333333", lw=0.8, clip_on=False)
        ax.text((i + j) / 2.0, y + step * 0.12, p.get("stars") or ("*" if p["p_adj"] < 0.05 else "ns"),
                ha="center", va="bottom", fontsize=7)
        placed.append({"i": i, "j": j, "lvl": lvl})
    ax.set_ylim(0, max(ymax * 1.35, ymax + step * (len(placed) + 2)))


def _draw_panel(ax, panel, calc, fig, cjk):
    chart = panel["chart"]
    label = panel.get("id", "")
    stats = calc.get("stats") or {}
    if chart in ("bar", "barh"):
        xs = [d["x"] for d in calc["computed"]]
        means = [d["mean"] for d in calc["computed"]]
        errs = [d["sd"] or 0 for d in calc["computed"]]
        if chart == "bar":
            pos = list(range(len(xs)))
            ax.bar(pos, means, yerr=errs, capsize=3, color=OKABE[0], width=0.65,
                   error_kw={"elinewidth": 0.9, "ecolor": "#333333"})
            ax.set_xticks(pos)
            ax.set_xticklabels(xs, rotation=30 if len(xs) > 4 else 0, ha="right" if len(xs) > 4 else "center")
            for i, d in enumerate(calc["computed"]):
                ax.text(i, max(means + [1]) * 0.025, "n=%d" % d["n"], ha="center", va="bottom",
                        fontsize=7, color=bar_text_color(OKABE[0]), fontweight="bold", clip_on=True)
            ax.set_ylim(bottom=0)
            _draw_sig_vertical(ax, calc, stats)
        else:
            pos = list(range(len(xs)))[::-1]
            ax.barh(pos, means, xerr=errs, capsize=3, color=OKABE[0], height=0.65,
                    error_kw={"elinewidth": 0.9, "ecolor": "#333333"})
            ax.set_yticks(pos)
            ax.set_yticklabels(xs)
            for i, d in enumerate(calc["computed"]):
                ax.annotate("n=%d" % d["n"], (d["mean"] + (d["sd"] or 0), pos[i]), xytext=(2, 0),
                            textcoords="offset points", va="center", fontsize=7, color="#333333")
            if stats.get("letters"):
                for i, d in enumerate(calc["computed"]):
                    ax.text(d["mean"] + (d["sd"] or 0) + max(means + [1]) * 0.16, pos[i],
                            stats["letters"].get(d["x"], ""), va="center", fontsize=7, fontweight="bold")
            if stats.get("p") is not None:
                ax.text(0.98, 0.02, "global p=%s" % _p(stats["p"]), transform=ax.transAxes,
                        ha="right", va="bottom", fontsize=7)
            if stats.get("p") is not None:
                ax.set_title(ax.get_title() + "  (p=%s)" % _p(stats["p"]), fontsize=9)
    elif chart == "grouped_bar":
        xs = sorted({d["x"] for d in calc["computed"]})
        hues = sorted({d["hue"] for d in calc["computed"]})
        k = max(1, len(hues))
        width = 0.8 / k
        for j, hv in enumerate(hues):
            means, errs = [], []
            for xv in xs:
                d = next((c for c in calc["computed"] if c["x"] == xv and c["hue"] == hv), None)
                means.append(d["mean"] if d else 0)
                errs.append((d["sd"] or 0) if d else 0)
            pos = [i - 0.4 + width * (j + 0.5) for i in range(len(xs))]
            ax.bar(pos, means, width=width, yerr=errs, capsize=2.5, label=str(hv),
                   color=OKABE[j % len(OKABE)], error_kw={"elinewidth": 0.8, "ecolor": "#333333"})
        ax.set_xticks(range(len(xs)))
        ax.set_xticklabels(xs, rotation=20 if len(xs) > 3 else 0)
        ax.legend(frameon=False, ncol=min(4, k), loc="best", fontsize=7)
        ax.set_ylim(bottom=0)
        texts = []
        for st in calc.get("hue_tests") or []:
            texts.append("%s: p=%s" % (st.get("hue"), _p(st.get("p"))))
        if texts:
            ax.text(0.02, 0.97, "per-hue " + "; ".join(texts), transform=ax.transAxes,
                    va="top", fontsize=7)
    elif chart == "heatmap":
        xs = sorted({d["x"] for d in calc["computed"]})
        hues = sorted({d["hue"] for d in calc["computed"]})
        M = [[next((c["mean"] for c in calc["computed"] if c["x"] == xv and c["hue"] == hv), float("nan"))
              for xv in xs] for hv in hues]
        flat = [v for row in M for v in row if not math.isnan(v)]
        vmin, vmax = (min(flat), max(flat)) if flat else (0, 1)
        im = ax.imshow(M, aspect="auto", cmap="viridis", vmin=vmin, vmax=vmax)
        ax.set_xticks(range(len(xs)))
        ax.set_xticklabels(xs, rotation=20 if len(xs) > 3 else 0)
        ax.set_yticks(range(len(hues)))
        ax.set_yticklabels(hues)
        for i in range(len(hues)):
            for j in range(len(xs)):
                ax.text(j, i, "%.2f" % M[i][j], ha="center", va="center", fontsize=7, color="white")
        cb = fig.colorbar(im, ax=ax, fraction=0.05, pad=0.03)
        cb.set_label(panel.get("y_label", ""), fontsize=7)
        cb.ax.tick_params(labelsize=7)
        calc["colorbar"] = {"vmin": vmin, "vmax": vmax, "source_min": vmin, "source_max": vmax}
    elif chart == "line":
        xs = [d["x"] for d in calc["computed"]]
        ys = [d["mean"] for d in calc["computed"]]
        errs = [d["sd"] or 0 for d in calc["computed"]]
        ax.errorbar(range(len(xs)), ys, yerr=errs, marker="o", ms=3.5, lw=1.1, capsize=2.5,
                    color=OKABE[0], ecolor="#333333", elinewidth=0.8)
        ax.set_xticks(range(len(xs)))
        ax.set_xticklabels(xs, rotation=20 if len(xs) > 4 else 0)
        for i, d in enumerate(calc["computed"]):
            ax.annotate("n=%d" % d["n"], (i, d["mean"]), xytext=(0, 5), textcoords="offset points",
                        ha="center", fontsize=7)
    elif chart == "scatter":
        pts = calc.get("points") or []
        hs = sorted({p[2] for p in pts if p[2] is not None}) if panel.get("hue") else []
        if hs:
            for j, hv in enumerate(hs):
                sub = [p for p in pts if p[2] == hv]
                ax.scatter([p[0] for p in sub], [p[1] for p in sub], s=13, alpha=0.75,
                           color=OKABE[j % len(OKABE)], label=str(hv), edgecolors="none")
            ax.legend(frameon=False, loc="best", fontsize=7)
        else:
            ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=13, alpha=0.75,
                       color=OKABE[0], edgecolors="none")
        corr = calc.get("correlation") or {}
        text = "Pearson r=%s (p=%s)\nn=%d" % (
            ("%.2f" % corr["pearson_r"]) if corr.get("pearson_r") is not None else "NA",
            _p(corr.get("pearson_p")), corr.get("n") or 0)
        if corr.get("spearman_rho") is not None:
            text += "; Spearman ρ=%.2f" % corr["spearman_rho"]
        ax.text(0.02, 0.98, text, transform=ax.transAxes, va="top", fontsize=7)
    else:  # hist
        ys = calc.get("hist") or []
        ax.hist(ys, bins="auto", color=OKABE[0], edgecolor="white", linewidth=0.4)
        ax.annotate("n = %d" % len(ys), (0.98, 0.96), xycoords="axes fraction", ha="right", va="top", fontsize=7)
    if chart != "heatmap":
        if chart == "barh":
            ax.set_xlabel(panel.get("y_label", ""))
            ax.set_ylabel(panel.get("x_label", ""))
        else:
            ax.set_xlabel(panel.get("x_label", ""))
            ax.set_ylabel(panel.get("y_label", ""))
    ax.set_title(panel.get("title", ""), fontsize=8, pad=6)
    ax.margins(x=0.06)
    ax.text(-0.16, 1.10, label, transform=ax.transAxes, fontsize=10, fontweight="bold",
            va="bottom", clip_on=False)
    return stats


def _caption(plan, panels_meta):
    parts = []
    for pm in panels_meta:
        p = pm["panel"]
        chart = p["chart"]
        line = "%s. %s" % (p.get("id"), p.get("question") or p.get("title") or "")
        if chart in ("bar", "barh", "grouped_bar", "heatmap"):
            line += "｜柱高=均值，误差线=SD（样本标准差）；n = 每组样本数（见柱上标注）"
        elif chart == "line":
            line += "｜点/线=均值，误差线=SD；n = 每组样本数"
        elif chart == "scatter":
            line += "｜每个点=一个观测；未画误差线；r/p 见 panel"
        else:
            line += "｜直方图；n = 可用观测数"
        st = pm.get("stats")
        if st and st.get("method"):
            line += "；统计：%s" % _method_stats_text(st)
        elif pm.get("correlation"):
            c = pm["correlation"]
            line += "；相关：Pearson r=%s（p=%s，n=%d），Spearman ρ=%s" % (
                ("%.2f" % c["pearson_r"]) if c.get("pearson_r") is not None else "NA",
                _p(c.get("pearson_p")), c.get("n") or 0,
                ("%.2f" % c["spearman_rho"]) if c.get("spearman_rho") is not None else "NA")
        parts.append(line)
    parts.append("误差线定义：SD（样本标准差）。多重比较：Holm（若适用）。显著性：* p<0.05, ** p<0.01, *** p<0.001, ns。")
    parts.append("数据来源：%s%s；配色：Okabe-Ito 色盲友好；面板编号 A/B/C。" % (
        os.path.basename(plan.get("dataset", "")), (" / " + str(plan.get("table"))) if plan.get("table") else ""))
    return "\n".join(parts)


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
    case = {}
    if plan.get("case_path") and os.path.exists(plan["case_path"]):
        case, _ = input_resolver.load_case(case_path=plan["case_path"])
    path = args.data or plan["dataset"]
    if not os.path.exists(path):
        print("INPUT_MISSING:", path)
        sys.exit(3)
    t = dataio.load_table(path, plan.get("table"), case=case, query=plan.get("query"))
    rows = t["rows"]
    panels = plan.get("panels") or [plan]
    os.makedirs(args.out_dir, exist_ok=True)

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
    n = len(panels)
    ncols = 1 if n == 1 else 2
    nrows = 1 if n <= 2 else int(math.ceil(n / 2.0))
    w_in = plan.get("width_mm", 85) / 25.4
    h_in = plan.get("height_mm", 60) / 25.4
    fig, axes = plt.subplots(nrows, ncols, figsize=(w_in, h_in), squeeze=False, constrained_layout=True)
    axes_flat = [ax for row in axes for ax in row]
    panels_meta = []
    all_text = [plan.get("title", "")]
    for i, panel in enumerate(panels):
        ax = axes_flat[i]
        calc = panel_logic.compute_panel(panel, rows)
        st = _draw_panel(ax, panel, calc, fig, cjk)
        all_text += [panel.get("title", ""), panel.get("x_label", ""), panel.get("y_label", "")]
        panels_meta.append({"panel": panel, "panel_id": panel.get("id"),
                            "chart": panel.get("chart"), "computed": calc.get("computed"),
                            "stats": calc.get("stats"), "hue_tests": calc.get("hue_tests"),
                            "correlation": calc.get("correlation"), "groups": calc.get("groups"),
                            "colorbar": calc.get("colorbar"), "x_label": panel.get("x_label"),
                            "y_label": panel.get("y_label"), "stats_text": _method_stats_text(calc.get("stats"))})
    for ax in axes_flat[len(panels):]:
        ax.axis("off")
    # panel labels / suptitle may be clipped; save with tight bbox
    stem = args.stem
    files = {}
    for f in plan.get("formats", ["png", "pdf"]):
        fp = os.path.join(args.out_dir, "%s.%s" % (stem, f))
        fig.savefig(fp, dpi=plan.get("dpi", 300), bbox_inches="tight")
        files[f] = os.path.abspath(fp)
    # savefig 后再审计文字 bbox，确保 constrained_layout 已定稿
    layout = find_text_overlaps(fig)
    plt.close(fig)

    caption = _caption(plan, panels_meta)
    open(os.path.join(args.out_dir, "figure_caption.txt"), "w", encoding="utf-8").write(caption + "\n")
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    # 粗略检测 CJK 无字体时的非 ASCII 风险
    missing = [c for c in "".join(all_text) if ord(c) > 127 and not cjk]
    meta = {"plan": plan, "stem": stem, "data": os.path.abspath(path), "data_sha256": sha,
            "files": files, "panels": panels_meta,
            "computed": panels_meta[0].get("computed") if panels_meta else [],
            "rc": {"font.size": 8, "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
                   "legend.fontsize": 7, "savefig.dpi": plan.get("dpi", 300)},
            "palette_colors": OKABE, "cjk_font": cjk,
            "missing_cjk_glyphs": bool(missing),
            "luminance": {c: round(rel_luminance(c), 4) for c in OKABE[:4]},
            "width_mm": plan.get("width_mm"), "height_mm": plan.get("height_mm"),
            "layout": layout,
            "created": datetime.datetime.now().isoformat(timespec="seconds")}
    json.dump(meta, open(os.path.join(args.out_dir, "figure_meta.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("make_figure: panels=%d | files=%s | cjk_font=%s | missing_glyphs=%s" % (
        len(panels), list(files), cjk, bool(missing)))
    sys.exit(0)


if __name__ == "__main__":
    main()
