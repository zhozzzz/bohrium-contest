#!/usr/bin/env python3
"""analysis.py — 统计分析与结果解读的可复核流水线（纯标准库 + numpy 可选）。

用法:
  python scripts/analysis.py --data data.csv --group 处理组 --value 细胞活力(%) \
      --out work/ [--alpha 0.05] [--question "处理是否改变细胞活力"] [--table T] [--pair 受试者ID]

流程:
  1) 数据审计: N / 缺失（按 group、value 成对剔除并计数）/ 全行重复 / 组内 Tukey 1.5×IQR 异常值
  2) 描述统计: n, mean, sd, median, Q1, Q3, IQR, min, max
  3) 假设检查: 每组 D'Agostino–Pearson 正态性（n>=8）；Levene（中位数中心化）方差齐性
  4) 检验选择: 2 组→(正态&方差齐→Student t；正态&方差不齐→Welch t；非正态→Mann–Whitney U)
               3+ 组→(全正态&方差齐→单因素 ANOVA；否则 Kruskal–Wallis) + 两两比较 Holm 校正
               配对（--pair，2 组）→ 差值正态→配对 t；否则 Wilcoxon 符号秩（正态近似）
  5) 效应量 + 95% CI: Cohen's d / Hedges g / eta² / epsilon² / r；均值差 95% CI
  6) 输出: stats_result.json（机器可读）+ stats_report.md（解读、假设、未做项、不确定性）

退出码: 0 成功；3 缺输入；4 参数/数据问题。
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402
import statfuncs as sf  # noqa: E402


# ---------------- 基础统计 ----------------
def mean(v):
    return sum(v) / len(v)


def sd(v):
    n = len(v)
    if n < 2:
        return None
    m = mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1))


def quantile(v, q):
    """线性插值分位数（Type 7, numpy 默认）。"""
    s = sorted(v)
    n = len(s)
    if n == 1:
        return s[0]
    h = (n - 1) * q
    lo = int(math.floor(h))
    hi = min(lo + 1, n - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def skew_kurt(v):
    n = len(v)
    m = mean(v)
    m2 = sum((x - m) ** 2 for x in v) / n
    m3 = sum((x - m) ** 3 for x in v) / n
    m4 = sum((x - m) ** 4 for x in v) / n
    g1 = m3 / m2 ** 1.5 if m2 > 0 else 0.0
    b2 = m4 / (m2 ** 2) if m2 > 0 else 3.0
    return g1, b2


def dagostino_p(v):
    """D'Agostino–Pearson K² 正态性检验；n<8 返回 (None, None)。"""
    n = len(v)
    if n < 8:
        return None, None
    g1, b2 = skew_kurt(v)
    # skewness -> Z1
    y = g1 * math.sqrt((n + 1) * (n + 3) / (6.0 * (n - 2)))
    beta2 = 3.0 * (n * n + 27 * n - 70) * (n + 1) * (n + 3) / ((n - 2) * (n + 5) * (n + 7) * (n + 9))
    w2 = -1 + math.sqrt(2 * (beta2 - 1)) if beta2 > 1 else 0.0
    if w2 <= 0:
        z1 = 0.0
    else:
        w = math.sqrt(w2)
        delta = 1.0 / math.sqrt(math.log(w))
        alpha = math.sqrt(2.0 / (w2 - 1))
        z1 = delta * math.log(y / alpha + math.sqrt((y / alpha) ** 2 + 1))
    # kurtosis -> Z2
    e = 3.0 * (n - 1) / (n + 1)
    var = 24.0 * n * (n - 2) * (n - 3) / ((n + 1) ** 2 * (n + 3) * (n + 5))
    x = (b2 - e) / math.sqrt(var)
    sb1 = 6.0 * (n * n - 5 * n + 2) / ((n + 7) * (n + 9)) * math.sqrt(6.0 * (n + 3) * (n + 5) / (n * (n - 2) * (n - 3)))
    a = 6.0 + (8.0 / sb1) * (2.0 / sb1 + math.sqrt(1 + 4.0 / sb1 ** 2))
    term = (1 - 2.0 / (9 * a)) - ((1 - 2.0 / a) / (1 + x * math.sqrt(2.0 / (a - 4)))) ** (1.0 / 3.0)
    z2 = term / math.sqrt(2.0 / (9 * a))
    k2 = z1 * z1 + z2 * z2
    return k2, math.exp(-k2 / 2.0)


