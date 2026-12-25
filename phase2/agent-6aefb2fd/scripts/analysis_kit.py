"""analysis_kit.py — 多步骤科研数据分析工具箱（核心库）

只用 Python 3 标准库（csv/json/sqlite3/math/statistics/hashlib）；numpy 仅用于可选加速（缺失时自动走纯 Python）。
提供：读表（csv/tsv/json/sqlite）→ 画像 → 规则化清洗（留痕）→ 描述统计/相关/分组检验/OLS → SVG 图表 → 报告与 result.json → 自查。

所有数字都先写进 `stats.json`，报告里的数字由同一个 dict 格式化生成（数字同源），`check_output.py` 会再核一遍。
"""
import csv
import hashlib
import json
import math
import os
import re
import sqlite3

try:  # 可选
    import numpy as _np  # type: ignore
except Exception:  # noqa: BLE001
    _np = None

NA_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "?", "缺失", "空", "无", "unknown"}


# ------------------------------------------------------------------ 基础
def is_missing(v):
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return isinstance(v, str) and v.strip().lower() in NA_TOKENS


def to_float(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if (isinstance(v, float) and math.isnan(v)) else float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "").replace("，", "")
        if s.lower() in NA_TOKENS:
            return None
        if s.endswith("%"):
            s = s[:-1]
        try:
            return float(s)
        except ValueError:
            return None
    return None


def fmt(v, sig=4):
    """统一的数字格式（报告/表里用；check_output 用它做同源比对）。"""
    if v is None:
        return "NA"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return "NA"
        if v == 0:
            return "0"
        a = abs(v)
        if a >= 1e5 or a < 1e-3:
            return ("%." + str(sig - 1) + "e") % v
        s = ("%." + str(sig) + "g") % v
        return s
    return str(v)


def sha256_file(path, limit=8 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        n = 0
        while True:
            b = f.read(65536)
            if not b or n > limit:
                break
            h.update(b)
            n += len(b)
    return h.hexdigest()[:16]


# ------------------------------------------------------------------ 统计分布函数（纯 Python，避免 scipy 依赖）
def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 200, 3e-12, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def betai(a, b, x):
    """正则化不完全 Beta 函数 I_x(a,b)。"""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    bt = math.exp(a * math.log(x) + b * math.log(1.0 - x) - lbeta)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_sf2(t, df):
    """t 分布双侧 p 值。"""
    if df <= 0 or math.isnan(t):
        return float("nan")
    if math.isinf(t):
        return 0.0
    return betai(df / 2.0, 0.5, df / (df + t * t))


def f_sf(f, d1, d2):
    if f <= 0:
        return 1.0
    if math.isinf(f):
        return 0.0
    return betai(d2 / 2.0, d1 / 2.0, d2 / (d2 + d1 * f))


def _gammaincc(a, x):
    """正则化上不完全 Gamma Q(a,x)。"""
    if x <= 0:
        return 1.0
    if x < a + 1.0:  # 级数算 P，再取 1-P
        ap, s, d = a, 1.0 / a, 1.0 / a
        for _ in range(300):
            ap += 1.0
            d *= x / ap
            s += d
            if abs(d) < abs(s) * 1e-14:
                break
        return max(0.0, 1.0 - s * math.exp(-x + a * math.log(x) - math.lgamma(a)))
    b, c, d2, h = x + 1.0 - a, 1e300, 1.0 / (x + 1.0 - a), 1.0 / (x + 1.0 - a)
    for i in range(1, 300):
        an = -i * (i - a)
        b += 2.0
        d2 = an * d2 + b
        if abs(d2) < 1e-300:
            d2 = 1e-300
        c = b + an / c
        if abs(c) < 1e-300:
            c = 1e-300
        d2 = 1.0 / d2
        de = d2 * c
        h *= de
        if abs(de - 1.0) < 1e-14:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def chi2_sf(x, k):
    if x <= 0:
        return 1.0
    return _gammaincc(k / 2.0, x / 2.0)


# ------------------------------------------------------------------ 读表
def sniff_delim(line):
    best, bc = ",", -1
    for d in (",", "\t", ";", "|"):
        c = line.count(d)
        if c > bc:
            best, bc = d, c
    return best


def read_csv(path):
    raw = open(path, encoding="utf-8-sig", errors="replace").read()
    if not raw.strip():
        return [], []
    lines = raw.splitlines()
    delim = sniff_delim(lines[0])
    rdr = csv.reader(lines, delimiter=delim)
    rows_all = [r for r in rdr if any(str(c).strip() for c in r)]
    if not rows_all:
        return [], []
    fields = [str(c).strip() for c in rows_all[0]]
    out = []
    for r in rows_all[1:]:
        if len(r) < len(fields):
            r = r + [""] * (len(fields) - len(r))
        out.append({f: r[i] for i, f in enumerate(fields)})
    return fields, out


def read_json_table(path):
    d = json.load(open(path, encoding="utf-8-sig"))
    if isinstance(d, dict):
        for k in ("rows", "data", "records", "items"):
            if isinstance(d.get(k), list):
                d = d[k]
                break
        else:
            # dict of lists
            lists = {k: v for k, v in d.items() if isinstance(v, list)}
            if lists and all(len(v) == len(next(iter(lists.values()))) for v in lists.values()):
                fields = list(lists.keys())
                n = len(next(iter(lists.values())))
                return fields, [{f: lists[f][i] for f in fields} for i in range(n)]
            d = []
    if not isinstance(d, list) or not d:
        return [], []
    if isinstance(d[0], dict):
        fields = []
        for r in d[:200]:
            for k in r.keys():
                if k not in fields:
                    fields.append(k)
        return fields, [{f: r.get(f) for f in fields} for r in d]
    return [], [{"value": v} for v in d]


def read_sqlite(path, queries=None):
    con = sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"), uri=True)
    con.row_factory = sqlite3.Row
    tables, qres = {}, {}
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for nm in names:
            cur = con.execute('SELECT * FROM "%s"' % nm.replace('"', '""'))
            fields = [d[0] for d in cur.description]
            tables[nm] = {"fields": fields, "rows": [dict(zip(fields, [r[i] for i in range(len(fields))])) for r in cur.fetchall()]}
        for qid, sql in (queries or {}).items():
            try:
                cur = con.execute(sql)
                fields = [d[0] for d in cur.description] if cur.description else []
                qres[qid] = {"sql": sql, "fields": fields,
                             "rows": [dict(zip(fields, list(r))) for r in cur.fetchall()][:200], "ok": True}
            except Exception as e:  # noqa: BLE001
                qres[qid] = {"sql": sql, "ok": False, "error": "%s: %s" % (type(e).__name__, e)}
    finally:
        con.close()
    return tables, qres


def find_data_files(indir):
    """在输入目录里找数据文件（csv/tsv/json/sqlite/db），返回列表。"""
    hits = []
    for root, dirs, files in os.walk(indir):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for fn in sorted(files):
            ext = os.path.splitext(fn)[1].lower()
            if ext in (".csv", ".tsv", ".txt", ".json", ".db", ".sqlite", ".sqlite3"):
                hits.append(os.path.join(root, fn))
    return hits


def case_queries(case):
    """从 case.json 里找 SQL 查询（字典 {id: sql} 或 [{id,sql}]）。"""
    out = {}
    if not isinstance(case, dict):
        return out
    cand = case.get("queries") or case.get("sql") or case.get("sql_queries")
    if isinstance(cand, dict):
        for k, v in cand.items():
            if isinstance(v, str):
                out[str(k)] = v
            elif isinstance(v, dict) and isinstance(v.get("sql"), str):
                out[str(v.get("id") or k)] = v["sql"]
    elif isinstance(cand, list):
        for i, v in enumerate(cand):
            if isinstance(v, dict) and isinstance(v.get("sql"), str):
                out[str(v.get("id") or ("q%d" % (i + 1)))] = v["sql"]
            elif isinstance(v, str):
                out["q%d" % (i + 1)] = v
    return out


# ------------------------------------------------------------------ 画像
def infer_types(fields, rows):
    types = {}
    for f in fields:
        vals = [r.get(f) for r in rows if not is_missing(r.get(f))]
        sample = vals[:500]
        nums = sum(1 for v in sample if to_float(v) is not None)
        if sample and nums >= 0.9 * len(sample):
            types[f] = "numeric"
        else:
            uniq = len(set(str(v).strip() for v in vals))
            types[f] = "categorical" if (uniq <= 20 and uniq < max(2, 0.5 * len(vals))) else "text"
    return types


def quantile(sorted_vals, q):
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_vals[0])
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def num_stats(vals):
    vals = sorted(v for v in vals if v is not None)
    n = len(vals)
    if n == 0:
        return {"n": 0}
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / max(1, n - 1)
    sd = math.sqrt(var)
    sd0 = math.sqrt(sum((v - mean) ** 2 for v in vals) / n)
    skew = (sum(((v - mean) / sd0) ** 3 for v in vals) / n) if sd0 > 0 else 0.0
    return {"n": n, "mean": mean, "sd": sd, "min": vals[0], "q1": quantile(vals, 0.25), "median": quantile(vals, 0.5),
            "q3": quantile(vals, 0.75), "max": vals[-1], "skew": skew,
            "iqr": (quantile(vals, 0.75) - quantile(vals, 0.25))}


