#!/usr/bin/env python3
"""verify_clean.py — 清洗结果的独立复核（只看原始数据 + 产出文件，不信过程自述）。

用法:
  python scripts/verify_clean.py --data raw.csv --out work/ --outfile work/clean_check.json

检查项:
  V1 行数核对：输入行 − 全行重复 − 主键重复 == cleaned.csv 行数 == dq_report.rows.out
  V2 哨兵/缺失码清零：cleaned.csv 里不再出现 sentinels、缺失 token、未检测 token、<LOD 文本
  V3 日志可追：把 cleaning_log 中每个单元格动作按序应用到「after」后，保留行的 cleaned 值必须等于最后一次 after
  V4 报告数字自洽：字段缺失数/缺失率/异常值数/动作计数/转换计数 从 cleaned.csv 与 log 重算后与 dq_report 比对
  V5 类型合规：数值列（原列）全部可转 float 或为空；flag_outlier_* 只能是 0/1
  V6 列结构：cleaned 列 == 原列（同序）+ flag 列
  V7 row_changes.csv 行数 == cleaning_log.actions_total
  V8 原文件未被改动：输入 sha256 == manifest.input_sha256；输出不在输入路径
  V9 去重彻底（仅当规则启用去重）：cleaned 里没有全行重复，也没有去重键重复
  V10 上下限：规则 limits 内的列，cleaned 数值不越界（被置缺失的另计）
  V11 铁闸：保留行上 before→after 的每个差异都有匹配日志链；所有 action 的 rule_source 非空

退出码: 0 通过；6 有 error。
"""
import argparse
import csv
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dataio  # noqa: E402


