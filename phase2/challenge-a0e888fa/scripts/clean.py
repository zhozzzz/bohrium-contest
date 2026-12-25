#!/usr/bin/env python3
"""clean.py — 按外置规则清洗科研数据表：缺失 / 未检测 / 低于检出限 / 哨兵值 / 单位换算 / 日期标准化 / 上下限 / 异常值标记 / 去重。

用法:
  python scripts/clean.py --data raw.csv --out work/ [--rules work/rules.json] [--key 样品编号,时间]

输出（全部写在 --out 下）:
  cleaned.csv         清洗后数据（原列 + flag_outlier_<列> 标记列；utf-8-sig）
  cleaning_log.json   输入指纹、规则、动作清单（row/field/before/after/action/reason）、按动作汇总
  row_changes.csv     动作清单的表格版（便于逐行核对）
  dq_report.json      字段级质量报告（缺失率、按原因计数、异常值数、转换数、去重统计、行数核对）
  dq_report.md        人读版报告（数字来自 dq_report.json 同一份计算）
  manifest.json       输入 sha256、规则 sha256、脚本 sha256、时间、python 版本

不覆盖原文件；不静默改数：每个被改动的单元格都有 before/after/action/reason。
退出码: 0 成功；3 缺输入；4 参数/规则问题。
"""
import argparse
import csv
import hashlib
import json
import os
import platform
import re
import sys
import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cleanlib  # noqa: E402
import dataio  # noqa: E402

CELL_ACTIONS = ("strip_whitespace", "set_missing", "impute_lod_half", "convert_unit", "convert_date",
                "number_text", "lowercase", "categorical_map", "round", "unit_unknown")