def profile(fields, rows, types):
    prof = {"n_rows": len(rows), "n_cols": len(fields), "columns": {}}
    for f in fields:
        vals = [r.get(f) for r in rows]
        miss = sum(1 for v in vals if is_missing(v))
        info = {"type": types[f], "missing": miss, "missing_rate": (miss / len(rows)) if rows else 0.0,
                "n_unique": len(set(str(v) for v in vals if not is_missing(v)))}
        if types[f] == "numeric":
            nums = [to_float(v) for v in vals if not is_missing(v)]
            nums = [x for x in nums if x is not None]
            s = num_stats(nums)
            info.update({k: s.get(k) for k in ("mean", "sd", "min", "q1", "median", "q3", "max", "skew", "iqr") if k in s})
        if types[f] in ("categorical", "text") and info["n_unique"] <= 30:
            cnt = {}
            for v in vals:
                if not is_missing(v):
                    k = str(v).strip()
                    cnt[k] = cnt.get(k, 0) + 1
            info["top"] = sorted(cnt.items(), key=lambda kv: -kv[1])[:12]
        prof["columns"][f] = info
    return prof


# ------------------------------------------------------------------ 清洗
def clean_table(fields, rows, types):
    """规则化清洗，全部留痕（每步规则、动作、前后行/列数）。返回 (fields, rows, types, log, imputed, outliers, dropped)。"""
    log = []
    fields = list(fields)
    types = dict(types)
    data = [dict(r) for r in rows]
    flag_cols = []

    # R1 去空白
    trimmed = 0
    for r in data:
        for f in fields:
            if isinstance(r.get(f), str) and r[f] != r[f].strip():
                r[f] = r[f].strip()
                trimmed += 1
    log.append({"rule": "R1_trim", "action": "字符串去首尾空白", "changed_cells": trimmed,
                "rows_before": len(rows), "rows_after": len(data)})

    # R2 去重
    seen, ded = set(), []
    for r in data:
        key = tuple("" if is_missing(r.get(f)) else str(r.get(f)).strip() for f in fields)
        if key in seen:
            continue
        seen.add(key)
        ded.append(r)
    log.append({"rule": "R2_dedup", "action": "完全重复行只保留首条", "dropped": len(data) - len(ded),
                "rows_before": len(data), "rows_after": len(ded)})
    data = ded

    # R3 数值列规整
    conv = 0
    for f in fields:
        if types.get(f) != "numeric":
            continue
        for r in data:
            v = r.get(f)
            if is_missing(v):
                r[f] = None
                continue
            x = to_float(v)
            if x is None:
                r[f] = None
            else:
                if not isinstance(v, float):
                    conv += 1
                r[f] = x
    log.append({"rule": "R3_coerce", "action": "数值列统一为浮点；缺失记号（NA/null/空/缺失）→ None",
                "converted_cells": conv})

    # R4 全缺失列丢弃
    dropped = []
    for f in list(fields):
        vals = [r.get(f) for r in data if not is_missing(r.get(f))]
        if not vals:
            dropped.append({"column": f, "reason": "整列为空"})
    # R5 缺失：>40% 丢列；数值中位数填补（加缺失标记列）；类别众数填补
    imputed = {}
    nrow = max(1, len(data))
    for f in list(fields):
        if any(d["column"] == f for d in dropped):
            continue
        miss = sum(1 for r in data if is_missing(r.get(f)))
        if miss == 0:
            continue
        rate = miss / nrow
        if rate > 0.4:
            dropped.append({"column": f, "reason": "缺失率 %.0f%% > 40%%" % (rate * 100)})
            imputed[f] = {"action": "drop_column", "missing": miss, "rate": rate}
            continue
        if types.get(f) == "numeric":
            vals = sorted(x for x in (to_float(r.get(f)) for r in data) if x is not None)
            fill = quantile(vals, 0.5) if vals else 0.0
            fc = "flag_missing_" + f
            nflag = 0
            for r in data:
                r[fc] = 1 if is_missing(r.get(f)) else 0
                nflag += r[fc]
                if is_missing(r.get(f)):
                    r[f] = fill
            if nflag:
                flag_cols.append(fc)
            imputed[f] = {"action": "median_impute", "missing": miss, "rate": rate, "value": fill}
        else:
            cnt = {}
            for r in data:
                if not is_missing(r.get(f)):
                    k = str(r.get(f))
                    cnt[k] = cnt.get(k, 0) + 1
            fill = max(cnt.items(), key=lambda kv: kv[1])[0] if cnt else "缺失"
            for r in data:
                if is_missing(r.get(f)):
                    r[f] = fill
            imputed[f] = {"action": "mode_impute", "missing": miss, "rate": rate, "value": fill}
    log.append({"rule": "R5_missing", "action": ">40% 缺失丢列；数值列中位数填补并加 0/1 标记列；类别列众数填补",
                "details": imputed,
                "rows_before": len(rows), "rows_after": len(data), "cols_before": len(fields),
                "cols_after": len([f for f in fields if f not in {d["column"] for d in dropped}])})
    for d in dropped:
        if d["column"] in fields:
            fields.remove(d["column"])
            types.pop(d["column"], None)

    # R6 异常值：IQR 规则只标记不删除
    outliers = {}
    for f in fields:
        if types.get(f) != "numeric":
            continue
        vals = sorted(r.get(f) for r in data if isinstance(r.get(f), float))
        if len(vals) < 4:
            continue
        q1, q3 = quantile(vals, 0.25), quantile(vals, 0.75)
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        k = 0
        fc = "flag_outlier_" + f
        for r in data:
            v = r.get(f)
            fl = 1 if (isinstance(v, (int, float)) and (v < lo or v > hi)) else 0
            r[fc] = fl
            k += fl
        if k:
            flag_cols.append(fc)
        outliers[f] = {"lo": lo, "hi": hi, "n": k, "rate": k / nrow}
    log.append({"rule": "R6_outlier", "action": "IQR(1.5) 只标记不删除（flag_outlier_* 列）", "details": outliers,
                "rows_before": len(data), "rows_after": len(data)})

    fields = fields + flag_cols
    for fc in flag_cols:
        types[fc] = "flag"
    return fields, data, types, log, imputed, outliers, dropped