def sha256_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default=".", help="clean.py 的输出目录")
    ap.add_argument("--outfile", default="")
    args = ap.parse_args()
    od = args.out
    errors, warnings, stats = [], [], {}

    rep = json.load(open(os.path.join(od, "dq_report.json"), encoding="utf-8-sig"))
    log = json.load(open(os.path.join(od, "cleaning_log.json"), encoding="utf-8-sig"))
    man = json.load(open(os.path.join(od, "manifest.json"), encoding="utf-8-sig"))
    t = dataio.load_table(args.data)
    raw_rows, cols = t["rows"], list(t["columns"])
    raw_n = len(raw_rows)

    # cleaned.csv
    cleaned = dataio.load_table(os.path.join(od, "cleaned.csv"))
    crows, ccols = cleaned["rows"], cleaned["columns"]
    flag_cols = [c for c in ccols if c.startswith("flag_outlier_")]

    # V1
    n_in = rep["rows"]["in"]
    n_ex = rep["rows"]["removed_exact_duplicate"]
    n_key = rep["rows"]["removed_key_duplicate"]
    if not (n_in == raw_n):
        errors.append("V1 report rows.in=%d != raw rows %d" % (n_in, raw_n))
    if n_in - n_ex - n_key != len(crows) or rep["rows"]["out"] != len(crows):
        errors.append("V1 row accounting: %d-%d-%d != cleaned %d / report out %d" % (n_in, n_ex, n_key, len(crows), rep["rows"]["out"]))
    stats["rows_in"] = n_in
    stats["rows_out"] = len(crows)
    stats["removed_exact"] = n_ex
    stats["removed_key"] = n_key

    # V2
    rules = log.get("rules", {})
    sentinels = {float(x) for x in rules.get("sentinels", [])}
    toks = {str(x).strip().lower() for x in rules.get("missing_tokens", [])} | \
           {str(x).strip().lower() for x in rules.get("not_detected_tokens", [])}
    miss_by_field = {k: {str(x).strip().lower() for x in v} for k, v in (rules.get("missing_tokens_by_field", {}) or {}).items()}
    nd_by_field = {k: {str(x).strip().lower() for x in v} for k, v in (rules.get("not_detected_tokens_by_field", {}) or {}).items()}
    sent_by_field = {k: {float(x) for x in v} for k, v in (rules.get("sentinels_by_field", {}) or {}).items()}
    lod_policy = rules.get("lod_policy", "keep")
    bad = 0
    for r in crows:
        for c in cols:
            v = str(r.get(c, "")).strip()
            if v == "":
                continue
            low = v.lower()
            cell_toks = toks | miss_by_field.get(c, set()) | nd_by_field.get(c, set())
            if low in cell_toks:
                bad += 1
            elif lod_policy != "keep" and (v.startswith("<") or v.startswith("＜")):
                bad += 1
            else:
                f = dataio.to_float(v)
                if f is not None and f in (sentinels | sent_by_field.get(c, set())):
                    bad += 1
    if bad:
        errors.append("V2 %d residual sentinel/missing-token/LOD cells in cleaned.csv" % bad)
    stats["residual_bad_cells"] = bad

    # V3 日志可追
    final_after = {}
    for a in log.get("actions", []):
        if a["field"] in cols and a["action"] not in ("drop_row",):
            final_after[(a["row"], a["field"])] = a["after"]
    kept_idx, dropped = [], set()
    for a in log.get("actions", []):
        if a["action"] == "drop_row":
            dropped.add(a["row"])
    kept_idx = [i for i in range(n_in) if i not in dropped]
    if len(kept_idx) != len(crows):
        errors.append("V3 kept rows from log (%d) != cleaned rows (%d)" % (len(kept_idx), len(crows)))
    mism = 0
    for pos, idx in enumerate(kept_idx[:len(crows)]):
        for c in cols:
            exp = final_after.get((idx, c))
            got = str(crows[pos].get(c, ""))
            if exp is not None and exp != got:
                mism += 1
                if mism <= 5:
                    errors.append("V3 row %d field %s: log after=%r but cleaned=%r" % (idx, c, exp, got))
    stats["log_vs_cleaned_fields_checked"] = len(kept_idx) * len(cols)
    stats["log_vs_cleaned_mismatch"] = mism

    # V11 铁闸：保留行上逐格 before→after 必须被日志链解释；任何 action 的 rule_source 非空
    actions = log.get("actions", [])
    by_cell = {}
    for a in actions:
        if a.get("action") == "drop_row":
            continue
        by_cell.setdefault((a.get("row"), a.get("field")), []).append(a)
    empty_src = [a for a in actions if not str(a.get("rule_source", "")).strip()]
    if empty_src:
        errors.append("V11 %d actions have empty rule_source" % len(empty_src))
    changed_checked = 0
    changed_no_log = 0
    chain_mismatch = 0
    for pos, idx in enumerate(kept_idx[:len(crows)]):
        for c in cols:
            raw_v = str(raw_rows[idx].get(c, "")) if idx < len(raw_rows) else ""
            out_v = str(crows[pos].get(c, ""))
            acts = by_cell.get((idx, c), [])
            if raw_v == out_v:
                continue
            changed_checked += 1
            if not acts:
                changed_no_log += 1
                if changed_no_log <= 5:
                    errors.append("V11 row %d field %s changed %r -> %r without log" % (idx, c, raw_v, out_v))
                continue
            cur = raw_v
            for a in acts:
                if str(a.get("before", "")) != cur:
                    chain_mismatch += 1
                    if chain_mismatch <= 5:
                        errors.append("V11 row %d field %s log before=%r != current %r" % (
                            idx, c, a.get("before"), cur))
                    break
                cur = str(a.get("after", ""))
            else:
                if cur != out_v:
                    chain_mismatch += 1
                    if chain_mismatch <= 5:
                        errors.append("V11 row %d field %s log chain ends %r != cleaned %r" % (
                            idx, c, cur, out_v))
    if changed_no_log:
        errors.append("V11 %d changed cells have no log" % changed_no_log)
    if chain_mismatch:
        errors.append("V11 %d changed cells have mismatched before/after chain" % chain_mismatch)
    stats["changed_cells_checked"] = changed_checked
    stats["changed_without_log"] = changed_no_log
    stats["empty_rule_source_actions"] = len(empty_src)
    stats["log_chain_mismatch"] = chain_mismatch

    # V4 报告数字自洽
    for c in cols:
        fr = rep["fields"][c]
        vals = [str(r.get(c, "")) for r in crows]
        n_miss = sum(1 for v in vals if v == "")
        if n_miss != fr["n_missing_after"]:
            errors.append("V4 field %s missing_after=%s but recomputed %d" % (c, fr["n_missing_after"], n_miss))
        pct = round(100.0 * n_miss / max(1, len(crows)), 2)
        if abs(pct - fr["missing_pct_after"]) > 0.011:
            errors.append("V4 field %s missing_pct=%s but recomputed %.2f" % (c, fr["missing_pct_after"], pct))
        fc = "flag_outlier_" + c
        if fc in ccols:
            n_out = sum(1 for r in crows if str(r.get(fc, "0")) == "1")
            if n_out != fr["n_outliers_flagged"]:
                errors.append("V4 field %s outliers=%s but flag sum %d" % (c, fr["n_outliers_flagged"], n_out))
    # 动作计数
    cnt = {}
    for a in log.get("actions", []):
        cnt[a["action"]] = cnt.get(a["action"], 0) + 1
    if cnt != rep.get("action_counts"):
        errors.append("V4 action_counts mismatch between cleaning_log and dq_report")
    if len(log.get("actions", [])) != log.get("actions_total"):
        errors.append("V4 actions_total=%s != len(actions)=%d" % (log.get("actions_total"), len(log.get("actions", []))))
    stats["actions_total"] = len(log.get("actions", []))
    # 转换计数
    conv = rep.get("conversions", {})
    for key, act in (("unit", "convert_unit"), ("date", "convert_date"), ("number_text", "number_text"), ("lod_half", "impute_lod_half")):
        if conv.get(key, 0) != cnt.get(act, 0):
            errors.append("V4 conversions.%s=%s != log count %d" % (key, conv.get(key), cnt.get(act, 0)))

    # V5 类型 / V6 列
    if ccols[:len(cols)] != cols:
        errors.append("V6 cleaned columns do not start with original columns in order")
    if ccols[len(cols):] != flag_cols:
        errors.append("V6 unexpected extra columns in cleaned.csv")
    for c in cols:
        n_bad = 0
        for r in crows:
            v = str(r.get(c, "")).strip()
            if v != "" and dataio.to_float(v) is None:
                n_bad += 1
        fr = rep["fields"][c]
        # 只有原本就是数值型的列才要求全可转 float：以缺失原因里是否出现过 sentinel/out_of_range/convert 判断不可靠，
        # 因此仅当该列存在 flag_outlier_ 列（数值型）时报错
        if ("flag_outlier_" + c) in ccols and n_bad:
            errors.append("V5 numeric field %s has %d non-numeric cells after cleaning" % (c, n_bad))
    for fc in flag_cols:
        vals = {str(r.get(fc, "")) for r in crows}
        if not vals <= {"0", "1"}:
            errors.append("V5 flag column %s has values %s" % (fc, sorted(vals)[:5]))

    # V7
    with open(os.path.join(od, "row_changes.csv"), encoding="utf-8-sig") as f:
        n_rc = sum(1 for _ in csv.DictReader(f))
    if n_rc != log.get("actions_total"):
        errors.append("V7 row_changes.csv rows=%d != actions_total=%s" % (n_rc, log.get("actions_total")))

    # V8
    if sha256_file(args.data) != man.get("input_sha256"):
        errors.append("V8 input file sha256 changed since cleaning")
    if os.path.abspath(args.data) == os.path.abspath(os.path.join(od, "cleaned.csv")):
        errors.append("V8 cleaned.csv overwrote input")

    # V9（v3：只有规则显式启用去重才要求 cleaned 无重复；否则保留原始重复行是合法行为）
    dedup_enabled = bool(rules.get("dedup_enabled", bool(rules.get("dedup_key"))))
    seen = set()
    dup_after = 0
    for r in crows:
        k = tuple(str(r.get(c, "")) for c in cols)
        if k in seen:
            dup_after += 1
        seen.add(k)
    if dedup_enabled:
        if dup_after:
            errors.append("V9 %d duplicate full rows remain in cleaned.csv" % dup_after)
        keys = [c for c in rules.get("dedup_key", []) if c in cols]
        if keys:
            seenk = set()
            dupk = 0
            for r in crows:
                k = tuple(str(r.get(c, "")) for c in keys)
                if k in seenk:
                    dupk += 1
                seenk.add(k)
            if dupk:
                errors.append("V9 %d duplicate key rows remain in cleaned.csv" % dupk)
    stats["duplicate_rows_after"] = dup_after
    stats["dedup_enabled"] = dedup_enabled

    # V10 上下限
    lim = rules.get("limits", {}) or {}
    for c, lr in lim.items():
        if c not in cols or not lr:
            continue
        lo, hi = lr[0], lr[1] if len(lr) > 1 else None
        viol = 0
        for r in crows:
            v = dataio.to_float(r.get(c))
            if v is None:
                continue
            if (lo is not None and v < lo) or (hi is not None and v > hi):
                viol += 1
        if viol:
            errors.append("V10 field %s has %d values outside limits %s" % (c, viol, lr))

    out = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings, "stats": stats}
    outfile = args.outfile or os.path.join(od, "clean_check.json")
    json.dump(out, open(outfile, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("verify_clean: %s | errors=%d warnings=%d rows_in=%s rows_out=%s actions=%s"
          % ("PASS" if out["ok"] else "FAIL", len(errors), len(warnings),
             stats.get("rows_in"), stats.get("rows_out"), stats.get("actions_total")))
    for e in errors[:20]:
        print("  -", e)
    sys.exit(0 if out["ok"] else 6)


if __name__ == "__main__":
    main()