DATE_SHAPES = [
    ("iso_dash", re.compile(r"^\d{4}-\d{1,2}-\d{1,2}(?:[T ].*)?$")),
    ("slash", re.compile(r"^\d{4}/\d{1,2}/\d{1,2}(?:[ T].*)?$")),
    ("dot", re.compile(r"^\d{4}\.\d{1,2}\.\d{1,2}(?:[ T].*)?$")),
    ("compact", re.compile(r"^\d{8}$")),
    ("dmy", re.compile(r"^\d{1,2}[-/]\d{1,2}[-/]\d{4}$")),
    ("cjk", re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日$")),
]


def date_shape(s):
    """返回日期字符串的形态；用于判断“同列混格式才转 ISO”。"""
    t = str(s).strip()
    for name, pat in DATE_SHAPES:
        if pat.match(t):
            return name
    return None


def sha256_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rules", default="")
    ap.add_argument("--key", default="", help="去重主键列，逗号分隔（覆盖 rules.dedup_key）")
    args = ap.parse_args()

    if not os.path.exists(args.data):
        print("INPUT_MISSING:", args.data)
        sys.exit(3)
    t = dataio.load_table(args.data)
    cols = list(t["columns"])
    rows = [dict(r) for r in t["rows"]]
    rows_in = len(rows)

    rules = json.loads(json.dumps(cleanlib.DEFAULT_RULES))
    if args.rules:
        if not os.path.exists(args.rules):
            print("RULES_MISSING:", args.rules)
            sys.exit(3)
        ur = json.load(open(args.rules, encoding="utf-8-sig"))
        for k, v in ur.items():
            if isinstance(v, dict) and isinstance(rules.get(k), dict):
                rules[k].update(v)
            else:
                rules[k] = v
    if args.key:
        rules["dedup_key"] = [x.strip() for x in args.key.split(",") if x.strip()]
        rules["dedup_enabled"] = True
    key_cols = [c for c in rules.get("dedup_key", []) if c in cols]
    unknown_key = [c for c in rules.get("dedup_key", []) if c not in cols]
    if unknown_key:
        print("WARN unknown dedup key columns:", unknown_key)
    dedup_enabled = bool(rules.get("dedup_enabled", bool(rules.get("dedup_key"))))
    rule_sources = rules.get("rule_sources", {}) or {}

    os.makedirs(args.out, exist_ok=True)
    miss_tokens = {str(x).strip().lower() for x in rules.get("missing_tokens", [])}
    nd_tokens = {str(x).strip().lower() for x in rules.get("not_detected_tokens", [])}
    sentinels = {float(x) for x in rules.get("sentinels", [])}
    miss_by_field = {k: {str(x).strip().lower() for x in v} for k, v in (rules.get("missing_tokens_by_field", {}) or {}).items()}
    nd_by_field = {k: {str(x).strip().lower() for x in v} for k, v in (rules.get("not_detected_tokens_by_field", {}) or {}).items()}
    sent_by_field = {k: {float(x) for x in v} for k, v in (rules.get("sentinels_by_field", {}) or {}).items()}
    lod_policy = rules.get("lod_policy", "keep")
    units_cfg = rules.get("units", {})
    limits_cfg = rules.get("limits", {})
    lowercase_cols = set(rules.get("lowercase", []))
    cat_map = rules.get("categorical_map", {})
    round_cfg = rules.get("round", {})
    # 日期：默认 auto = 只有同列混用多种日期形态才转 ISO；显式 always/never 覆盖
    date_rule = rules.get("date_convert", "auto")
    date_by_field = rules.get("date_convert_by_field", {}) or {}
    date_shapes = {}
    for c in cols:
        shapes = set()
        for r in rows:
            tv = cleanlib.norm_text(r.get(c))
            if tv:
                sh = date_shape(tv)
                if sh:
                    shapes.add(sh)
        date_shapes[c] = shapes
    date_convert_cols = {}
    for c in cols:
        mode = date_by_field.get(c, date_rule.get(c, date_rule.get("default", "auto")) if isinstance(date_rule, dict) else date_rule)
        if mode == "always":
            date_convert_cols[c] = True
        elif mode in ("never", "keep", False):
            date_convert_cols[c] = False
        else:
            date_convert_cols[c] = len(date_shapes.get(c, set())) >= 2

    actions = []
    per_field = {c: {"by_reason": {}, "n_changed_cells": 0, "n_unit_unknown": 0} for c in cols}
    conversions = {"unit": 0, "date": 0, "number_text": 0, "lod_half": 0}
    residual = []
    residual_by_field = {}

    def _source_for_raw(action, field, reason=""):
        """给出动作对应的规则来源（workorder/字典/默认值）。"""
        if action == "flag_outlier":
            return rule_sources.get("outlier", "")
        if action == "drop_row":
            return rule_sources.get("dedup", "")
        if action == "set_missing":
            if reason.startswith("sentinel"):
                d = rule_sources.get("sentinels_by_field", {})
                return (d.get(field, "") if isinstance(d, dict) else "") or rule_sources.get("sentinels", "")
            if reason.startswith("missing_token"):
                d = rule_sources.get("missing_tokens_by_field", {})
                return (d.get(field, "") if isinstance(d, dict) else "") or rule_sources.get("missing_tokens", "")
            if reason.startswith("not_detected"):
                d = rule_sources.get("not_detected_tokens_by_field", {})
                return (d.get(field, "") if isinstance(d, dict) else "") or rule_sources.get("not_detected_tokens", "")
            if reason.startswith("below_lod"):
                return rule_sources.get("lod_policy", "")
            if reason.startswith("out_of_range"):
                d = rule_sources.get("limits", {})
                return d.get(field, "") if isinstance(d, dict) else ""
            return rule_sources.get("missing", "")
        if action in ("convert_unit", "unit_unknown"):
            d = rule_sources.get("units", {})
            return d.get(field, "") if isinstance(d, dict) else ""
        if action == "convert_date":
            d = rule_sources.get("date_by_field", {})
            return (d.get(field, "") if isinstance(d, dict) else "") or rule_sources.get("date", "")
        if action == "number_text":
            return rule_sources.get("number_text", "default: number-text repair")
        if action == "strip_whitespace":
            return rule_sources.get("strip_whitespace", "default: whitespace/zero-width repair")
        if action in ("lowercase", "categorical_map", "round"):
            key = {"lowercase": "lowercase", "categorical_map": "categorical_map", "round": "round"}[action]
            d = rule_sources.get(key, {})
            return d.get(field, "") if isinstance(d, dict) else rule_sources.get(key, "")
        if action == "impute_lod_half":
            return rule_sources.get("lod_policy", "")
        return rule_sources.get("defaults", "")

    def source_for(action, field, reason=""):
        # 铁律：任何 action 的 rule_source 都必须非空；未知来源也显式标 default:<action>
        return _source_for_raw(action, field, reason) or ("default:%s" % action)

    def log(i, field, before, after, action, reason):
        actions.append({"row": i, "field": field, "before": before, "after": after, "action": action,
                        "reason": reason, "rule_source": source_for(action, field, reason)})
        if field in per_field and action in CELL_ACTIONS:
            per_field[field]["n_changed_cells"] += 1
            per_field[field]["by_reason"][action] = per_field[field]["by_reason"].get(action, 0) + 1

    cleaned = []
    for i, r in enumerate(rows):
        out = {}
        for c in cols:
            raw = r.get(c)
            s = cleanlib.norm_text(raw)
            if raw is not None and str(raw) != (s if s is not None else ""):
                log(i, c, str(raw), s, "strip_whitespace", "trim/collapse whitespace or zero-width chars")
            cell = s if s is not None else ""
            low = cell.lower()
            if cell == "":
                out[c] = ""
                continue
            miss_set = miss_tokens | miss_by_field.get(c, set())
            nd_set = nd_tokens | nd_by_field.get(c, set())
            sent_set = sentinels | sent_by_field.get(c, set())
            if low in miss_set:
                out[c] = ""
                log(i, c, cell, "", "set_missing", "missing_token:%s" % low)
                continue
            if low in nd_set:
                out[c] = ""
                log(i, c, cell, "", "set_missing", "not_detected:%s" % low)
                continue
            lod_flag, lod_val = cleanlib.is_lod(cell)
            if lod_flag:
                if lod_policy == "half":
                    v = lod_val / 2.0
                    out[c] = cleanlib.fmt(v)
                    log(i, c, cell, out[c], "impute_lod_half", "below_lod:<%g" % lod_val)
                    conversions["lod_half"] += 1
                elif lod_policy == "missing":
                    out[c] = ""
                    log(i, c, cell, "", "set_missing", "below_lod:<%g" % lod_val)
                else:
                    # v3 默认 keep：<LOD 原样保留，不擅自改编
                    out[c] = cell
                continue
            d = cleanlib.parse_date(cell, c)
            if d is not None:
                if date_convert_cols.get(c, False):
                    out[c] = d
                    if d != cell:
                        log(i, c, cell, d, "convert_date", "->ISO 8601")
                        conversions["date"] += 1
                else:
                    # 未授权/格式统一：保留原字符串
                    out[c] = cell
                continue
            num, unit = cleanlib.parse_number(cell)
            if num is not None:
                if num in sent_set:
                    out[c] = ""
                    log(i, c, cell, "", "set_missing", "sentinel:%g" % num)
                    continue
                val = num
                changed_by_rule = False
                current_value = cell
                if unit is not None:
                    cfg = units_cfg.get(c)
                    if cfg and unit == cfg.get("target"):
                        pass  # 已是目标单位：不是换算；保留原字符串
                    elif cfg and unit in cfg.get("factors", {}):
                        val = num * float(cfg["factors"][unit])
                        log(i, c, cell, cleanlib.fmt(val), "convert_unit",
                            "%s -> %s (x%g)" % (unit, cfg.get("target", ""), float(cfg["factors"][unit])))
                        conversions["unit"] += 1
                        changed_by_rule = True
                        current_value = cleanlib.fmt(val)
                    else:
                        # 未知单位：保留原字符串（含单位），只做按列汇总的 residual；不静默删单位
                        per_field[c]["n_unit_unknown"] += 1
                        residual.append({"row": i, "field": c, "issue": "unit_unknown:%s" % unit})
                        residual_by_field[c] = residual_by_field.get(c, 0) + 1
                        out[c] = cell
                        continue
                if unit is None and cell != cleanlib.fmt(num) and not cleanlib.NUM_RE.match(cell):
                    log(i, c, cell, cleanlib.fmt(num), "number_text", "numeric text normalised")
                    conversions["number_text"] += 1
                    changed_by_rule = True
                    current_value = cleanlib.fmt(num)
                lim = limits_cfg.get(c)
                if lim:
                    lo, hi = lim[0], lim[1] if len(lim) > 1 else None
                    bad = (lo is not None and val < lo) or (hi is not None and val > hi)
                    if bad:
                        out[c] = ""
                        log(i, c, current_value, "", "set_missing", "out_of_range:[%s,%s]" % (lo, hi))
                        continue
                if c in round_cfg:
                    old_val = val
                    val = round(val, int(round_cfg[c]))
                    if old_val != val:
                        log(i, c, current_value, cleanlib.fmt(val), "round", "round to %s decimals" % round_cfg[c])
                        changed_by_rule = True
                        current_value = cleanlib.fmt(val)
                # 未命中任何规则时保留原字符串（"2.0"/"001"/"12 mg/L" 等不静默改写）
                out[c] = current_value if changed_by_rule else cell
            else:
                # 文本：小写化 / 分类映射（规则列），否则保留原文
                if c in lowercase_cols:
                    if cell.lower() != cell:
                        log(i, c, cell, cell.lower(), "lowercase", "rule:lowercase")
                        cell = cell.lower()
                if c in cat_map:
                    for canon, variants in cat_map[c].items():
                        if cell.lower() in {str(v).lower() for v in variants}:
                            if canon != cell:
                                log(i, c, cell, canon, "categorical_map", "map to canonical category")
                                cell = canon
                            break
                out[c] = cell
        cleaned.append(out)

    # ---------- 异常值标记（Tukey IQR，组内不做分组；只标记不删） ----------
    raw_k_iqr = rules.get("outlier_iqr_k")
    flag_cols = []
    outlier_rows = {}
    # v3：只有显式给出 outlier_iqr_k（来自 workorder/字典）才做 IQR；默认 None 不推断
    if raw_k_iqr not in (None, "", 0, False, 0.0):
        k_iqr = float(raw_k_iqr)
        for c in cols:
            vals = []
            for idx, r in enumerate(cleaned):
                v = dataio.to_float(r.get(c))
                if v is not None:
                    vals.append((idx, v))
            if len(vals) < 8:
                continue
            xs = [v for _, v in vals]
            q1, q3 = cleanlib.quantile(xs, 0.25), cleanlib.quantile(xs, 0.75)
            iqr = q3 - q1
            if iqr <= 0:
                continue
            lo, hi = q1 - k_iqr * iqr, q3 + k_iqr * iqr
            fc = "flag_outlier_" + c
            flag_cols.append(fc)
            n_out = 0
            for idx, v in vals:
                flag = 1 if (v < lo or v > hi) else 0
                cleaned[idx][fc] = str(flag)
                if flag:
                    n_out += 1
                    actions.append({"row": idx, "field": fc, "before": "", "after": "1", "action": "flag_outlier",
                                    "reason": "Tukey %.3g*IQR [%.6g, %.6g]" % (k_iqr, lo, hi),
                                    "rule_source": source_for("flag_outlier", fc)})
            outlier_rows[c] = {"q1": q1, "q3": q3, "lower": lo, "upper": hi, "n_outliers": n_out}
            for idx in range(len(cleaned)):
                cleaned[idx].setdefault(fc, "0")

    # ---------- 去重 ----------
    def skey(r):
        return tuple(r.get(c, "") for c in cols)

    removed_exact = []
    removed_key = []
    key_groups = []
    keep_idx = list(range(len(cleaned)))
    if dedup_enabled:
        seen = {}
        keep_idx = []
        for idx, r in enumerate(cleaned):
            k = skey(r)
            if k in seen:
                removed_exact.append(idx)
                actions.append({"row": idx, "field": "*", "before": "", "after": "", "action": "drop_row",
                                "reason": "exact_duplicate_of_row_%d" % seen[k],
                                "rule_source": source_for("drop_row", "*")})
            else:
                seen[k] = idx
                keep_idx.append(idx)

        if key_cols:
            groups = {}
            for idx in keep_idx:
                kk = tuple(cleaned[idx].get(c, "") for c in key_cols)
                groups.setdefault(kk, []).append(idx)
            for kk, idxs in groups.items():
                if len(idxs) < 2:
                    continue
                if rules.get("dedup_keep") == "first":
                    best = idxs[0]
                else:  # most_complete：缺失最少的行；并列取原行号最小
                    def n_miss(ii):
                        return sum(1 for c in cols if cleaned[ii].get(c, "") == "")
                    best = sorted(idxs, key=lambda ii: (n_miss(ii), ii))[0]
                for ii in idxs:
                    if ii != best:
                        removed_key.append(ii)
                        actions.append({"row": ii, "field": "*", "before": "", "after": "", "action": "drop_row",
                                        "reason": "key_duplicate_kept_row_%d" % best,
                                        "rule_source": source_for("drop_row", "*")})
                key_groups.append({"key": {c: cleaned[best].get(c, "") for c in key_cols},
                                   "rows": idxs, "kept_row": best, "dropped_rows": [x for x in idxs if x != best]})
            keep_idx = [idx for idx in keep_idx if idx not in set(removed_key)]

    # ---------- 写 cleaned.csv ----------
    out_cols = cols + flag_cols
    with open(os.path.join(args.out, "cleaned.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=out_cols, extrasaction="ignore", restval="")
        w.writeheader()
        for idx in keep_idx:
            w.writerow({k: cleaned[idx].get(k, "") for k in out_cols})

    with open(os.path.join(args.out, "row_changes.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["row", "field", "before", "after", "action", "reason", "rule_source"])
        w.writeheader()
        for a in actions:
            w.writerow(a)

    # ---------- 报告 ----------
    fields_rep = {}
    for c in cols:
        vals_out = [cleaned[i].get(c, "") for i in keep_idx]
        n_out = len(vals_out)
        n_miss_after = sum(1 for v in vals_out if v == "" or (isinstance(v, str) and v.strip().lower() in miss_tokens))
        by_reason = {}
        for a in actions:
            if a["field"] == c and a["action"] == "set_missing":
                by_reason[a["reason"]] = by_reason.get(a["reason"], 0) + 1
        fields_rep[c] = {
            "n_cells_input": rows_in, "n_cells_output": n_out,
            "n_missing_after": n_miss_after,
            "missing_pct_after": round(100.0 * n_miss_after / max(1, n_out), 2),
            "missing_reasons": by_reason,
            "other_actions": per_field[c]["by_reason"],
            "n_outliers_flagged": (outlier_rows.get(c) or {}).get("n_outliers", 0),
            "outlier_bounds": ([outlier_rows[c]["lower"], outlier_rows[c]["upper"]] if c in outlier_rows else None),
            "n_unit_unknown": per_field[c]["n_unit_unknown"],
        }

    rep = {"input": {"path": os.path.abspath(args.data), "sha256": sha256_file(args.data), "rows": rows_in,
                     "cols": len(cols), "columns": cols, "encoding": t.get("encoding")},
           "output": {"rows": len(keep_idx), "cols": len(out_cols), "columns": out_cols,
                      "flag_columns": flag_cols},
           "rows": {"in": rows_in, "out": len(keep_idx), "removed_exact_duplicate": len(removed_exact),
                    "removed_key_duplicate": len(removed_key),
                    "check": rows_in - len(removed_exact) - len(removed_key) == len(keep_idx)},
           "fields": fields_rep,
           "dedup": {"enabled": dedup_enabled, "key_columns": key_cols, "keep": rules.get("dedup_keep"),
                     "exact_duplicate_rows": removed_exact, "key_groups": key_groups,
                     "key_duplicate_rows": removed_key},
           "conversions": conversions,
           "residual_issues": residual[:200],
           "residual_issues_by_field": residual_by_field,
           "actions_total": len(actions),
           "action_counts": {},
           "rule_sources": rule_sources,
           "policy": {"dedup_enabled": dedup_enabled,
                      "outlier_iqr_k": rules.get("outlier_iqr_k"),
                      "impute_policy": rules.get("impute_policy", "none"),
                      "lod_policy": lod_policy}}
    for a in actions:
        rep["action_counts"][a["action"]] = rep["action_counts"].get(a["action"], 0) + 1
    json.dump(rep, open(os.path.join(args.out, "dq_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    logobj = {"input": rep["input"], "rules": rules, "actions_total": len(actions),
              "action_counts": rep["action_counts"], "actions": actions}
    json.dump(logobj, open(os.path.join(args.out, "cleaning_log.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    manifest = {"created": datetime.datetime.now().isoformat(timespec="seconds"),
                "python": platform.python_version(), "script_sha256": sha256_file(os.path.abspath(__file__)),
                "cleanlib_sha256": sha256_file(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cleanlib.py")),
                "input_sha256": rep["input"]["sha256"], "rules_sha256": (
                    sha256_file(args.rules) if args.rules else None),
                "rules_override_file": os.path.abspath(args.rules) if args.rules else None,
                "seed": None, "randomness": "none (deterministic)"}
    json.dump(manifest, open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    # ---------- dq_report.md ----------
    md = ["# 数据质量报告（清洗后）", "",
          "- 输入：`%s`（%d 行 × %d 列，编码 %s，sha256 %s）" % (
              os.path.basename(args.data), rows_in, len(cols), t.get("encoding"), rep["input"]["sha256"][:16]),
          "- 输出：`cleaned.csv` %d 行 × %d 列（原列 %d + 标记列 %d）" % (len(keep_idx), len(out_cols), len(cols), len(flag_cols)),
          "- 行数核对：%d 输入 − %d 全行重复 − %d 主键重复 = %d 输出（%s）" % (
              rows_in, len(removed_exact), len(removed_key), len(keep_idx), "一致" if rep["rows"]["check"] else "不一致"),
          "- 规则：`rules`（缺失/未检测/哨兵/低于检出限/单位/上下限/大小写/分类映射/去重键）；动作明细见 `cleaning_log.json`、`row_changes.csv`", "",
          "## 1. 字段级问题清单", "",
          "| 字段 | 缺失数(后) | 缺失% | 缺失原因计数 | 其他动作 | 异常值标记数 | 异常值上下界 | 单位未知 |",
          "|---|---|---|---|---|---|---|---|"]
    for c in cols:
        fr = fields_rep[c]
        md.append("| %s | %d | %.2f | %s | %s | %d | %s | %d |" % (
            c, fr["n_missing_after"], fr["missing_pct_after"],
            json.dumps(fr["missing_reasons"], ensure_ascii=False) if fr["missing_reasons"] else "—",
            json.dumps(fr["other_actions"], ensure_ascii=False) if fr["other_actions"] else "—",
            fr["n_outliers_flagged"],
            ("[%.4g, %.4g]" % tuple(fr["outlier_bounds"])) if fr["outlier_bounds"] else "—",
            fr["n_unit_unknown"]))
    md += ["", "## 2. 重复记录", "",
           "- 全行重复删除 %d 行：%s" % (len(removed_exact), removed_exact[:20] if removed_exact else "无"),
           "- 主键列 %s，主键重复删除 %d 行：%s" % (key_cols or "（未配置）", len(removed_key),
                                                removed_key[:20] if removed_key else "无")]
    for g in key_groups[:10]:
        md.append("  - 组 %s：保留行 %d，删除行 %s" % (json.dumps(g["key"], ensure_ascii=False), g["kept_row"], g["dropped_rows"]))
    md += ["", "## 3. 转换记录（汇总）", "",
           "- 单位换算 %d 格；日期转 ISO %d 格；数值文本规范化 %d 格；<LOD 取半 %d 格" % (
               conversions["unit"], conversions["date"], conversions["number_text"], conversions["lod_half"]),
           "- 动作总计数：%s" % json.dumps(rep["action_counts"], ensure_ascii=False), "",
           "## 4. 规则与依据", "",
           "- 缺失：默认只认空/NA/NaN/null/missing；未检测/ND/哨兵等其余记号和 <LOD 处理只有字典/workorder 显式给出才启用；<LOD 默认 keep 原样保留",
           "- 哨兵：%s → 缺失并记原因（仅当字典/workorder 显式声明；默认空）" % (sorted(sentinels) if sentinels else "未配置"),
           "- 异常值：%s" % ("Tukey %.3g×IQR（上下界写入标记列与报告），只标记不删除" % float(rules.get("outlier_iqr_k"))
                            if rules.get("outlier_iqr_k") not in (None, "", 0, False) else "未启用 IQR（v3 默认；只有 workorder/字典显式要求才推断）"),
           "- 去重：%s" % ("去重键 %s，保留策略 %s（缺失最少优先，并列取原行号最小）" % (key_cols or "（无）", rules.get("dedup_keep"))
                          if dedup_enabled else "未要求去重（保留全部行；workorder/字典显式要求才执行）"),
           "- 格式：日期默认 auto（只有同列混格式或显式要求才转 ISO；统一格式保留原串）；单位按 `units` 映射表换算到目标单位并写 before/after", "",
           "## 5. 残余问题（需人工确认）", ""]
    if residual:
        md.append("- 未识别单位按列汇总 %s；样例（前 10 条）：%s" % (
            json.dumps(residual_by_field, ensure_ascii=False),
            json.dumps(residual[:10], ensure_ascii=False)))
    else:
        md.append("- 无单位未知项")
    md += ["- 请确认：上下限（`limits`）与去重键（`dedup_key`）是否符合本数据的物理/业务口径",
           "- 请确认：被标记的异常值是否剔除（%s）" % ("本流程只标记保留，建议做敏感性分析" if rules.get("outlier_iqr_k") not in (None, "", 0, False) else "IQR 当前未启用"), ""]
    md += ["## 6. 规则来源（rule_sources）", "", "```json",
           json.dumps(rule_sources, ensure_ascii=False, indent=1), "```", ""]
    open(os.path.join(args.out, "dq_report.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")

    print("clean: rows_in=%d rows_out=%d removed_exact=%d removed_key=%d actions=%d conversions=%s"
          % (rows_in, len(keep_idx), len(removed_exact), len(removed_key), len(actions), conversions))
    sys.exit(0)


if __name__ == "__main__":
    main()