# ------------------------------------------------------------------ 线性代数（纯 Python，OLS 用）
def _mat_inv(A):
    n = len(A)
    M = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        p = M[col][col]
        M[col] = [x / p for x in M[col]]
        for r in range(n):
            if r != col and M[r][col] != 0:
                f = M[r][col]
                M[r] = [a - f * b for a, b in zip(M[r], M[col])]
    return [row[n:] for row in M]


def ols(y, Xcols, names):
    """最小二乘：y ~ 1 + Xcols（Xcols 是列向量列表）。返回系数/标准误/t/p/R²。"""
    n = len(y)
    if n == 0 or not Xcols:
        return None
    cols = [[1.0] * n] + Xcols
    p = len(cols)
    if n <= p:
        return {"error": "样本量 %d 不足（参数 %d 个）" % (n, p), "n": n, "names": ["intercept"] + names}
    XtX = [[sum(cols[i][k] * cols[j][k] for k in range(n)) for j in range(p)] for i in range(p)]
    Xty = [sum(cols[i][k] * y[k] for k in range(n)) for i in range(p)]
    inv = _mat_inv(XtX)
    if inv is None:
        return {"error": "设计矩阵奇异（有共线列）", "n": n, "names": ["intercept"] + names}
    beta = [sum(inv[i][j] * Xty[j] for j in range(p)) for i in range(p)]
    fitted = [sum(beta[i] * cols[i][k] for i in range(p)) for k in range(n)]
    resid = [y[k] - fitted[k] for k in range(n)]
    rss = sum(r * r for r in resid)
    ybar = sum(y) / n
    tss = sum((v - ybar) ** 2 for v in y)
    r2 = 1 - rss / tss if tss > 0 else 0.0
    adj = 1 - (1 - r2) * (n - 1) / max(1, n - p)
    s2 = rss / (n - p)
    se = [math.sqrt(max(0.0, s2 * inv[i][i])) for i in range(p)]
    tvals = [(beta[i] / se[i]) if se[i] > 0 else float("nan") for i in range(p)]
    pvals = [t_sf2(tvals[i], n - p) for i in range(p)]
    fstat = ((tss - rss) / max(1, p - 1)) / s2 if (s2 > 0 and p > 1) else float("nan")
    fp = f_sf(fstat, p - 1, n - p) if not math.isnan(fstat) else float("nan")
    return {"names": ["intercept"] + list(names), "coef": beta, "se": se, "t": tvals, "p": pvals,
            "n": n, "r2": r2, "adj_r2": adj, "f": fstat, "f_p": fp, "resid_sd": math.sqrt(s2)}


