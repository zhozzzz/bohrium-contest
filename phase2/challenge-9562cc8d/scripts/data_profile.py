#!/usr/bin/env python3
"""data_profile.py — 数据体检：字典/类型/缺失/重复/单位/来源选择。

新入口:
  python scripts/data_profile.py --input /input --out work [--case /input/case.json]
  python scripts/data_profile.py --data data.csv --out work [--table T]
支持无表头 .data（保留首行）、SQLite 多表（列出表/行数/选中理由）、case query。
"""
import argparse
import datetime
import json
import math
import os
import re
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402
import input_resolver  # noqa: E402

UNIT_PARENS = re.compile(r"^\s*(.*?)\s*[\(\[\{]\s*([^\)\]\}]{1,16})\s*[\)\]\}]\s*$")
UNIT_SLASH = re.compile(r"^\s*(.*?)\s*/\s*([A-Za-z%°℃µμ]{1,8})\s*$")
DT_RE = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2})?)?")
NONNEG_HINTS = ("strength", "compressive", "强度", "biomass", "生物量", "viability", "活力",
                "concentration", "浓度", "alcohol", "酒精", "proline", "脯氨酸", "flavanoids",
                "类黄酮", "magnesium", "镁", "cement", "水泥", "water", "水", "aggregate", "骨料",
                "slag", "矿渣", "ash", "粉煤灰", "age", "龄期", "petal", "花瓣", "sepal", "花萼",
                "count", "计数", "mass", "质量", "weight", "重量")


def clean_column_label(name):
    """精简 UCI 长列名：去 component 注释、规范重复单位说明；只影响展示。"""
    s = str(name)
    s = re.sub(r"\s*\(component\s+\d+\)", "", s, flags=re.I)
    s = re.sub(r"\(\s*kg\s+in\s+a\s+m\^?3\s+mixture\s*\)", "(kg/m³)", s, flags=re.I)
    s = re.sub(r"\(\s*MPa\s*,\s*megapascals\s*\)", "(MPa)", s, flags=re.I)
    s = s.replace("m^3", "m³")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def canonical_unit(u):
    u = str(u or "").strip()
    low = u.lower()
    if "mpa" in low or "megapascal" in low:
        return "MPa"
    if "kg" in low and ("m^3" in low or "m³" in low):
        return "kg/m³"
    return u.replace("m^3", "m³")


def split_unit(name):
    m = UNIT_PARENS.match(name)
    if m and m.group(1).strip():
        return m.group(1).strip(), m.group(2).strip()
    m = UNIT_SLASH.match(name)
    if m and m.group(1).strip():
        return m.group(1).strip(), m.group(2).strip()
    return name, ""


def profile_table(path, table=None, case=None):
    t = dataio.load_table(path, table, case=case)
    cols = t["columns"]
    rows = t["rows"]
    n = len(rows)
    rec = {"path": os.path.abspath(path), "data_file": os.path.basename(path),
           "table": t.get("table"), "tables": t.get("tables", []),
           "table_counts": t.get("table_counts", {}), "table_columns": t.get("table_columns", {}),
           "table_selection": t.get("table_selection"), "query": t.get("query"),
           "headerless": t.get("headerless"), "header_source": t.get("header_source"),
           "n_rows": n, "n_cols": len(cols), "columns": [],
           "duplicate_rows": 0, "notes": [], "anomalies": [], "data_sha256": None}
    import hashlib
    rec["data_sha256"] = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if t.get("headerless"):
        rec["notes"].append("headerless input: first row kept as data; column names from %s" % t.get("header_source"))
    if t.get("query"):
        rec["notes"].append("SQL query used: " + str(t.get("query"))[:240])
    if t.get("tables"):
        rec["notes"].append("SQLite tables/counts: %s" % json.dumps(t.get("table_counts", {}), ensure_ascii=False))
        rec["notes"].append("table selection: %s -> %s" % (t.get("table_selection"), t.get("table")))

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
        miss_marker = sum(1 for v in vals if dataio.is_missing(v))
        nonmiss = [v for v in vals if not dataio.is_missing(v)]
        converted = [(v, dataio.to_float(v)) for v in nonmiss]
        nums = [x for _, x in converted if x is not None]
        unconv = [v for v, x in converted if x is None]
        numeric_like = len(nums)
        uniq = len({str(v) for v in nonmiss})
        label_name = clean_column_label(str(c))
        base, unit = split_unit(label_name)
        unit = canonical_unit(unit)
        cinfo = {"name": c, "base_name": base, "unit": unit, "missing": miss_marker,
                 "missing_pct": round(100.0 * miss_marker / max(1, n), 1), "unique": uniq}
        # 数值列：容错数值占比 ≥80%（去掉缺失占位后），无法转数值的纯文本按缺失处理并留痕。
        is_numeric = bool(nonmiss) and numeric_like > 0 and numeric_like >= max(1, math.ceil(0.8 * len(nonmiss)))
        if is_numeric:
            arr = nums
            miss = n - numeric_like
            cinfo.update({"missing": miss, "missing_pct": round(100.0 * miss / max(1, n), 1),
                          "numeric_converted": numeric_like,
                          "unconvertible_text": len(unconv),
                          "percent_values": sum(1 for v in nonmiss if str(v).strip().endswith(("%", "％")))})
            if unconv:
                cinfo["unconvertible_samples"] = [str(v) for v in unconv[:5]]
            cinfo.update({"dtype": "numeric", "min": min(arr), "max": max(arr),
                          "mean": round(st.mean(arr), 6),
                          "sd": round(st.stdev(arr), 6) if len(arr) > 1 else None,
                          "median": st.median(arr)})
            # 明显的物理非负量出现负值：只记录、保留原值，不擅自删行/改值
            low_name = (base + " " + str(c)).lower()
            if any(h.lower() in low_name for h in NONNEG_HINTS):
                neg = [x for x in arr if x < 0]
                if neg:
                    anomal = {"column": c, "rule": "physical non-negative quantity has negative values",
                              "count": len(neg), "min": min(neg),
                              "note": "kept original values; not dropped or modified; plotted as-is"}
                    cinfo["physical_anomalies"] = anomal
                    rec["anomalies"].append(anomal)
                    rec["notes"].append("physical anomalies: %r has %d negative values (min=%s); kept as-is"
                                        % (c, len(neg), min(neg)))
        elif nonmiss and sum(1 for v in nonmiss if DT_RE.match(str(v).strip())) >= 0.8 * len(nonmiss):
            cinfo["dtype"] = "datetime"
        elif uniq <= 30 and uniq < 0.5 * max(1, len(nonmiss)):
            cinfo["dtype"] = "categorical"
            cinfo["values"] = sorted({str(v) for v in nonmiss})[:30]
        else:
            cinfo["dtype"] = "text"
        if cinfo["missing"]:
            rec["notes"].append("column %r has %d missing (%.1f%%)" % (c, cinfo["missing"], cinfo["missing_pct"]))
        if is_numeric:
            rec["notes"].append("column %r numeric conversion: %d values converted%s" % (
                c, numeric_like, ("; %d unrecognized text values treated as missing" % len(unconv)) if unconv else ""))
        rec["columns"].append(cinfo)
    if dup:
        rec["notes"].append("%d duplicate rows" % dup)
    return rec


