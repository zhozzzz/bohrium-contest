#!/usr/bin/env python3
"""stats_core.py — 无第三方依赖的统计检验/多重校正（供出图与复核共用）。

支持：Welch t、Mann-Whitney U（正态近似+ties校正）、单因素 ANOVA、Welch ANOVA、
Kruskal-Wallis、两两比较 + Holm 校正、Pearson/Spearman。
所有 p 值用 pure-python 正则化不完全 Beta/Gamma 计算；不依赖 scipy。
"""
import math


def _betacf(a, b, x):
    maxit = 200
    eps = 3e-14
    fpmin = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < eps:
            break
    return h


def _betai(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) +
                  a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _gammainc_series(a, x):
    ap = a
    s = 1.0 / a
    d = s
    for _ in range(1, 300):
        ap += 1.0
        d *= x / ap
        s += d
        if abs(d) < abs(s) * 1e-14:
            break
    return s * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gammaincc_cf(a, x):
    fpmin = 1e-300
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, 300):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-14:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def _gammaincc(a, x):
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        return max(0.0, min(1.0, 1.0 - _gammainc_series(a, x)))
    return max(0.0, min(1.0, _gammaincc_cf(a, x)))


def normal_sf(z):
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def t_two_sided_p(t, df):
    if df <= 0:
        return 1.0
    if t == 0:
        return 1.0
    return max(0.0, min(1.0, _betai(df / 2.0, 0.5, df / (df + t * t))))


def f_sf(f, df1, df2):
    if f <= 0 or df1 <= 0 or df2 <= 0:
        return 1.0
    x = df2 / (df2 + df1 * f)
    return max(0.0, min(1.0, _betai(df2 / 2.0, df1 / 2.0, x)))


def chi2_sf(x, df):
    if x <= 0:
        return 1.0
    return max(0.0, min(1.0, _gammaincc(df / 2.0, x / 2.0)))


def _mean(v):
    return sum(v) / len(v) if v else None


def _var(v):
    if len(v) < 2:
        return None
    m = _mean(v)
    return sum((x - m) ** 2 for x in v) / (len(v) - 1)