# ------------------------------------------------------------------ 统计
def _ranks(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    r = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    if sxx <= 0 or syy <= 0:
        return None
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    if abs(r) >= 1.0:
        return {"r": r, "p": 0.0, "n": n}
    t = r * math.sqrt((n - 2) / (1 - r * r))
    return {"r": r, "p": t_sf2(t, n - 2), "n": n}


def spearman(x, y):
    if len(x) < 3:
        return None
    res = pearson(_ranks(x), _ranks(y))
    return res


def kruskal(groups):
    """groups: [[vals], ...] → H, p（含并列校正）。"""
    allv = [v for g in groups for v in g]
    N = len(allv)
    if N < 4 or len(groups) < 2:
        return None
    r = _ranks(allv)
    pos, rs = 0, []
    for g in groups:
        rs.append(sum(r[pos:pos + len(g)]))
        pos += len(g)
    H = 12.0 / (N * (N + 1)) * sum(ri * ri / len(g) for ri, g in zip(rs, groups)) - 3 * (N + 1)
    # 并列校正
    cnt = {}
    for v in allv:
        cnt[v] = cnt.get(v, 0) + 1
    tie = sum(c ** 3 - c for c in cnt.values())
    if tie:
        H /= (1 - tie / float(N ** 3 - N))
    return {"H": H, "p": chi2_sf(max(0.0, H), len(groups) - 1), "df": len(groups) - 1}


def anova(groups):
    allv = [v for g in groups for v in g]
    N, k = len(allv), len(groups)
    if N <= k or k < 2:
        return None
    grand = sum(allv) / N
    ssb = sum(len(g) * (sum(g) / len(g) - grand) ** 2 for g in groups if g)
    ssw = sum((v - sum(g) / len(g)) ** 2 for g in groups if g for v in g)
    if k - 1 <= 0 or N - k <= 0:
        return None
    msb, msw = ssb / (k - 1), ssw / (N - k)
    F = (msb / msw) if msw > 0 else float("inf")
    return {"F": F, "p": f_sf(F, k - 1, N - k), "df1": k - 1, "df2": N - k,
            "eta2": ssb / (ssb + ssw) if (ssb + ssw) > 0 else 0.0}


def welch(x, y):
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return None
    m1, m2 = sum(x) / n1, sum(y) / n2
    v1 = sum((a - m1) ** 2 for a in x) / (n1 - 1)
    v2 = sum((b - m2) ** 2 for b in y) / (n2 - 1)
    se = math.sqrt(v1 / n1 + v2 / n2)
    if se <= 0:
        return None
    t = (m1 - m2) / se
    df = (v1 / n1 + v2 / n2) ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2)) if n1 + n2 > 2 else 0.0
    d = (m1 - m2) / sp if sp > 0 else float("nan")
    return {"t": t, "df": df, "p": t_sf2(t, df), "diff": m1 - m2, "cohen_d": d}


def analyze(fields, data, types, targets=None, max_groups=60):
    """描述统计 + 相关 + 分组比较 + OLS。targets: case 指定的因变量列名（可空）。"""
    numeric = [f for f in fields if types.get(f) == "numeric"]
    cats = [f for f in fields if types.get(f) == "categorical"]
    flags = [f for f in fields if types.get(f) == "flag"]
    out = {"descriptive": {}, "correlations": [], "groups": [], "regression": None, "targets": [], "notes": []}
    for f in numeric:
        out["descriptive"][f] = num_stats([r.get(f) for r in data if isinstance(r.get(f), (int, float))])

    # 相关（Pearson + Spearman）
    for i in range(len(numeric)):
        for j in range(i + 1, len(numeric)):
            a, b = numeric[i], numeric[j]
            xs, ys = [], []
            for r in data:
                x, y = r.get(a), r.get(b)
                if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                    xs.append(x); ys.append(y)
            pr = pearson(xs, ys)
            sr = spearman(xs, ys)
            if pr:
                out["correlations"].append({"x": a, "y": b, "pearson": pr["r"], "pearson_p": pr["p"],
                                            "spearman": (sr or {}).get("r"), "spearman_p": (sr or {}).get("p"), "n": pr["n"]})
    out["correlations"].sort(key=lambda d: -abs(d["pearson"]))

    # 分组比较
    for c in cats:
        vals = sorted(set(str(r.get(c)) for r in data if not is_missing(r.get(c))))
        if not (2 <= len(vals) <= 12):
            continue
        for y in numeric:
            groups, names = [], []
            for v in vals:
                g = [r.get(y) for r in data if str(r.get(c)) == v and isinstance(r.get(y), (int, float))]
                if g:
                    groups.append(g); names.append(v)
            if len(groups) < 2:
                continue
            a = anova(groups)
            if not a:
                continue
            rec = {"group_by": c, "variable": y, "k": len(groups), "n": sum(len(g) for g in groups),
                   "group_stats": [{"name": nm, "n": len(g), "mean": sum(g) / len(g),
                                    "sd": (math.sqrt(sum((x - sum(g) / len(g)) ** 2 for x in g) / (len(g) - 1)) if len(g) > 1 else 0.0)}
                                   for nm, g in zip(names, groups)],
                   "anova_F": a["F"], "anova_p": a["p"], "eta2": a["eta2"]}
            kw = kruskal(groups)
            if kw:
                rec["kruskal_H"], rec["kruskal_p"] = kw["H"], kw["p"]
            if len(groups) == 2:
                wt = welch(groups[0], groups[1])
                if wt:
                    rec["welch_t"], rec["welch_df"], rec["welch_p"] = wt["t"], wt["df"], wt["p"]
                    rec["cohen_d"] = wt["cohen_d"]
            out["groups"].append(rec)
    out["groups"].sort(key=lambda d: d["anova_p"])
    if len(out["groups"]) > max_groups:
        out["groups"] = out["groups"][:max_groups]
    # 多重比较提醒
    ntest = max(1, len(out["groups"]) + len(out["correlations"]))
    sig = sum(1 for g in out["groups"] if g["anova_p"] < 0.05)
    out["n_tests"] = ntest
    out["notes"].append("共做 %d 个分组检验 + %d 个相关检验；未校正显著 %d 个，Bonferroni 阈值 0.05/%d=%.4g（报告 p 值为未校正，结论按证据强度表述）"
                        % (len(out["groups"]), len(out["correlations"]), sig, ntest, 0.05 / ntest))

    # 回归：targets 里第一个数值列（或 case 指定）；否则取与其它变量平均 |r| 最大的数值列
    tg = [t for t in (targets or []) if t in numeric]
    if not tg and numeric:
        best = None
        for f in numeric:
            rs = [abs(c["pearson"]) for c in out["correlations"] if f in (c["x"], c["y"])]
            score = sum(rs) / len(rs) if rs else 0
            if best is None or score > best[0]:
                best = (score, f)
        if best and best[0] > 0.05:
            tg = [best[1]]
    out["targets"] = tg
    if tg:
        y = tg[0]
        cand = [f for f in numeric if f != y]   # 回归只用实质数值变量，质量标记列（flag_*）不进模型
        preds = []
        for f in cand:
            vals = [r.get(f) for r in data if isinstance(r.get(f), (int, float))]
            if len(vals) >= 3 and max(vals) > min(vals):
                preds.append(f)
        rows_ok = [r for r in data if isinstance(r.get(y), (int, float)) and all(isinstance(r.get(p), (int, float)) for p in preds)]
        if rows_ok and preds:
            yv = [float(r[y]) for r in rows_ok]
            Xc = [[float(r[p]) for r in rows_ok] for p in preds]
            res = _ols_safe(yv, Xc, preds)
            if res:
                res["y"] = y
                out["regression"] = res
    return out


