#!/usr/bin/env python3
"""data_profile.py — 数据体检：数据字典、字段类型、缺失/重复、数值统计、单位解析。

用法:
  python scripts/data_profile.py --data data.csv --out work/ [--table T]
  python scripts/data_profile.py --data data.csv --data other.db --out work/

输出:
  work/profile.json        （每份数据一条：columns / dtypes / missing / unique / 数值统计 / 单位）
  work/data_dictionary.md  （人读版，便于写图注与坐标轴标目）

列类型猜测（顺序）:
  numeric  —— 非缺失值全部可转 float
  datetime —— 形如 YYYY-MM-DD[ T]HH:MM 的多数值
  categorical —— 去重值 <= 30 且占比 < 0.5
  text —— 其余
单位解析: 列名如 "compressive strength (MPa)" / "浓度[mg/L]" / "时间 / s" 会抽出 unit。
"""
import argparse
import datetime
import json
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402

UNIT_PARENS = re.compile(r"^\s*(.*?)\s*[\(\[\{]\s*([^\)\]\}]{1,16})\s*[\)\]\}]\s*$")
UNIT_SLASH = re.compile(r"^\s*(.*?)\s*/\s*([A-Za-z%°℃µμ]{1,8})\s*$")
DT_RE = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2})?)?")


def split_unit(name):
    m = UNIT_PARENS.match(name)
    if m and m.group(1).strip():
        return m.group(1).strip(), m.group(2).strip()
    m = UNIT_SLASH.match(name)
    if m and m.group(1).strip():
        return m.group(1).strip(), m.group(2).strip()
    return name, ""


def profile_table(path, table=None):
    t = dataio.load_table(path, table)
    cols = t["columns"]
    rows = t["rows"]
    n = len(rows)
    rec = {"path": os.path.abspath(path), "table": t.get("table"), "tables": t.get("tables", []),
           "n_rows": n, "n_cols": len(cols), "columns": [], "duplicate_rows": 0, "notes": []}
    # 重复行
    seen = set()
    dup = 0
    for r in rows:
        key = tuple(str(r.get(c, "")) for c in cols)
        if key in seen:
            dup += 1
        seen.add(key)
    rec["duplicate_rows"] = dup

    for c in cols:
        vals = [r.get(c) for r in rows]
        miss = sum(1 for v in vals if dataio.is_missing(v))
        nonmiss = [v for v in vals if not dataio.is_missing(v)]
        nums = [dataio.to_float(v) for v in nonmiss]
        uniq = len({str(v) for v in nonmiss})
        base, unit = split_unit(str(c))
        cinfo = {"name": c, "base_name": base, "unit": unit, "missing": miss,
                 "missing_pct": round(100.0 * miss / max(1, n), 1), "unique": uniq}
        if nonmiss and all(x is not None for x in nums):
            arr = [x for x in nums if x is not None]
            cinfo.update({"dtype": "numeric", "min": min(arr), "max": max(arr),
                          "mean": round(st.mean(arr), 6),
                          "sd": round(st.stdev(arr), 6) if len(arr) > 1 else None,
                          "median": statistics_median(arr)})
        elif nonmiss and sum(1 for v in nonmiss if DT_RE.match(str(v).strip())) >= 0.8 * len(nonmiss):
            cinfo["dtype"] = "datetime"
        elif uniq <= 30 and uniq < 0.5 * max(1, len(nonmiss)):
            cinfo["dtype"] = "categorical"
            cinfo["values"] = sorted({str(v) for v in nonmiss})[:30]
        else:
            cinfo["dtype"] = "text"
        if miss:
            rec["notes"].append("column %r has %d missing (%.1f%%)" % (c, miss, cinfo["missing_pct"]))
        rec["columns"].append(cinfo)
    if dup:
        rec["notes"].append("%d duplicate rows" % dup)
    return rec


def statistics_median(a):
    return st.median(a)


def to_markdown(profiles):
    lines = ["# 数据字典（data dictionary）", ""]
    for p in profiles:
        lines.append("## %s%s" % (os.path.basename(p["path"]), (" :: " + p["table"]) if p["table"] else ""))
        lines.append("")
        lines.append("- rows: %d, cols: %d, duplicates: %d" % (p["n_rows"], p["n_cols"], p["duplicate_rows"]))
        lines.append("")
        lines.append("| column | dtype | unit | missing | unique | min | max | mean | sd |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for c in p["columns"]:
            lines.append("| %s | %s | %s | %s (%s%%) | %d | %s | %s | %s | %s |" % (
                c["name"], c["dtype"], c.get("unit", ""), c["missing"], c["missing_pct"], c["unique"],
                c.get("min", ""), c.get("max", ""), c.get("mean", ""), c.get("sd", "")))
        if p["notes"]:
            lines.append("")
            for n in p["notes"]:
                lines.append("- note: " + n)
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", action="append", required=True, help="csv/tsv/db，可重复")
    ap.add_argument("--table", default="")
    ap.add_argument("--out", required=True, help="输出目录")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    profiles = []
    for d in args.data:
        if not os.path.exists(d):
            print("INPUT_MISSING:", d)
            sys.exit(3)
        profiles.append(profile_table(d, args.table or None))
    json.dump(profiles, open(os.path.join(args.out, "profile.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    open(os.path.join(args.out, "data_dictionary.md"), "w", encoding="utf-8").write(to_markdown(profiles))

    for p in profiles:
        print("data_profile: %s%s rows=%d cols=%d dup=%d missing_cols=%d" % (
            os.path.basename(p["path"]), ("::" + p["table"]) if p["table"] else "",
            p["n_rows"], p["n_cols"], p["duplicate_rows"],
            sum(1 for c in p["columns"] if c["missing"])))
        for c in p["columns"][:12]:
            print("   %-28s %-12s unit=%-6s miss=%s" % (c["name"], c["dtype"], c.get("unit", ""), c["missing"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
