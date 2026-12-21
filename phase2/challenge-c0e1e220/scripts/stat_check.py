#!/usr/bin/env python3
"""stat_check.py — 统计结果的独立复核（不看过程，只看数字对不对得上）。

用法:
  python scripts/stat_check.py --data data.csv --result work/stats_result.json --report work/stats_report.md \
      --out work/stat_check.json [--table T]

检查项:
  C1 描述统计回算：从原始数据重算每组 n / mean / sd，与 stats_result.descriptive 逐组比对（rel 1e-6）
  C2 检验选择与假设一致：student_t 需正态+方差齐；welch_t 需正态+方差不齐；mann_whitney_u 需非正态；
      oneway_anova 需正态+方差齐；kruskal_wallis/非参数路径需（非正态 或 方差不齐）
  C3 p 值合法（0<=p<=1）；关键数值无 NaN/Inf
  C4 区间包含点估计：CI 必须包含 diff（若有）
  C5 报告要素齐全：缺失、异常值、重复、假设、效应量、置信区间（CI）
  C6 报告数字一致：若 missing>0/dup>0，报告里写了对应数字
  C7 显著性判定一致：significant_at_alpha == (p < alpha)
  C8 统计量自洽：p 可由（statistic, df）重算得到（t / F / H / z / chi2 路径）

退出码: 0 通过；6 有 error。
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402
import statfuncs as sf  # noqa: E402

REQ_REPORT_TERMS = ["缺失", "异常值", "重复", "假设", "效应量", "置信区间"]


def mean(v):
    return sum(v) / len(v)


def sd(v):
    n = len(v)
    m = mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1)) if n > 1 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--table", default="")
    args = ap.parse_args()

    res = json.load(open(args.result, encoding="utf-8-sig"))
    rep = open(args.report, encoding="utf-8").read()
    t = dataio.load_table(args.data, args.table or res.get("table"))
    errors, warnings, stats = [], [], {}

    # 重算分组
    groups = {}
    for r in t["rows"]:
        gv = r.get(res["group"])
        yv = dataio.to_float(r.get(res["value"]))
        if dataio.is_missing(gv) or yv is None:
            continue
        groups.setdefault(str(gv), []).append(yv)

    # C1
    checked = 0
    for g, d in res.get("descriptive", {}).items():
        vs = groups.get(g)
        if vs is None:
            errors.append("C1 group %r missing in raw data" % g)
            continue
        checked += 1
        if d["n"] != len(vs):
            errors.append("C1 %s n=%s vs raw %d" % (g, d["n"], len(vs)))
        if abs(d["mean"] - mean(vs)) > max(1e-9, abs(mean(vs)) * 1e-6):
            errors.append("C1 %s mean=%s vs raw %.10g" % (g, d["mean"], mean(vs)))
        s = sd(vs)
        if (d["sd"] is None) != (s is None) or (s is not None and abs(d["sd"] - s) > max(1e-9, abs(s) * 1e-6)):
            errors.append("C1 %s sd=%s vs raw %s" % (g, d["sd"], s))
    stats["groups_checked"] = checked

    # C2
    a = res.get("assumptions", {})
    tn = res.get("test", {}).get("test")
    if tn == "student_t" and not (a.get("normality_confirmed") and a.get("variance_homogeneous")):
        errors.append("C2 student_t chosen but assumptions not met")
    if tn == "welch_t" and not (a.get("normality_confirmed") and a.get("variance_homogeneous") is False):
        errors.append("C2 welch_t chosen but normality/homogeneity flags inconsistent")
    if tn == "mann_whitney_u" and a.get("normality_confirmed"):
        errors.append("C2 mann_whitney_u chosen while normality_confirmed=True")
    if tn == "oneway_anova" and not (a.get("normality_confirmed") and a.get("variance_homogeneous")):
        errors.append("C2 oneway_anova chosen but assumptions not met")
    if tn == "kruskal_wallis" and (a.get("normality_confirmed") and a.get("variance_homogeneous")):
        errors.append("C2 kruskal_wallis chosen but normal+homogeneous")
    if a.get("normality_note"):
        warnings.append("C2 " + a["normality_note"])

    # C3
    test = res.get("test", {})
    p = test.get("p")
    if p is None or not (0.0 <= p <= 1.0) or math.isnan(p):
        errors.append("C3 p invalid: %r" % p)
    for k, v in list(test.items()) + list((res.get("effect_size") or {}).items()):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            errors.append("C3 %s is nan/inf" % k)

    # C4
    if test.get("ci") and test.get("diff") is not None:
        lo, hi = test["ci"]
        if not (lo <= test["diff"] <= hi):
            errors.append("C4 CI [%s, %s] does not contain diff %s" % (lo, hi, test["diff"]))

    # C5
    missing_terms = [w for w in REQ_REPORT_TERMS if w not in rep]
    if missing_terms:
        errors.append("C5 report missing terms: %s" % missing_terms)

    # C6
    if res.get("n_dropped_missing", 0) > 0 and str(res["n_dropped_missing"]) not in rep:
        errors.append("C6 report does not mention dropped missing count %s" % res["n_dropped_missing"])
    if res.get("duplicate_rows", 0) > 0 and str(res["duplicate_rows"]) not in rep:
        errors.append("C6 report does not mention duplicate count %s" % res["duplicate_rows"])

    # C7
    alpha = res.get("alpha", 0.05)
    if p is not None and (res.get("significant_at_alpha") != (p < alpha)):
        errors.append("C7 significance flag inconsistent with p=%s alpha=%s" % (p, alpha))

    # C8 统计量自洽
    try:
        if tn in ("student_t", "welch_t", "paired_t"):
            p2 = sf.t_sf2(test["t"], test["df"])
            if abs(p2 - p) > max(1e-8, abs(p) * 1e-6):
                errors.append("C8 p recomputed from t/df (%.6g) != reported %.6g" % (p2, p))
        elif tn == "oneway_anova":
            p2 = sf.f_sf(test["F"], test["df1"], test["df2"])
            if abs(p2 - p) > max(1e-8, abs(p) * 1e-6):
                errors.append("C8 p recomputed from F/df (%.6g) != reported %.6g" % (p2, p))
        elif tn == "kruskal_wallis":
            p2 = sf.chi2_sf(test["H"], test["df"])
            if abs(p2 - p) > max(1e-8, abs(p) * 1e-6):
                errors.append("C8 p recomputed from H/df (%.6g) != reported %.6g" % (p2, p))
        elif tn == "mann_whitney_u":
            p2 = sf.norm_sf2(test["z"])
            if abs(p2 - p) > max(1e-8, abs(p) * 1e-6):
                errors.append("C8 p recomputed from z (%.6g) != reported %.6g" % (p2, p))
        elif tn == "wilcoxon":
            p2 = sf.norm_sf2(test["z"])
            if abs(p2 - p) > max(1e-8, abs(p) * 1e-6):
                errors.append("C8 p recomputed from z (%.6g) != reported %.6g" % (p2, p))
        else:
            warnings.append("C8 no recompute rule for test %r" % tn)
    except KeyError as e:
        errors.append("C8 missing key for recompute: %s" % e)

    rep_out = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings, "stats": stats,
               "test": tn, "p": p}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    json.dump(rep_out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("stat_check: %s | errors=%d warnings=%d test=%s p=%s"
          % ("PASS" if rep_out["ok"] else "FAIL", len(errors), len(warnings), tn, p))
    for e in errors[:20]:
        print("  -", e)
    sys.exit(0 if rep_out["ok"] else 6)


if __name__ == "__main__":
    main()