def _ols_safe(yv, Xc, names):
    """先直接拟合；奇异/共线时按 |r| 最大的一对逐步剔除一个自变量，再拟合。"""
    res = ols(yv, Xc, names)
    if res and "error" not in res:
        return res
    keep = list(range(len(names)))
    while len(keep) > 1:
        sub = [Xc[i] for i in keep]
        nm = [names[i] for i in keep]
        r = ols(yv, sub, nm)
        if r and "error" not in r:
            r["dropped_collinear"] = [names[i] for i in range(len(names)) if i not in keep]
            return r
        best = None
        for a in range(len(keep)):
            for b in range(a + 1, len(keep)):
                c = pearson(Xc[keep[a]], Xc[keep[b]])
                if c and (best is None or abs(c["r"]) > best[0]):
                    best = (abs(c["r"]), b)
        if best is None:
            break
        keep.pop(best[1])
    return res


# ------------------------------------------------------------------ SVG 图表（纯字符串生成，不依赖 matplotlib；原生 <text>，可编辑）
def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _nice_ticks(lo, hi, n=5):
    if hi <= lo:
        hi = lo + 1.0
    raw = (hi - lo) / float(n)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    start = math.ceil(lo / step) * step
    ticks = []
    v = start
    while v <= hi + 1e-9 * step and len(ticks) < 20:
        ticks.append(v)
        v += step
    return ticks


def _svg(w, h, title, body):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
            'font-family="Arial, Helvetica, sans-serif">\n' % (w, h, w, h)
            + '<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>\n' % (w, h)
            + '<text x="%.1f" y="22" font-size="15" text-anchor="middle" fill="#1a1a1a">%s</text>\n' % (w / 2.0, esc(title))
            + "\n".join(body) + "\n</svg>\n")


def _frame(o, ml, mt, pw, ph, xlo, xhi, ylo, yhi, xlabel, ylabel, xform=None, yform=None):
    xform = xform or (lambda v: fmt(v, 4))
    yform = yform or (lambda v: fmt(v, 4))
    o.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333333" stroke-width="1"/>' % (ml, mt + ph, ml + pw, mt + ph))
    o.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333333" stroke-width="1"/>' % (ml, mt, ml, mt + ph))
    for t in _nice_ticks(xlo, xhi):
        px = ml + (t - xlo) / (xhi - xlo) * pw
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (px, mt + ph, px, mt + ph + 4))
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="middle" fill="#1a1a1a">%s</text>' % (px, mt + ph + 17, esc(xform(t))))
    for t in _nice_ticks(ylo, yhi):
        py = mt + (1 - (t - ylo) / (yhi - ylo)) * ph
        o.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (ml - 4, py, ml, py))
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="end" fill="#1a1a1a">%s</text>' % (ml - 7, py + 4, esc(yform(t))))
    if xlabel:
        o.append('<text x="%.1f" y="%d" font-size="12" text-anchor="middle" fill="#1a1a1a">%s</text>' % (ml + pw / 2.0, mt + ph + 36, esc(xlabel)))
    if ylabel:
        o.append('<text x="16" y="%.1f" font-size="12" text-anchor="middle" fill="#1a1a1a" transform="rotate(-90 16 %.1f)">%s</text>'
                 % (mt + ph / 2.0, mt + ph / 2.0, esc(ylabel)))


def chart_hist(values, title, xlabel, nbins=20, w=660, h=420):
    ml, mr, mt, mb = 66, 22, 44, 58
    pw, ph = w - ml - mr, h - mt - mb
    vals = [float(v) for v in values if isinstance(v, (int, float))]
    if not vals:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    lo, hi = min(vals), max(vals)
    if hi <= lo:
        hi = lo + 1.0
    counts = [0] * nbins
    for v in vals:
        counts[min(nbins - 1, int((v - lo) / (hi - lo) * nbins))] += 1
    ymax = max(counts) or 1
    o = []
    _frame(o, ml, mt, pw, ph, lo, hi, 0, ymax, xlabel, "频数")
    bw = pw / float(nbins)
    for i, c in enumerate(counts):
        if c <= 0:
            continue
        bh = c / float(ymax) * ph
        o.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="#4c72b0" stroke="#2b4a7a" stroke-width="0.5"/>'
                 % (ml + i * bw + 0.5, mt + ph - bh, max(1.0, bw - 1.0), bh))
    return _svg(w, h, title, o)


def chart_box(groups, title, ylabel, w=660, h=420):
    """groups: [(name, values)]"""
    ml, mr, mt, mb = 66, 22, 44, 64
    pw, ph = w - ml - mr, h - mt - mb
    allv = [float(v) for _, g in groups for v in g if isinstance(v, (int, float))]
    if not allv:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    lo, hi = min(allv), max(allv)
    pad = 0.05 * (hi - lo if hi > lo else 1.0)
    lo, hi = lo - pad, hi + pad
    o = []
    _frame(o, ml, mt, pw, ph, 0, len(groups), lo, hi, "", ylabel,
           xform=lambda v: "", yform=lambda v: fmt(v, 4))
    step = pw / float(len(groups))
    for i, (nm, g) in enumerate(groups):
        vals = sorted(float(v) for v in g if isinstance(v, (int, float)))
        if not vals:
            continue
        q1, med, q3 = quantile(vals, 0.25), quantile(vals, 0.5), quantile(vals, 0.75)
        iqr = q3 - q1
        low = min(v for v in vals if v >= q1 - 1.5 * iqr)
        high = max(v for v in vals if v <= q3 + 1.5 * iqr)

        def Y(v):
            return mt + (1 - (v - lo) / (hi - lo)) * ph
        cx = ml + step * (i + 0.5)
        bw = min(46.0, step * 0.5)
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (cx, Y(high), cx, Y(q3)))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (cx, Y(q1), cx, Y(low)))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (cx - bw / 4, Y(high), cx + bw / 4, Y(high)))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (cx - bw / 4, Y(low), cx + bw / 4, Y(low)))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#9ecae1" stroke="#1f4e79" stroke-width="1"/>'
                 % (cx - bw / 2.0, Y(q3), bw, max(1.0, Y(q1) - Y(q3))))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1f4e79" stroke-width="2"/>' % (cx - bw / 2.0, Y(med), cx + bw / 2.0, Y(med)))
        for v in vals:
            if v < low or v > high:
                o.append('<circle cx="%.1f" cy="%.1f" r="2.5" fill="#d62728"/>' % (cx, Y(v)))
        o.append('<text x="%.1f" y="%d" font-size="11" text-anchor="middle" fill="#1a1a1a">%s</text>' % (cx, mt + ph + 17, esc(str(nm)[:14])))
    return _svg(w, h, title, o)


