#!/usr/bin/env python3
"""panel_logic.py — 从源数据计算 panel 的 n/mean/sd/统计检验（make_figure 与 figure_check 共用）。"""
import dataio
import stats_core


def method_code(hint):
    h = (hint or "").lower()
    if "mann" in h or "wilcox" in h:
        return "mann_whitney"
    if "kruskal" in h:
        return "kruskal"
    if "welch" in h and "anova" in h:
        return "welch_anova"
    if "anova" in h:
        return "anova"
    if "welch" in h:
        return "welch_t"
    return "auto"


def _sd(vals):
    if len(vals) < 2:
        return None
    m = sum(vals) / len(vals)
    return (sum((v - m) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5


def _pair_name(a, b):
    return "%s vs %s" % (a, b)


def cld_letters(group_info, posthoc):
    """紧凑字母显示：共享字母的组在 Holm 校正后不显著。"""
    names = [g["name"] for g in group_info]
    sig = set()
    for p in posthoc or []:
        if p.get("p_adj") is not None and p["p_adj"] < 0.05:
            i, j = p["pair"]
            sig.add((min(i, j), max(i, j)))
    order = sorted(range(len(names)), key=lambda i: -(group_info[i].get("mean") or 0))
    members = []
    out = {n: "" for n in names}
    for i in order:
        placed = False
        for li, mem in enumerate(members):
            if all((min(i, j), max(i, j)) not in sig for j in mem):
                mem.add(i)
                out[names[i]] += chr(ord("a") + li)
                placed = True
                break
        if not placed:
            li = len(members)
            members.append({i})
            out[names[i]] += chr(ord("a") + li)
    return out


def _with_posthoc(stats, group_names):
    if stats.get("p") is None:
        return stats
    if len(group_names) == 2 and not stats.get("posthoc"):
        stats["posthoc"] = [{"pair": (0, 1), "label": _pair_name(group_names[0], group_names[1]),
                             "p_raw": stats["p"], "p_adj": stats["p"]}]
    if (stats.get("posthoc") is not None) and len(group_names) <= 4:
        # 给图注/图上的星号用
        for p in stats["posthoc"]:
            p["stars"] = stats_core.stars(p.get("p_adj"))
    return stats


def compute_panel(panel, rows):
    chart = panel.get("chart")
    xcol, ycol, hcol = panel.get("x"), panel.get("y"), panel.get("hue")
    out = {"computed": [], "stats": None, "correlation": None, "groups": None, "points": None,
           "hist": None, "hue_tests": None}

    if chart in ("bar", "barh", "grouped_bar", "heatmap"):
        groups = {}
        order = []
        for r in rows:
            yv = dataio.to_float(r.get(ycol))
            if yv is None:
                continue
            xv = str(r.get(xcol))
            hv = str(r.get(hcol)) if hcol else None
            key = (xv, hv)
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(yv)
        computed = []
        for (xv, hv) in order:
            vs = groups[(xv, hv)]
            computed.append({"x": xv, "hue": hv, "n": len(vs), "mean": sum(vs) / len(vs),
                             "sd": _sd(vs)})
        if hcol is None:
            if chart == "barh":
                computed.sort(key=lambda d: -d["mean"])
            info = [{"name": d["x"], "n": d["n"], "mean": d["mean"], "sd": d["sd"]} for d in computed]
            by_x = {}
            for d in computed:
                by_x.setdefault(d["x"], []).extend(groups[(d["x"], None)])
            stats = stats_core.group_test(list(by_x.items()), method_code(panel.get("method_hint") or panel.get("stats_method")))
            stats = _with_posthoc(stats, list(by_x.keys()))
            if stats.get("posthoc") and len(info) > 4:
                stats["letters"] = cld_letters(info, stats["posthoc"])
            out.update({"computed": computed, "stats": stats, "groups": info})
        else:
            hue_tests = []
            for hv in sorted({d["hue"] for d in computed}):
                sub = {}
                for d in computed:
                    if d["hue"] == hv:
                        sub.setdefault(d["x"], []).extend(groups[(d["x"], hv)])
                st = stats_core.group_test(list(sub.items()), method_code(panel.get("method_hint") or panel.get("stats_method")))
                st = _with_posthoc(st, list(sub.keys()))
                st["hue"] = hv
                hue_tests.append(st)
            out.update({"computed": computed, "hue_tests": hue_tests,
                        "stats": {"method": "per-hue group tests", "hue_tests": hue_tests}})
    elif chart == "line":
        buckets = {}
        for r in rows:
            yv = dataio.to_float(r.get(ycol))
            if yv is None:
                continue
            buckets.setdefault(str(r.get(xcol)), []).append(yv)
        for k in sorted(buckets, key=lambda s: (float(s) if s.replace(".", "", 1).lstrip("-").isdigit() else s)):
            vs = buckets[k]
            out["computed"].append({"x": k, "hue": None, "n": len(vs), "mean": sum(vs) / len(vs), "sd": _sd(vs)})
    elif chart == "scatter":
        pts = []
        for r in rows:
            xv, yv = dataio.to_float(r.get(xcol)), dataio.to_float(r.get(ycol))
            if xv is None or yv is None:
                continue
            pts.append((xv, yv, str(r.get(hcol)) if hcol else None))
        corr = stats_core.correlation([p[0] for p in pts], [p[1] for p in pts])
        out.update({"points": pts, "correlation": corr,
                    "computed": [{"n_points": len(pts), "x": xcol, "y": ycol, **corr}]})
    elif chart == "hist":
        ys = [dataio.to_float(r.get(ycol)) for r in rows]
        ys = [v for v in ys if v is not None]
        out.update({"hist": ys, "computed": [{"n_points": len(ys), "min": min(ys) if ys else None,
                                              "max": max(ys) if ys else None}]})
    return out