def rank_values(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def welch_t(a, b):
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return None
    m1, m2 = _mean(a), _mean(b)
    v1, v2 = _var(a), _var(b)
    se2 = v1 / n1 + v2 / n2
    if se2 <= 0:
        return None
    t = (m1 - m2) / math.sqrt(se2)
    df = se2 ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
    return {"statistic": t, "df": df, "p": t_two_sided_p(t, df), "test": "Welch t-test"}


def _rank_sum_normal(a, b):
    n1, n2 = len(a), len(b)
    allv = list(a) + list(b)
    ranks = rank_values(allv)
    r1 = sum(ranks[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    u = min(u1, u2)
    N = n1 + n2
    # tie correction
    counts = {}
    for x in allv:
        counts[x] = counts.get(x, 0) + 1
    tie = sum(c ** 3 - c for c in counts.values())
    var = n1 * n2 / 12.0 * ((N + 1.0) - tie / (N * (N - 1.0))) if N > 1 else 0.0
    if var <= 0:
        return None
    z = (abs(u - n1 * n2 / 2.0) - 0.5) / math.sqrt(var)
    p = min(1.0, 2.0 * normal_sf(max(0.0, z)))
    return {"statistic": u, "z": z, "p": p, "test": "Mann-Whitney U"}


def mann_whitney(a, b):
    return _rank_sum_normal(a, b)


def anova(groups):
    k = len(groups)
    allv = [x for g in groups for x in g]
    N = len(allv)
    if k < 2 or N < k:
        return None
    grand = _mean(allv)
    ssb = sum(len(g) * (_mean(g) - grand) ** 2 for g in groups)
    ssw = sum(sum((x - _mean(g)) ** 2 for x in g) for g in groups)
    dfb, dfw = k - 1, N - k
    if ssw <= 0:
        return None
    F = (ssb / dfb) / (ssw / dfw)
    return {"statistic": F, "df1": dfb, "df2": dfw, "p": f_sf(F, dfb, dfw),
            "test": "one-way ANOVA"}


def welch_anova(groups):
    k = len(groups)
    if k < 2:
        return None
    ns = [len(g) for g in groups]
    if any(n < 2 for n in ns):
        return None
    means = [_mean(g) for g in groups]
    vars_ = [_var(g) for g in groups]
    ws = [n / v for n, v in zip(ns, vars_) if v and v > 0]
    if len(ws) != k:
        return None
    W = sum(ws)
    xbar = sum(w * m for w, m in zip(ws, means)) / W
    num = sum(w * (m - xbar) ** 2 for w, m in zip(ws, means)) / (k - 1)
    # Welch's F denominator correction
    lam = sum((1 - w / W) ** 2 / (n - 1) for w, n in zip(ws, ns))
    denom = 1.0 + 2.0 * (k - 2) / (k ** 2 - 1) * lam
    F = num / denom
    df2 = (k ** 2 - 1) / (3.0 * sum((1 - w / W) ** 2 / (n - 1) for w, n in zip(ws, ns)))
    return {"statistic": F, "df1": k - 1, "df2": df2, "p": f_sf(F, k - 1, df2),
            "test": "Welch ANOVA"}


def kruskal(groups):
    k = len(groups)
    allv = [x for g in groups for x in g]
    N = len(allv)
    if k < 2 or N < 2:
        return None
    ranks = rank_values(allv)
    counts = {}
    for x in allv:
        counts[x] = counts.get(x, 0) + 1
    tie = sum(c ** 3 - c for c in counts.values())
    H = 12.0 / (N * (N + 1.0)) * sum(sum(ranks[sum(len(g0) for g0 in groups[:i]):sum(len(g0) for g0 in groups[:i]) + len(g)]) ** 2 / len(g) for i, g in enumerate(groups)) - 3.0 * (N + 1.0)
    if tie:
        H /= (1.0 - tie / (N ** 3 - N))
    return {"statistic": H, "df": k - 1, "p": chi2_sf(H, k - 1), "test": "Kruskal-Wallis"}


def holm(pairs):
    """pairs: [(label, (i,j), p_raw)] -> list with p_adj (Holm)."""
    order = sorted(pairs, key=lambda x: x[2])
    m = len(order)
    out = []
    prev = 0.0
    for idx, (label, pair, p) in enumerate(order):
        adj = min(1.0, max(prev, p * (m - idx)))
        prev = adj
        out.append({"label": label, "pair": pair, "p_raw": p, "p_adj": adj})
    return sorted(out, key=lambda x: x["pair"])


def stars(p):
    if p is None:
        return "NA"
    return "***" if p < 0.001 else ("**" if p < 0.01 else ("*" if p < 0.05 else "ns"))


def _pairwise(groups, method):
    out = []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            if method in ("mann_whitney", "kruskal"):
                r = mann_whitney(groups[i], groups[j])
            else:
                r = welch_t(groups[i], groups[j])
            if r:
                out.append(("g%d-g%d" % (i, j), (i, j), r["p"]))
    return holm(out)


def group_test(group_dict, method="auto"):
    """group_dict: ordered list of (name, values). Returns stats dict or reason."""
    data = [(str(k), [float(x) for x in v if x is not None]) for k, v in group_dict]
    data = [(k, v) for k, v in data if v]
    k = len(data)
    if k < 2:
        return {"method": "not applicable", "reason": "fewer than 2 non-empty groups", "p": None}
    ns = [len(v) for _, v in data]
    reason = ""
    if method == "auto":
        if k == 2:
            method = "welch_t" if min(ns) >= 3 else "mann_whitney"
        else:
            if min(ns) < 3:
                method = "kruskal"
            else:
                v = [_var(x) for _, x in data]
                if any(vv is None for vv in v):
                    method = "kruskal"
                else:
                    vv = [x for x in v if x]
                    ratio = max(vv) / min(vv) if vv and min(vv) > 0 else 99
                    method = "welch_anova" if ratio > 4.0 else "anova"
    if method == "welch_t":
        if k != 2 or min(ns) < 2:
            return {"method": "not applicable", "reason": "Welch t requires 2 groups with n>=2", "p": None}
        res = welch_t(data[0][1], data[1][1])
    elif method == "mann_whitney":
        if k != 2:
            return {"method": "not applicable", "reason": "Mann-Whitney requires 2 groups", "p": None}
        res = mann_whitney(data[0][1], data[1][1])
    elif method == "anova":
        res = anova([x for _, x in data])
    elif method == "welch_anova":
        res = welch_anova([x for _, x in data])
    elif method == "kruskal":
        res = kruskal([x for _, x in data])
    else:
        return {"method": "not applicable", "reason": "unknown method %s" % method, "p": None}
    if not res:
        return {"method": "not applicable", "reason": "test undefined (constant/insufficient data)", "p": None}
    out = dict(res)
    out.update({"groups": [{"name": name, "n": len(vals), "mean": _mean(vals), "sd": _var(vals) ** 0.5 if _var(vals) is not None else None}
                           for name, vals in data],
                "n_total": sum(ns), "k": k, "posthoc": None, "method": res["test"]})
    if k > 2:
        post_method = "mann_whitney" if method == "kruskal" else "welch_t"
        out["posthoc_method"] = "Holm-" + ("Mann-Whitney" if post_method == "mann_whitney" else "Welch t")
        out["posthoc"] = _pairwise([x for _, x in data], post_method)
    out["significant"] = out.get("p") is not None and out["p"] < 0.05
    return out


def correlation(xs, ys):
    n = len(xs)
    if n < 2:
        return {"n": n, "pearson_r": None, "pearson_p": None, "spearman_rho": None, "spearman_p": None}
    mx, my = _mean(xs), _mean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    r = sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else None
    p = t_two_sided_p(r * math.sqrt((n - 2) / max(1e-300, 1 - r * r)), n - 2) if r is not None and n > 2 else None
    rx, ry = rank_values(xs), rank_values(ys)
    mrx, mry = _mean(rx), _mean(ry)
    sc = sum((a - mrx) * (b - mry) for a, b in zip(rx, ry))
    sxxr = sum((a - mrx) ** 2 for a in rx)
    syyr = sum((b - mry) ** 2 for b in ry)
    rho = sc / math.sqrt(sxxr * syyr) if sxxr > 0 and syyr > 0 else None
    p_rho = t_two_sided_p(rho * math.sqrt((n - 2) / max(1e-300, 1 - rho * rho)), n - 2) if rho is not None and n > 2 else None
    return {"n": n, "pearson_r": r, "pearson_p": p, "spearman_rho": rho, "spearman_p": p_rho}