def chart_bar(labels, counts, title, ylabel="计数", w=660, h=420):
    ml, mr, mt, mb = 66, 22, 44, 76
    pw, ph = w - ml - mr, h - mt - mb
    if not counts:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    ymax = max(counts) or 1
    o = []
    _frame(o, ml, mt, pw, ph, 0, len(labels), 0, ymax, "", ylabel, xform=lambda v: "")
    step = pw / float(len(labels))
    for i, (lb, c) in enumerate(zip(labels, counts)):
        bh = c / float(ymax) * ph
        cx = ml + step * (i + 0.5)
        bw = min(52.0, step * 0.62)
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#4c72b0" stroke="#2b4a7a" stroke-width="0.5"/>'
                 % (cx - bw / 2.0, mt + ph - bh, bw, max(1.0, bh)))
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="middle" fill="#1a1a1a">%d</text>' % (cx, mt + ph - bh - 4, c))
        o.append('<text x="%.1f" y="%d" font-size="11" text-anchor="middle" fill="#1a1a1a">%s</text>' % (cx, mt + ph + 17, esc(str(lb)[:14])))
    return _svg(w, h, title, o)


def chart_heatmap(labels, matrix, title, w=680, h=560):
    ml, mr, mt, mb = 96, 60, 48, 90
    n = len(labels)
    pw, ph = w - ml - mr, h - mt - mb
    if n == 0:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    cell = min(pw / float(n), ph / float(n))
    o = []
    for i in range(n):
        for j in range(n):
            v = matrix[i][j]
            if v is None:
                col = "#f0f0f0"
            elif v >= 0:
                k = min(1.0, v)
                col = "#%02x%02x%02x" % (int(255 - 90 * k), int(255 - 40 * k), int(255 - 10 * k))
            else:
                k = min(1.0, -v)
                col = "#%02x%02x%02x" % (int(255 - 10 * k), int(255 - 90 * k), int(255 - 90 * k))
            x = ml + j * cell
            y = mt + i * cell
            o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="#ffffff" stroke-width="1"/>' % (x, y, cell, cell, col))
            if n <= 12:
                o.append('<text x="%.1f" y="%.1f" font-size="10" text-anchor="middle" fill="#1a1a1a">%s</text>'
                         % (x + cell / 2.0, y + cell / 2.0 + 3.5, fmt(v, 2) if v is not None else "NA"))
    for j, lb in enumerate(labels):
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="end" fill="#1a1a1a">%s</text>' % (ml + j * cell + cell / 2.0, mt - 6, esc(str(lb)[:12])))
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="end" fill="#1a1a1a">%s</text>' % (ml - 6, mt + j * cell + cell / 2.0 + 4, esc(str(lb)[:12])))
    return _svg(w, h, title, o)


def chart_scatter(xs, ys, title, xlabel, ylabel, w=660, h=440):
    ml, mr, mt, mb = 66, 22, 44, 58
    pw, ph = w - ml - mr, h - mt - mb
    pts = [(float(a), float(b)) for a, b in zip(xs, ys) if isinstance(a, (int, float)) and isinstance(b, (int, float))]
    if not pts:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    if x1 <= x0:
        x1 = x0 + 1
    if y1 <= y0:
        y1 = y0 + 1
    o = []
    _frame(o, ml, mt, pw, ph, x0, x1, y0, y1, xlabel, ylabel)
    for a, b in pts:
        px = ml + (a - x0) / (x1 - x0) * pw
        py = mt + (1 - (b - y0) / (y1 - y0)) * ph
        o.append('<circle cx="%.1f" cy="%.1f" r="3" fill="#4c72b0" fill-opacity="0.75"/>' % (px, py))
    return _svg(w, h, title, o)