def to_markdown(profiles, meta):
    lines = ["# 数据字典（data dictionary）", ""]
    if meta.get("case_id") or meta.get("input_dir"):
        lines.append("- case_id: %s" % meta.get("case_id", ""))
        lines.append("- discovery: %s" % meta.get("discovery", ""))
        lines.append("")
    for p in profiles:
        lines.append("## %s%s" % (os.path.basename(p["path"]), (" :: " + p["table"]) if p["table"] else ""))
        lines.append("")
        lines.append("- rows: %d, cols: %d, duplicates: %d, headerless: %s, header_source: %s" % (
            p["n_rows"], p["n_cols"], p["duplicate_rows"], p.get("headerless"), p.get("header_source")))
        if p.get("tables"):
            lines.append("- tables: %s" % ", ".join(str(t) for t in p["tables"]))
        if p.get("table_selection"):
            lines.append("- table_selection: %s" % p["table_selection"])
        if p.get("query"):
            lines.append("- query: `%s`" % str(p["query"])[:300])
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
        if p.get("anomalies"):
            lines.append("")
            for a in p["anomalies"]:
                lines.append("- physical anomaly: %s; count=%s; min=%s; %s" % (
                    a.get("column"), a.get("count"), a.get("min"), a.get("note")))
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="")
    ap.add_argument("--data", action="append", default=[], help="csv/tsv/data/db，可重复")
    ap.add_argument("--table", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    case, case_path = input_resolver.load_case(args.input, args.case)
    discovery = input_resolver.discover_data_files(args.input, case) if args.input else {}
    paths = list(args.data or [])
    if not paths and discovery.get("selected"):
        paths = [discovery["selected"]]
    if not paths:
        print("INPUT_MISSING: no --data and no discoverable input")
        sys.exit(3)
    profiles = []
    for d in paths:
        if not os.path.exists(d):
            print("INPUT_MISSING:", d)
            sys.exit(3)
        profiles.append(profile_table(d, args.table or None, case=case))
    meta = {"case_id": case.get("case_id") or case.get("id"), "input_dir": os.path.abspath(args.input) if args.input else "",
            "case_path": case_path, "discovery": (discovery.get("selected") or "") + " | " + (discovery.get("reason") or ""),
            "candidates": discovery.get("candidates", [])}
    json.dump({"case_id": meta["case_id"], "input_dir": meta["input_dir"],
               "discovery": discovery, "profiles": profiles},
              open(os.path.join(args.out, "profile.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    open(os.path.join(args.out, "data_dictionary.md"), "w", encoding="utf-8").write(to_markdown(profiles, meta))
    json.dump(meta, open(os.path.join(args.out, "input_diagnostics.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    for p in profiles:
        print("data_profile: %s%s rows=%d cols=%d dup=%d missing_cols=%d headerless=%s source=%s" % (
            os.path.basename(p["path"]), ("::" + p["table"]) if p["table"] else "",
            p["n_rows"], p["n_cols"], p["duplicate_rows"],
            sum(1 for c in p["columns"] if c["missing"]), p.get("headerless"), p.get("header_source")))
        print("   tables=%s selection=%s" % (p.get("tables"), p.get("table_selection")))
    sys.exit(0)


if __name__ == "__main__":
    main()
