#!/usr/bin/env python3
"""run_all.py — v3 一条命令：clean → verify → 真实 result.json。

v3 的契约纪律：
  * output_contract 原样保留；顶层只填真实产物/真实值，绝不把说明串 setdefault 到顶层。
  * required_files 逐项检查；非默认文件名从真实产物复制补齐；写 missing_required_files。
  * must_keep 结构化（行数/规则数/修改数/未填补声明/报告自洽）。
  * 写 sources（输入/字典/workorder/rules/scripts 路径+sha256）与三类 uncertainty。
  * 只有显式规则/已存在的产物才写；不编造分数、不冒充官方结果。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MOVE = ["cleaned.csv", "cleaning_log.json", "row_changes.csv", "dq_report.json", "dq_report.md", "manifest.json"]
SCRIPT_NAMES = ["run.py", "run_all.py", "clean.py", "cleanlib.py", "dataio.py", "verify_clean.py", "case_rules.py"]


def sha256_file(p):
    import hashlib
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def _load_json(p, default=None):
    try:
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def _norm_key(v):
    import re
    s = str(v).lower().replace("（", "(").replace("）", ")").replace("／", "/")
    return re.sub(r"[\s_\-]+", "", s)


def _norm_rel(v):
    s = str(v).strip().strip('"').strip("'").replace("\\", "/")
    for pre in ("/app/output/", "/app/output", "output/", "./"):
        if s.startswith(pre):
            s = s[len(pre):]
    s = s.lstrip("/")
    parts = s.split("/")
    if not s or any(p in ("", ".", "..") for p in parts):
        return None
    return s


def _default_sources(out, rules_path):
    """required_files 的候选真实来源（按文件名语义，不用说明串）。"""
    assets_dir = os.path.join(HERE, "..", "assets")
    return {
        "cleaned.csv": os.path.join(out, "cleaned.csv"),
        "row_changes.csv": os.path.join(out, "row_changes.csv"),
        "cleaning_log.json": os.path.join(out, "cleaning_log.json"),
        "dq_report.json": os.path.join(out, "dq_report.json"),
        "dq_report.md": os.path.join(out, "dq_report.md"),
        "manifest.json": os.path.join(out, "manifest.json"),
        "clean_check.json": os.path.join(out, "clean_check.json"),
        "rules.json": rules_path,
        "cleaning_rules.md": os.path.join(assets_dir, "cleaning_rules.md"),
        "result.json": os.path.join(out, "result.json"),
    }


def _source_for_required(rel, out, rules_path):
    bn = os.path.basename(rel).lower()
    ext = os.path.splitext(bn)[1].lower()
    defaults = _default_sources(out, rules_path)
    if bn in defaults and os.path.isfile(defaults[bn]):
        return defaults[bn]
    # 非默认命名：从真实产物按语义复制，不凭空造
    if ext == ".csv":
        if "clean" in bn:
            return os.path.join(out, "cleaned.csv")
        if any(x in bn for x in ("change", "row", "diff", "action")):
            return os.path.join(out, "row_changes.csv")
    if ext == ".json":
        if any(x in bn for x in ("audit", "cleaninglog", "cleaning_log")):
            return os.path.join(out, "cleaning_log.json")
        if any(x in bn for x in ("dq", "quality", "report")):
            return os.path.join(out, "dq_report.json")
        if "manifest" in bn:
            return os.path.join(out, "manifest.json")
        if any(x in bn for x in ("check", "verify")):
            return os.path.join(out, "clean_check.json")
        if "rule" in bn:
            return rules_path
        if any(x in bn for x in ("result", "final")):
            return os.path.join(out, "result.json")
    if ext == ".md":
        if any(x in bn for x in ("dq", "quality", "report")):
            return os.path.join(out, "dq_report.md")
        if "rule" in bn:
            return os.path.join(HERE, "..", "assets", "cleaning_rules.md")
    return None


def _required_plan(out, oc, rules_path):
    req = (oc or {}).get("required_files") if isinstance(oc, dict) else None
    if isinstance(req, dict):
        req = list(req.keys())
    if isinstance(req, str):
        req = [req]
    if not isinstance(req, list):
        req = []
    present, missing, copied = [], [], []
    for raw in req:
        rel = _norm_rel(raw)
        if not rel:
            missing.append(str(raw))
            continue
        target = os.path.join(out, rel)
        if os.path.isfile(target):
            if rel not in present:
                present.append(rel)
            continue
        # result.json 由本脚本在本轮最后写出；骨架/最终文件即将存在
        if os.path.basename(rel).lower() == "result.json":
            present.append(rel)
            continue
        src = _source_for_required(rel, out, rules_path)
        if src and os.path.isfile(src):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(src, target)
            present.append(rel)
            copied.append({"required": rel, "from": os.path.abspath(src)})
        else:
            missing.append(rel)
    return present, missing, copied


def _pick_present(prefixes, exts, present, out):
    for rel in present:
        bn = os.path.basename(rel).lower()
        ext = os.path.splitext(bn)[1].lower()
        if any(p in bn for p in prefixes) and ext in exts:
            return rel
    return None


def _map_contract_key(key, out, present, rules_path):
    """只映射真实产物；返回相对路径或 None。绝不返回 output_contract 里的说明串。"""
    nk = _norm_key(key)
    cleaned = {"cleanedcsv", "cleaned", "cleaneddata", "cleanedtable", "cleandata", "cleantable", "data", "datacsv"}
    if nk in cleaned:
        return _pick_present(("clean",), (".csv",), present, out) or ("cleaned.csv" if os.path.isfile(os.path.join(out, "cleaned.csv")) else None)
    if nk in {"rowchanges", "changes", "changelog", "rowchangescsv", "diff"}:
        return _pick_present(("change", "row", "diff"), (".csv",), present, out) or ("row_changes.csv" if os.path.isfile(os.path.join(out, "row_changes.csv")) else None)
    if nk in {"cleaninglog", "cleaninglogjson", "log", "audit", "auditjson"}:
        return _pick_present(("audit", "log"), (".json",), present, out) or ("cleaning_log.json" if os.path.isfile(os.path.join(out, "cleaning_log.json")) else None)
    if nk in {"dqreport", "dqreportjson", "qualityreport", "qualityreportjson", "report", "reportjson", "dataqualityreport", "quality"}:
        return _pick_present(("quality", "dq", "report"), (".json",), present, out) or ("dq_report.json" if os.path.isfile(os.path.join(out, "dq_report.json")) else None)
    if nk in {"dqreportmd", "qualityreportmd", "reportmd"}:
        return _pick_present(("quality", "dq", "report"), (".md",), present, out) or ("dq_report.md" if os.path.isfile(os.path.join(out, "dq_report.md")) else None)
    if nk in {"rules", "rulesjson", "cleaningrules"}:
        return _pick_present(("rule",), (".json",), present, out) or ("rules.json" if os.path.isfile(os.path.join(out, "rules.json")) else None)
    if nk in {"manifest", "manifestjson"}:
        return _pick_present(("manifest",), (".json",), present, out) or ("manifest.json" if os.path.isfile(os.path.join(out, "manifest.json")) else None)
    if nk in {"cleancheck", "cleancheckjson", "check", "checkjson", "verify", "verifyjson"}:
        return _pick_present(("check", "verify"), (".json",), present, out) or ("clean_check.json" if os.path.isfile(os.path.join(out, "clean_check.json")) else None)
    if nk in {"result", "resultjson", "resultfile"}:
        return _pick_present(("result",), (".json",), present, out) or ("result.json" if os.path.isfile(os.path.join(out, "result.json")) else None)
    return None


def _sources(preflight, args, rules_path):
    src = dict(preflight.get("sources") or {})
    src.setdefault("data", {"path": os.path.abspath(args.data), "sha256": sha256_file(args.data)} if os.path.isfile(args.data) else None)
    if args.case and os.path.isfile(args.case):
        src["case"] = {"path": os.path.abspath(args.case), "sha256": sha256_file(args.case)}
    if args.preflight and os.path.isfile(args.preflight):
        src["preflight"] = {"path": os.path.abspath(args.preflight), "sha256": sha256_file(args.preflight)}
    if rules_path and os.path.isfile(rules_path):
        src["rules"] = {"path": os.path.abspath(rules_path), "sha256": sha256_file(rules_path)}
    scripts = []
    for name in SCRIPT_NAMES:
        p = os.path.join(HERE, name)
        if os.path.isfile(p):
            scripts.append({"name": name, "path": os.path.abspath(p), "sha256": sha256_file(p)})
    src["scripts"] = scripts
    return src


def _uncertainty_add(unc, category, detail):
    unc.append({"category": category, "detail": detail})


def _write_result(out, res):
    tmp = os.path.join(out, "result.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(out, "result.json"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--rules", default="")
    ap.add_argument("--key", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--preflight", default="")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)

    preflight = _load_json(args.preflight, {}) if args.preflight else {}
    case = _load_json(args.case, {}) if args.case else {}
    case_id = preflight.get("case_id") or (case.get("case_id") or case.get("id") if isinstance(case, dict) else None)
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if oc is None and isinstance(case, dict):
        oc = case.get("outputContract")
    unc = []
    for x in preflight.get("uncertainty", []) or []:
        if isinstance(x, dict):
            unc.append(x)
        else:
            unc.append({"category": "cannot_judge", "detail": str(x)})
    log = []

    # clean
    cmd = [sys.executable, os.path.join(HERE, "clean.py"), "--data", args.data, "--out", args.work]
    if args.rules:
        cmd += ["--rules", args.rules]
    if args.key:
        cmd += ["--key", args.key]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run(cmd, env=env)
    log.append("clean rc=%d" % p.returncode)
    if p.returncode != 0:
        _uncertainty_add(unc, "run_failed", "clean.py 失败 rc=%d；未生成可信的 cleaned.csv" % p.returncode)
        res = {
            "case_id": case_id, "status": "partial", "stage": "clean_failed",
            "selected_table": preflight.get("selected_table") or args.data,
            "selection": preflight.get("selection"),
            "artifacts": {"rules": os.path.abspath(args.rules)} if args.rules else {},
            "uncertainty": unc,
            "uncertainty_by_category": _group(unc),
            "sources": _sources(preflight, args, args.rules),
            "output_contract": oc,
            "change_log": log + ["clean failed; partial skeleton updated"],
        }
        _write_result(args.out, res)
        sys.exit(4)

    for f in MOVE:
        src = os.path.join(args.work, f)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(args.out, f))
    if args.rules and os.path.isfile(args.rules):
        shutil.copyfile(args.rules, os.path.join(args.out, "rules.json"))

    # verify
    c2 = subprocess.run([sys.executable, os.path.join(HERE, "verify_clean.py"), "--data", args.data,
                         "--out", args.work, "--outfile", os.path.join(args.out, "clean_check.json")],
                        env=env).returncode
    log.append("verify_clean rc=%d" % c2)
    if c2 != 0:
        _uncertainty_add(unc, "run_failed", "verify_clean.py 报错 rc=%d；见 clean_check.json" % c2)

    chk = _load_json(os.path.join(args.out, "clean_check.json"), {}) or {}
    rep = _load_json(os.path.join(args.out, "dq_report.json"), {}) or {}
    rules = _load_json(args.rules, {}) if args.rules else {}
    present, missing, copied = _required_plan(args.out, oc, args.rules)
    if missing:
        _uncertainty_add(unc, "material_missing", "required_files 缺失：%s" % ", ".join(missing))
    if preflight.get("force_partial") and not unc:
        _uncertainty_add(unc, "cannot_judge", "preflight 标记 partial，但未提供具体原因。")
    rbf = rep.get("residual_issues_by_field") or {}
    if rbf:
        _uncertainty_add(unc, "cannot_judge", "残余单位未知按列汇总：%s（样例见 dq_report.residual_issues）" % json.dumps(rbf, ensure_ascii=False))
    elif rep.get("residual_issues"):
        _uncertainty_add(unc, "cannot_judge", "%d 个残余单位/规则问题见 dq_report.residual_issues" % len(rep.get("residual_issues", [])))
    if not chk.get("ok", False) and not any(x.get("category") == "run_failed" for x in unc):
        _uncertainty_add(unc, "run_failed", "verify_clean 未通过；见 clean_check.json")
    status = "success" if (p.returncode == 0 and c2 == 0 and chk.get("ok", False) and not missing
                            and not preflight.get("force_partial") and not unc) else "partial"

    ac = rep.get("action_counts", {}) or {}
    dedup_enabled = bool((rep.get("dedup") or {}).get("enabled", rules.get("dedup_enabled", False)))
    outlier_k = rules.get("outlier_iqr_k")
    impute_policy = rules.get("impute_policy", "none")
    imputed_cells = int(ac.get("impute_lod_half", 0))
    configured_groups = [k for k in ("missing_tokens", "not_detected_tokens", "sentinels", "units", "limits",
                                     "lowercase", "categorical_map", "dedup_key", "round")
                         if rules.get(k) not in (None, "", [], {})]
    if dedup_enabled:
        configured_groups.append("dedup_enabled")
    if outlier_k not in (None, "", 0, False):
        configured_groups.append("outlier_iqr_k")
    if impute_policy not in (None, "", "none"):
        configured_groups.append("impute")
    must_keep = {
        "selected_table": preflight.get("selected_table") or args.data,
        "selection_method": (preflight.get("selection") or {}).get("method"),
        "input_rows": (rep.get("rows") or {}).get("in"),
        "output_rows": (rep.get("rows") or {}).get("out"),
        "removed_exact_duplicate": (rep.get("rows") or {}).get("removed_exact_duplicate"),
        "removed_key_duplicate": (rep.get("rows") or {}).get("removed_key_duplicate"),
        "actions_total": rep.get("actions_total"),
        "rule_count": len(configured_groups),
        "configured_rule_groups": sorted(configured_groups),
        "rule_sources_count": len(rules.get("rule_sources", {}) or {}),
        "dedup_enabled": dedup_enabled,
        "outlier_iqr_enabled": outlier_k not in (None, "", 0, False),
        "no_population_inference": not (outlier_k not in (None, "", 0, False)),
        "imputation_policy": impute_policy,
        "lod_policy": rules.get("lod_policy", "keep"),
        "date_convert": rules.get("date_convert", "auto"),
        "date_convert_by_field": rules.get("date_convert_by_field", {}),
        "imputed_cells": imputed_cells,
        "missing_values_not_imputed": imputed_cells == 0,
        "workorder_present": preflight.get("workorder_present"),
        "dictionary_present": preflight.get("dictionary_present"),
        "report_selfcheck": bool(chk.get("ok", False)),
        "required_files_ok": not missing,
    }
    # 修正 no_population_inference 的布尔写法（避免运算优先级误读）
    must_keep["no_population_inference"] = not (outlier_k not in (None, "", 0, False))

    artifacts = {
        "cleaned_csv": os.path.join(args.out, "cleaned.csv"),
        "dq_report_md": os.path.join(args.out, "dq_report.md"),
        "dq_report_json": os.path.join(args.out, "dq_report.json"),
        "cleaning_log": os.path.join(args.out, "cleaning_log.json"),
        "row_changes": os.path.join(args.out, "row_changes.csv"),
        "manifest": os.path.join(args.out, "manifest.json"),
        "clean_check": os.path.join(args.out, "clean_check.json"),
        "rules": os.path.join(args.out, "rules.json") if os.path.isfile(os.path.join(args.out, "rules.json")) else None,
    }
    res = {
        "case_id": case_id,
        "status": status,
        "selected_table": preflight.get("selected_table") or args.data,
        "selection": preflight.get("selection"),
        "artifacts": artifacts,
        "rows": rep.get("rows"),
        "action_counts": rep.get("action_counts"),
        "selfcheck": {"clean_check": "PASS" if chk.get("ok") else "FAIL",
                      "errors": chk.get("errors", []), "warnings": chk.get("warnings", []),
                      "report_selfcheck": bool(chk.get("ok")), "required_files_ok": not missing},
        "uncertainty": unc,
        "uncertainty_by_category": _group(unc),
        "change_log": log + (["required_files copied: %s" % json.dumps([c["required"] for c in copied], ensure_ascii=False)] if copied else [])
                           + (["required_files missing: %s" % json.dumps(missing, ensure_ascii=False)] if missing else []),
        "output_contract": oc,
        "required_files": present,
        "missing_required_files": missing,
        "must_keep": must_keep,
        "sources": _sources(preflight, args, args.rules),
        "output_contract_notes": {},
    }
    # 契约真值映射：只填真实文件/真实值；认不出的键 null + note
    for k in (oc or {}).keys():
        if k in res:
            continue
        if _norm_key(k) == "requiredfiles":
            res[k] = present
            continue
        if _norm_key(k) == "mustkeep":
            res[k] = must_keep
            continue
        val = _map_contract_key(k, args.out, present, args.rules)
        if val is not None:
            res[k] = val
        else:
            res[k] = None
            res["output_contract_notes"][k] = "未识别的 output_contract 键；原说明保留在 output_contract.%s，顶层为 null" % k
    # 无论契约有没有写 required_files/must_keep，顶层都放真实值
    res.setdefault("required_files", present)
    res.setdefault("must_keep", must_keep)
    if "output_contract_notes" in res and not res["output_contract_notes"]:
        res["output_contract_notes"] = {}
    _write_result(args.out, res)
    print("run_all: status=%s required_files=%d missing=%d -> %s" % (
        status, len(present), len(missing), os.path.join(args.out, "result.json")))
    sys.exit(0 if status == "success" else 6)


def _group(unc):
    out = {}
    for x in unc:
        c = x.get("category", "cannot_judge")
        out.setdefault(c, []).append(x.get("detail", ""))
    return out


if __name__ == "__main__":
    main()