# ------------------------------------------------------------------ 结论（只用 stats 里的数字，报告与 result.json 同源）
def make_conclusions(stats, prof, log, dropped, outliers):
    out = []
    if stats.get("correlations"):
        c = stats["correlations"][0]
        out.append("最强线性相关：%s 与 %s，Pearson r=%s（p=%s，n=%d），Spearman ρ=%s。"
                   % (c["x"], c["y"], fmt(c["pearson"]), fmt(c["pearson_p"]), c["n"], fmt(c.get("spearman"))))
    else:
        out.append("数值列不足 2 列，未计算相关。")
    tgs = stats.get("targets") or []
    sig = [g for g in stats.get("groups", []) if g.get("anova_p") is not None and g["anova_p"] < 0.05]
    if tgs:
        sig.sort(key=lambda g: (0 if g["variable"] == tgs[0] else 1, g["anova_p"]))
    for g in sig[:3]:
        gs = sorted(g["group_stats"], key=lambda d: -d["mean"])
        extra = ""
        if "welch_p" in g:
            extra = "；两组 Welch t=%s、p=%s、Cohen d=%s" % (fmt(g["welch_t"]), fmt(g["welch_p"]), fmt(g.get("cohen_d")))
        out.append("分组差异：%s 在 %s 各水平间差异显著（ANOVA F=%s，p=%s，η²=%s，k=%d，n=%d）；均值最高 %s=%s、最低 %s=%s%s。"
                   % (g["variable"], g["group_by"], fmt(g["anova_F"]), fmt(g["anova_p"]), fmt(g["eta2"]),
                      g["k"], g["n"], gs[0]["name"], fmt(gs[0]["mean"]), gs[-1]["name"], fmt(gs[-1]["mean"]), extra))
    if not sig and stats.get("groups"):
        g = stats["groups"][0]
        out.append("分组检验：共 %d 组比较，未校正 p<0.05 的有 0 组（最小 p=%s，来自 %s × %s）。"
                   % (len(stats["groups"]), fmt(g["anova_p"]), g["variable"], g["group_by"]))
    reg = stats.get("regression")
    if reg and "coef" in reg:
        idx = sorted(range(1, len(reg["names"])),
                     key=lambda i: -abs(0.0 if math.isnan(reg["t"][i]) else reg["t"][i]))[:3]
        names = "、".join("%s(t=%s)" % (reg["names"][i], fmt(reg["t"][i])) for i in idx)
        out.append("回归（OLS）：因变量 %s，R²=%s（adj R²=%s），n=%d，整体 F=%s（p=%s）；|t| 最大的自变量：%s。"
                   % (reg.get("y"), fmt(reg["r2"]), fmt(reg["adj_r2"]), reg["n"], fmt(reg.get("f")), fmt(reg.get("f_p")), names))
    elif reg:
        out.append("回归未完成：%s" % reg.get("error", "未知原因"))
    if dropped:
        out.append("丢弃了 %d 列：%s。" % (len(dropped), "、".join("%s（%s）" % (d["column"], d["reason"]) for d in dropped)))
    outliers = {k: v for k, v in (outliers or {}).items() if v.get("n", 0) > 0}
    n_out = sum(v["n"] for v in outliers.values()) if outliers else 0
    if n_out:
        top = sorted(outliers.items(), key=lambda kv: -kv[1]["n"])[:3]
        out.append("异常值（IQR 1.5 规则，仅标记未删除）：标记 %d 个单元格，主要来自 %s。"
                   % (n_out, "、".join("%s(%d)" % (k, v["n"]) for k, v in top)))
    out.append("统计口径：p 值为未做多重比较校正的原始值（共 %d 个检验，Bonferroni 阈值 %s）；结论按证据强度理解。"
               % (stats.get("n_tests", 0), fmt(0.05 / max(1, stats.get("n_tests", 1)))))
    return out