def anova(groups):
    """单因素方差分析 → (F, p, ssb, ssw, df1, df2)。"""
    k = len(groups)
    allv = [x for g in groups for x in g]
    n = len(allv)
    gm = mean(allv)
    ssb = sum(len(g) * (mean(g) - gm) ** 2 for g in groups)
    ssw = sum(sum((x - mean(g)) ** 2 for x in g) for g in groups)
    df1, df2 = k - 1, n - k
    if df2 <= 0 or ssw == 0:
        return None, None, ssb, ssw, df1, df2
    f = (ssb / df1) / (ssw / df2)
    return f, sf.f_sf(f, df1, df2), ssb, ssw, df1, df2


def levene(groups):
    """中位数中心化 Levene 检验（对 |x - median| 做单因素 ANOVA）。"""
    g2 = [[abs(x - quantile(g, 0.5)) for x in g] for g in groups]
    f, p, *_ = anova(g2)
    return f, p


def ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    ties = []
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k2 in range(i, j + 1):
            r[order[k2]] = avg
        if j > i:
            ties.append(j - i + 1)
        i = j + 1
    return r, ties


def mwu(a, b):
    """Mann–Whitney U（正态近似 + 结校正 + 连续性校正）→ (U_a, z, p, r)。"""
    n1, n2 = len(a), len(b)
    comb = list(a) + list(b)
    rk, ties = ranks(comb)
    r1 = sum(rk[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    n = n1 + n2
    tie_term = sum(t ** 3 - t for t in ties) / (n * (n - 1)) if n > 1 else 0
    mu = n1 * n2 / 2.0
    sdv = math.sqrt(n1 * n2 / 12.0 * ((n + 1) - tie_term))
    if sdv == 0:
        return u1, 0.0, 1.0, 0.0
    z = (u1 - mu + 0.5) / sdv if u1 > mu else (u1 - mu - 0.5) / sdv
    p = sf.norm_sf2(z)
    r = z / math.sqrt(n)
    return u1, z, p, r


def welch(a, b, alpha=0.05):
    n1, n2 = len(a), len(b)
    m1, m2 = mean(a), mean(b)
    v1, v2 = sd(a) ** 2, sd(b) ** 2
    se = math.sqrt(v1 / n1 + v2 / n2)
    t = (m2 - m1) / se if se > 0 else 0.0
    df = (v1 / n1 + v2 / n2) ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
    p = sf.t_sf2(t, df)
    tc = sf.t_ppf(1 - alpha / 2.0, df)
    return {"test": "welch_t", "t": t, "df": df, "p": p, "diff": m2 - m1, "se": se,
            "ci": [m2 - m1 - tc * se, m2 - m1 + tc * se], "alpha": alpha}


def student_t(a, b, alpha=0.05):
    n1, n2 = len(a), len(b)
    m1, m2 = mean(a), mean(b)
    s1, s2 = sd(a), sd(b)
    df = n1 + n2 - 2
    sp = math.sqrt(((n1 - 1) * s1 * s1 + (n2 - 1) * s2 * s2) / df)
    se = sp * math.sqrt(1.0 / n1 + 1.0 / n2)
    t = (m2 - m1) / se if se > 0 else 0.0
    p = sf.t_sf2(t, df)
    tc = sf.t_ppf(1 - alpha / 2.0, df)
    return {"test": "student_t", "t": t, "df": df, "p": p, "diff": m2 - m1, "se": se,
            "sp": sp, "ci": [m2 - m1 - tc * se, m2 - m1 + tc * se], "alpha": alpha}


def paired_t(d, alpha=0.05):
    n = len(d)
    md = mean(d)
    sdd = sd(d)
    se = sdd / math.sqrt(n)
    t = md / se if se > 0 else 0.0
    df = n - 1
    p = sf.t_sf2(t, df)
    tc = sf.t_ppf(1 - alpha / 2.0, df)
    return {"test": "paired_t", "t": t, "df": df, "p": p, "diff": md, "se": se,
            "ci": [md - tc * se, md + tc * se], "alpha": alpha}


def wilcoxon(d):
    n = len(d)
    nz = [x for x in d if x != 0]
    n2 = len(nz)
    if n2 == 0:
        return {"test": "wilcoxon", "z": 0.0, "p": 1.0, "n_nonzero": 0}
    rk, ties = ranks([abs(x) for x in nz])
    wpos = sum(r for r, x in zip(rk, nz) if x > 0)
    mu = n2 * (n2 + 1) / 4.0
    tie_term = sum(t ** 3 - t for t in ties) / 48.0 if ties else 0.0
    sdv = math.sqrt(n2 * (n2 + 1) * (2 * n2 + 1) / 24.0 - tie_term)
    z = (wpos - mu - 0.5) / sdv if sdv > 0 else 0.0
    return {"test": "wilcoxon", "z": z, "p": sf.norm_sf2(z), "n_nonzero": n2, "W_plus": wpos}


def kruskal(groups):
    k = len(groups)
    allv = [x for g in groups for x in g]
    n = len(allv)
    rk, ties = ranks(allv)
    idx = 0
    hs = 0.0
    for g in groups:
        s = sum(rk[idx:idx + len(g)])
        hs += s * s / len(g)
        idx += len(g)
    h = 12.0 / (n * (n + 1)) * hs - 3 * (n + 1)
    tie_term = sum(t ** 3 - t for t in ties) / (12.0 * (n - 1)) if n > 1 else 0.0
    h = h / (1 - tie_term) if tie_term < 1 else h
    d = k - 1
    p = sf.chi2_sf(h, d)
    eps2 = max(0.0, min(1.0, h / (n - 1)))
    return {"test": "kruskal_wallis", "H": h, "df": d, "p": p, "epsilon2": eps2}


def hedges_g(a, b):
    n1, n2 = len(a), len(b)
    s1, s2 = sd(a), sd(b)
    sp = math.sqrt(((n1 - 1) * s1 * s1 + (n2 - 1) * s2 * s2) / (n1 + n2 - 2))
    d = (mean(b) - mean(a)) / sp if sp > 0 else 0.0
    j = 1 - 3 / (4.0 * (n1 + n2) - 9)
    return d, d * j


def holm(pvals):
    """Holm–Bonferroni 校正，返回 adjusted p（保序）。"""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    prev = 0.0
    for rank, i in enumerate(order):
        val = min(1.0, (m - rank) * pvals[i])
        prev = max(prev, val)
        adj[i] = prev
    return adj


def describe(v):
    n = len(v)
    m = mean(v)
    s = sd(v)
    q1, q3 = quantile(v, 0.25), quantile(v, 0.75)
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    outs = [x for x in v if x < lo or x > hi]
    return {"n": n, "mean": m, "sd": s, "median": quantile(v, 0.5), "q1": q1, "q3": q3,
            "iqr": iqr, "min": min(v), "max": max(v), "outliers": outs,
            "outlier_rule": "Tukey 1.5*IQR", "skew": skew_kurt(v)[0] if n > 2 else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--group", required=True)
    ap.add_argument("--value", required=True)
    ap.add_argument("--pair", default="")
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--question", default="")
    ap.add_argument("--table", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if not os.path.exists(args.data):
        print("INPUT_MISSING:", args.data)
        sys.exit(3)
    t = dataio.load_table(args.data, args.table or None)
    rows = t["rows"]
    cols = t["columns"]
    if args.group not in cols or args.value not in cols:
        print("COLUMN_NOT_FOUND: group=%r value=%r | columns=%s" % (args.group, args.value, cols))
        sys.exit(4)

    os.makedirs(args.out, exist_ok=True)
    # 缺失与重复
    n_total = len(rows)
    kept, missing = [], 0
    for r in rows:
        gv = r.get(args.group)
        yv = dataio.to_float(r.get(args.value))
        if dataio.is_missing(gv) or yv is None:
            missing += 1
            continue
        kept.append((str(gv), yv, r.get(args.pair) if args.pair else None))
    seen = set()
    dup = 0
    for r in rows:
        key = tuple(str(r.get(c, "")) for c in cols)
        if key in seen:
            dup += 1
        seen.add(key)

    order, groups = [], {}
    for g, y, _ in kept:
        if g not in groups:
            groups[g] = []
            order.append(g)
        groups[g].append(y)
    glist = [groups[g] for g in order]

    res = {"data": os.path.abspath(args.data), "table": t.get("table"), "group": args.group,
           "value": args.value, "pair": args.pair or None, "question": args.question,
           "alpha": args.alpha, "n_total_rows": n_total, "n_used": len(kept), "n_dropped_missing": missing,
           "duplicate_rows": dup, "groups": order, "n_groups": len(order),
           "descriptive": {g: describe(groups[g]) for g in order}}

    # 假设
    if len(glist) < 2 or any(len(g) < 2 for g in glist):
        res["error"] = "need at least 2 groups with n>=2 (got %s)" % {g: len(groups[g]) for g in order}
        json.dump(res, open(os.path.join(args.out, "stats_result.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("ANALYSIS_ERROR:", res["error"])
        sys.exit(4)

    norm = {}
    normal_ok = True
    norm_note = ""
    for g in order:
        k2, p = dagostino_p(groups[g])
        norm[g] = {"K2": k2, "p": p, "n": len(groups[g])}
        if p is None:
            norm_note = "n<8 in group %r: normality not assessed" % g
        elif p <= args.alpha:
            normal_ok = False
    lev_f, lev_p = levene(glist)
    var_ok = (lev_p is None) or (lev_p > args.alpha)
    res["assumptions"] = {"normality": norm, "normality_method": "D'Agostino-Pearson K2",
                          "normality_confirmed": normal_ok, "normality_note": norm_note,
                          "levene_F": lev_f, "levene_p": lev_p,
                          "variance_homogeneous": bool(var_ok) if lev_p is not None else None}

    # 检验
    k = len(glist)
    test = None
    pairwise = []
    if args.pair and k == 2:
        pm = {p: y for g, y, p in kept}
        byg = {g: {} for g in order}
        for g, y, p in kept:
            if p is not None:
                byg[g][str(p)] = y
        keys = sorted(set(byg[order[0]]) & set(byg[order[1]]))
        diffs = [byg[order[1]][k2] - byg[order[0]][k2] for k2 in keys]
        k2, pn = dagostino_p(diffs)
        res["assumptions"]["paired_diff_normality"] = {"K2": k2, "p": pn, "n_pairs": len(diffs)}
        if pn is None or pn > args.alpha:
            test = paired_t(diffs, args.alpha)
        else:
            test = wilcoxon(diffs)
            test["alpha"] = args.alpha
        test["n_pairs"] = len(diffs)
        res["test"] = test
    elif k == 2:
        a, b = glist[0], glist[1]
        if normal_ok and var_ok:
            test = student_t(a, b, args.alpha)
        elif normal_ok and not var_ok:
            test = welch(a, b, args.alpha)
        else:
            u, z, p, r = mwu(a, b)
            test = {"test": "mann_whitney_u", "U": u, "z": z, "p": p, "r": r,
                    "alpha": args.alpha, "diff": mean(b) - mean(a)}
        res["test"] = test
        if test["test"] in ("student_t", "welch_t"):
            d, g_ = hedges_g(a, b)
            res["effect_size"] = {"name": "Hedges g", "g": g_, "cohens_d": d,
                                  "direction": "positive means %s > %s" % (order[1], order[0])}
        else:
            res["effect_size"] = {"name": "r (from z)", "r": test["r"],
                                  "direction": "positive means %s > %s" % (order[1], order[0])}
    else:
        f, p, ssb, ssw, df1, df2 = anova(glist)
        if normal_ok and var_ok and f is not None:
            sst = ssb + ssw
            test = {"test": "oneway_anova", "F": f, "df1": df1, "df2": df2, "p": p, "alpha": args.alpha}
            res["effect_size"] = {"name": "eta_squared", "eta2": ssb / sst if sst > 0 else None,
                                  "omega2": max(0.0, (ssb - df1 * (ssw / df2)) / (sst + ssw / df2)) if df2 > 0 else None}
        else:
            kw = kruskal(glist)
            kw["alpha"] = args.alpha
            test = kw
            res["effect_size"] = {"name": "epsilon_squared", "epsilon2": kw.get("epsilon2")}
        res["test"] = test
        # 两两比较（Welch t 或 MWU，按是否正态）
        pv = []
        for i in range(k):
            for j in range(i + 1, k):
                if normal_ok:
                    r = welch(glist[i], glist[j], args.alpha)
                    pv.append((order[i], order[j], r["p"], r["diff"], r["ci"]))
                else:
                    u, z, pp, rr = mwu(glist[i], glist[j])
                    pv.append((order[i], order[j], pp, mean(glist[j]) - mean(glist[i]), None))
        adj = holm([x[2] for x in pv])
        for (g1_, g2_, p_raw, diff, ci), pa in zip(pv, adj):
            pairwise.append({"a": g1_, "b": g2_, "diff_b_minus_a": diff, "p_raw": p_raw,
                             "p_holm": pa, "ci95": ci})
    res["pairwise"] = pairwise
    res["test"]["p"] = res["test"].get("p")

    # 结论句
    tinfo = res["test"]
    sig = tinfo["p"] is not None and tinfo["p"] < args.alpha
    if k == 2 and tinfo["test"] in ("student_t", "welch_t", "paired_t"):
        diff = tinfo["diff"]
        ci = tinfo["ci"]
        es = res.get("effect_size", {})
        summ = ("%s 与 %s 的均值差为 %.4g（95%% CI [%.4g, %.4g]，%s p=%.4g），Hedges g=%.3g；%s"
                % (order[1], order[0], diff, ci[0], ci[1],
                   tinfo["test"], tinfo["p"], es.get("g", float("nan")),
                   "按 α=%.2f 拒绝“无差异”" % args.alpha if sig else "按 α=%.2f 不足以拒绝“无差异”" % args.alpha))
    elif k == 2:
        summ = ("%s 与 %s：%s U=%.4g, z=%.3g, p=%.4g, r=%.3g；均值差 %.4g（未给区间）"
                % (order[1], order[0], tinfo["test"], tinfo.get("U", float("nan")), tinfo.get("z", float("nan")),
                   tinfo["p"], tinfo.get("r", float("nan")), tinfo.get("diff", float("nan"))))
    else:
        stat_name = "F" if "F" in tinfo else "H"
        summ = ("%d 组比较：%s 统计量 %s=%s，df=%s，p=%.4g；效应量 %s；%s"
                % (k, tinfo["test"], stat_name,
                   ("%.4g" % tinfo.get(stat_name)), tinfo.get("df1", tinfo.get("df")),
                   tinfo["p"], res.get("effect_size"),
                   "按 α=%.2f 拒绝全局无差异" % args.alpha if sig else "按 α=%.2f 不足以拒绝全局无差异" % args.alpha))
    res["summary"] = summ
    res["significant_at_alpha"] = bool(sig)
    res["caveats"] = [
        "outliers identified by Tukey 1.5*IQR rule and kept; see descriptive.*.outliers for counts/values",
        "missing values dropped pairwise (listwise on group & value) and counted: n_dropped_missing=%d" % missing,
        "duplicate rows detected but NOT removed: duplicate_rows=%d (decide with the data owner)" % dup,
        "no multiple-comparison correction for the omnibus test; pairwise p-values use Holm adjustment",
        "effect sizes reported with the test they match (g/t, r for MWU, eta2/epsilon2 for omnibus)",
    ]

    json.dump(res, open(os.path.join(args.out, "stats_result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    # 报告
    md = []
    md.append("# 统计分析报告（可复核）\n")
    md.append("**问题**：%s\n" % (args.question or "(未提供)"))
    md.append("**数据**：`%s`%s；分组列 `%s`；数值列 `%s`；α=%.2f\n" % (
        os.path.basename(args.data), (" / table " + t["table"]) if t.get("table") else "",
        args.group, args.value, args.alpha))
    md.append("## 1. 数据审计\n")
    md.append("- 总行数 %d；用于分析 %d；因缺失剔除 %d 行（按 group+value 成对剔除）" % (n_total, len(kept), missing))
    md.append("- 全行重复 %d 行（**未自动删除**，是否去重需数据所有者确认）" % dup)
    md.append("- 异常值：Tukey 1.5×IQR 规则在组内识别，**保留**（除异常值列表见 `stats_result.json`）\n")
    md.append("| group | n | mean | sd | median | Q1 | Q3 | IQR | min | max | #outliers |")
    md.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for g in order:
        d = res["descriptive"][g]
        md.append("| %s | %d | %.4g | %s | %.4g | %.4g | %.4g | %.4g | %.4g | %.4g | %d |" % (
            g, d["n"], d["mean"], ("%.4g" % d["sd"]) if d["sd"] is not None else "", d["median"],
            d["q1"], d["q3"], d["iqr"], d["min"], d["max"], len(d["outliers"])))
    md.append("\n## 2. 假设检查\n")
    for g in order:
        nm = norm[g]
        md.append("- 正态性 %s（D'Agostino–Pearson K²，n=%d）：%s" % (
            g, nm["n"], ("p=%.3g" % nm["p"]) if nm["p"] is not None else "n<8 未评估"))
    md.append("- 方差齐性（Levene，中位数中心化）：F=%s, p=%s → %s" % (
        ("%.4g" % lev_f) if lev_f is not None else "NA", ("%.3g" % lev_p) if lev_p is not None else "NA",
        "方差齐" if var_ok else "方差不齐"))
    if norm_note:
        md.append("- 注：" + norm_note)
    md.append("\n## 3. 检验选择与结果（含效应量与均值差的 95% 置信区间）\n")
    md.append("- 检验：`%s`（选择依据：2 组→正态且方差齐用 Student t，方差不齐用 Welch t，非正态用 Mann–Whitney U；3+ 组→ANOVA 或 Kruskal–Wallis）" % tinfo["test"])
    md.append("- 结果：`%s`" % json.dumps(tinfo, ensure_ascii=False))
    if res.get("effect_size"):
        md.append("- 效应量：`%s`" % json.dumps(res["effect_size"], ensure_ascii=False))
    if pairwise:
        md.append("\n### 两两比较（Holm 校正）\n")
        md.append("| a | b | 差 (b−a) | p_raw | p_Holm | 95%CI |")
        md.append("|---|---|---|---|---|---|")
        for p in pairwise:
            md.append("| %s | %s | %.4g | %.4g | %.4g | %s |" % (
                p["a"], p["b"], p["diff_b_minus_a"], p["p_raw"], p["p_holm"],
                ("[%.4g, %.4g]" % tuple(p["ci95"])) if p["ci95"] else "NA"))
    md.append("\n## 4. 结论（可直接引用的表述）\n")
    md.append("> " + summ + "\n")
    md.append("**怎么读**：p 值是“若总体无差异，观测到这么极端结果的概率”，不是“差异为真的概率”；"
              "显著不等于重要，需看效应量与 95% 置信区间（CI）的宽度；区间很宽说明样本量还不够。\n")
    md.append("## 5. 未做 / 局限\n")
    for c in res["caveats"]:
        md.append("- " + c)
    md.append("- 未做多重比较的 omnibus 层面校正（仅两两比较做 Holm）")
    md.append("- 未做功效分析（power）；未做因果推断，结论仅限关联")
    md.append("\n## 6. 需人工确认\n")
    md.append("- 重复行是否删除、异常值是否剔除或做敏感性分析（剔除/不剔除各跑一遍）")
    md.append("- 数值列单位与量纲（列名 %r）；分组是否独立（若是配对/重复测量请传 --pair）" % args.value)
    open(os.path.join(args.out, "stats_report.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")

    print("analysis: test=%s p=%.4g | significant=%s | groups=%d n=%d missing=%d dup=%d"
          % (tinfo["test"], tinfo["p"], sig, k, len(kept), missing, dup))
    sys.exit(0)


if __name__ == "__main__":
    main()