def build_report(case_id, case, info):
    """把 info（run_analysis 汇总）渲染为中文 Markdown 报告。"""
    L = []
    A = L.append
    prof, stat, log = info["profile_before"], info["stats"], info["clean_log"]
    q = info.get("questions") or []
    A("# 数据分析报告：%s" % (case_id or "case"))
    A("")
    if case.get("title") or case.get("name"):
        A("**任务**：%s" % (case.get("title") or case.get("name")))
        A("")
    if q:
        A("**题目要求/问题**")
        for i, s in enumerate(q[:10], 1):
            A("%d. %s" % (i, s))
        A("")
    A("## 1. 摘要")
    A("")
    for c in info["conclusions"]:
        A("- " + c)
    A("")
    A("## 2. 数据与字段")
    A("")
    A("原始表：%d 行 × %d 列；清洗后：%d 行 × %d 列。" % (prof["n_rows"], prof["n_cols"], info["profile_after"]["n_rows"], info["profile_after"]["n_cols"]))
    A("")
    A("| 字段 | 类型 | 缺失 | 缺失率 | 唯一值 | 均值 | 标准差 | 最小 | 中位 | 最大 |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for f, d in prof["columns"].items():
        A("| %s | %s | %d | %s | %d | %s | %s | %s | %s | %s |" % (
            f, d["type"], d["missing"], fmt(d["missing_rate"]), d["n_unique"],
            fmt(d.get("mean")), fmt(d.get("sd")), fmt(d.get("min")), fmt(d.get("median")), fmt(d.get("max"))))
    A("")
    if info.get("queries"):
        A("### 数据库查询")
        A("")
        A("| 查询 | SQL | 状态 | 行数 |")
        A("|---|---|---|---|")
        for k, v in info["queries"].items():
            A("| %s | `%s` | %s | %s |" % (k, str(v.get("sql", ""))[:80].replace("|", "\\|"), "ok" if v.get("ok") else "失败", len(v.get("rows") or [])))
        A("")
        for k, v in info["queries"].items():
            if not v.get("ok"):
                A("- 查询 `%s` 失败：%s" % (k, v.get("error")))
        if any(not v.get("ok") for v in info["queries"].values()):
            A("")
    A("## 3. 清洗规则与影响（每一步都留痕）")
    A("")
    A("| 规则 | 动作 | 影响 |")
    A("|---|---|---|")
    for e in log:
        if e["rule"] == "R1_trim":
            eff = "改动 %d 个单元格" % e["changed_cells"]
        elif e["rule"] == "R2_dedup":
            eff = "删除 %d 行（%d → %d）" % (e["dropped"], e["rows_before"], e["rows_after"])
        elif e["rule"] == "R3_coerce":
            eff = "转换 %d 个单元格" % e["converted_cells"]
        elif e["rule"] == "R5_missing":
            eff = "列 %d → %d；填补/丢列明细见 stats.json" % (e.get("cols_before", 0), e.get("cols_after", 0))
        elif e["rule"] == "R6_outlier":
            eff = "标记 %d 个单元格" % sum(v["n"] for v in e.get("details", {}).values())
        else:
            eff = ""
        A("| %s | %s | %s |" % (e["rule"], e["action"], eff))
    A("")
    if info.get("imputed"):
        A("缺失处理明细：")
        for f, d in info["imputed"].items():
            A("- `%s`：%s（缺失 %d 个，占 %s；%s）" % (f, d["action"], d["missing"], fmt(d["rate"]),
                                                   ("填补值 " + fmt(d.get("value"))) if "value" in d else "整列丢弃"))
        A("")
    A("## 4. 统计分析")
    A("")
    A("### 4.1 描述统计（清洗后）")
    A("")
    A("| 变量 | n | 均值 | 标准差 | 最小 | Q1 | 中位 | Q3 | 最大 | 偏度 |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for f, d in info["stats"]["descriptive"].items():
        if not d.get("n"):
            continue
        A("| %s | %d | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            f, d["n"], fmt(d["mean"]), fmt(d["sd"]), fmt(d["min"]), fmt(d["q1"]), fmt(d["median"]), fmt(d["q3"]), fmt(d["max"]), fmt(d["skew"])))
    A("")
    if info["stats"]["correlations"]:
        A("### 4.2 相关（按 |Pearson r| 降序，前 12 对）")
        A("")
        A("| 变量对 | Pearson r | p | Spearman ρ | n |")
        A("|---|---|---|---|---|")
        for c in info["stats"]["correlations"][:12]:
            A("| %s ~ %s | %s | %s | %s | %d |" % (c["x"], c["y"], fmt(c["pearson"]), fmt(c["pearson_p"]), fmt(c.get("spearman")), c["n"]))
        A("")
    if info["stats"]["groups"]:
        A("### 4.3 分组比较（ANOVA / Welch t / Kruskal-Wallis，按 p 升序，前 12 组）")
        A("")
        A("| 因变量 | 分组变量 | 组数 | ANOVA F | p | η² | Welch p | Kruskal p | 各组均值 |")
        A("|---|---|---|---|---|---|---|---|---|")
        for g in info["stats"]["groups"][:12]:
            gs = "; ".join("%s=%s(n=%d)" % (d["name"], fmt(d["mean"]), d["n"]) for d in g["group_stats"][:8])
            A("| %s | %s | %d | %s | %s | %s | %s | %s | %s |" % (
                g["variable"], g["group_by"], g["k"], fmt(g["anova_F"]), fmt(g["anova_p"]), fmt(g["eta2"]),
                fmt(g.get("welch_p")), fmt(g.get("kruskal_p")), gs[:160]))
        A("")
    reg = info["stats"].get("regression")
    if reg and "coef" in reg:
        A("### 4.4 多元线性回归（OLS）：%s ~ %s" % (reg.get("y"), " + ".join(reg["names"][1:])))
        A("")
        A("n=%d；R²=%s；adj R²=%s；F=%s（p=%s）；残差标准差=%s。" % (reg["n"], fmt(reg["r2"]), fmt(reg["adj_r2"]), fmt(reg.get("f")), fmt(reg.get("f_p")), fmt(reg.get("resid_sd"))))
        A("")
        A("| 项 | 系数 | 标准误 | t | p |")
        A("|---|---|---|---|---|")
        for i, nm in enumerate(reg["names"]):
            A("| %s | %s | %s | %s | %s |" % (nm, fmt(reg["coef"][i]), fmt(reg["se"][i]), fmt(reg["t"][i]), fmt(reg["p"][i])))
        A("")
    elif reg:
        A("### 4.4 回归")
        A("")
        A("未完成：%s" % reg.get("error"))
        A("")
    A("## 5. 图表（为什么选这种图）")
    A("")
    A("| 图 | 文件 | 选图理由 |")
    A("|---|---|---|")
    for c in info["charts"]:
        A("| %s | `%s` | %s |" % (c["title"], c["rel"], c["why"]))
    A("")
    A("## 6. 局限与不确定性")
    A("")
    for u in info["uncertainty"]:
        A("- " + u)
    A("")
    A("## 7. 复现")
    A("")
    A("- 运行：`python scripts/run_analysis.py --input /input --out /app/output --work /app/work`（同一命令可重跑；规则固定、无随机数）。")
    A("- 中间产物：`stats.json`（全部统计数字）、`clean_rows.csv`（清洗后数据 + 标记列）、`rules.json`（规则表）。")
    for d in info["data_files"]:
        A("- 输入 `%s`（sha256 前 16 位 `%s`，%d 行 %d 列）。" % (d["rel"], d["sha"], d["rows"], d["cols"]))
    A("- 依赖：Python 3 标准库；图表为 SVG（原生 `<text>` + 矢量图元，可编辑）。")
    A("")
    A("> 本报告数字由 `stats.json` 同源生成；`check_output.py` 会逐项核对报告数字与产物。")
    return "\n".join(L) + "\n"


def build_result(case_id, case, info, status="success"):
    art = info["artifacts"]
    res = {
        "case_id": case_id,
        "status": status,
        "task": case.get("title") or case.get("name") or "",
        "artifacts": art,
        "summary": info["conclusions"],
        "questions": info.get("questions") or [],
        "data_files": info["data_files"],
        "rows_raw": info["profile_before"]["n_rows"],
        "cols_raw": info["profile_before"]["n_cols"],
        "rows_clean": info["profile_after"]["n_rows"],
        "cols_clean": info["profile_after"]["n_cols"],
        "cleaning": [{"rule": e["rule"], "action": e["action"]} for e in info["clean_log"]],
        "stats_path": art.get("stats"),
        "charts": [{"file": c["file"], "rel": c["rel"], "title": c["title"]} for c in info["charts"]],
        "queries": {k: {"ok": bool(v.get("ok")), "rows": len(v.get("rows") or []), "error": v.get("error")} for k, v in (info.get("queries") or {}).items()},
        "evidence": info["evidence"],
        "uncertainty": info["uncertainty"],
        "change_log": info["change_log"],
    }
    contract = case.get("output_contract")
    info["contract_notes"] = []
    if isinstance(contract, dict):
        for k, v in contract.items():
            if k not in res:
                res[k] = _contract_value(k, v, info)
                info["contract_notes"].append(k)
    elif isinstance(contract, list):
        for k in contract:
            kk = k if isinstance(k, str) else str(k)
            if kk not in res:
                res[kk] = _contract_value(kk, None, info)
                info["contract_notes"].append(kk)
    return res


def _contract_value(key, spec, info):
    """按 output_contract 的字段名猜一个真值（优先指到真实产物，不编造数字）。"""
    k = str(key).lower()
    art = info["artifacts"]
    if any(w in k for w in ("report", "markdown", "报告", "md")):
        return art.get("report")
    if any(w in k for w in ("chart", "figure", "plot", "图")):
        return [c["rel"] for c in info["charts"]]
    if any(w in k for w in ("stat", "metric", "result", "table", "统计", "结果")):
        return art.get("stats")
    if any(w in k for w in ("clean", "清洗", "quality", "质量")):
        return art.get("clean_rows")
    if any(w in k for w in ("log", "log_", "日志", "trace")):
        return art.get("run_log")
    if any(w in k for w in ("code", "script", "代码")):
        return "scripts/run_analysis.py"
    if any(w in k for w in ("summary", "conclusion", "结论", "摘要")):
        return info["conclusions"]
    if any(w in k for w in ("uncertain", "不确定", "limit")):
        return info["uncertainty"]
    if any(w in k for w in ("source", "来源", "evidence", "证据")):
        return info["evidence"]
    return "见 report.md / stats.json"
