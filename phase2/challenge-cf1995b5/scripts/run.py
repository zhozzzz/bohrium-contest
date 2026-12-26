#!/usr/bin/env python3
"""run.py — 读材料/契约 → 解包并排序候选 → 确定性修订 → 硬校验 → 渲染 → result.json。

用法:
  python scripts/run.py
  python scripts/run.py --input /input --out /app/output --work /app/work
  python scripts/run.py --plan /app/work/plan_draft.json   # Agent 明确指定草稿

产物: plan.json / plan.md / plan_check.json / case_scan.json / result.json
      有候选时另有 plan_compare.json / plan_compare.md。
注意: 默认只认 --plan 或 work/plan_draft.json 作为 Agent 草稿；
      不再静默复用 work/plan.json 或上一轮脚本产物。
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import planlib  # noqa: E402


def run(cmd):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable] + cmd, capture_output=True, env=env)
    sys.stdout.write((p.stdout or b"").decode("utf-8", "replace"))
    if p.returncode != 0:
        sys.stderr.write((p.stderr or b"").decode("utf-8", "replace")[-1500:])
    return p.returncode


def find_case(inp, work):
    for p in (os.path.join(inp, "case.json"), os.path.join(work, "case.json")):
        if os.path.exists(p):
            return p
    hits = glob.glob(os.path.join(inp, "*.json"))
    return hits[0] if len(hits) == 1 else ""


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def script_sources():
    out = []
    for name in ("run.py", "planlib.py", "check_plan.py", "render_plan.py"):
        p = os.path.join(HERE, name)
        if os.path.isfile(p):
            out.append({"kind": "script", "path": "scripts/" + name, "sha256": sha256_file(p)})
    return out


def write_compare(path_json, path_md, compare):
    json.dump(compare, open(path_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    md = ["# 候选方案比较（共 %d 个）" % len(compare.get("candidates") or []), "",
          "| 排名 | 方案 | 版本 | 可行 | 硬伤数 | 关键路径(min) | 预算合计 | 主要问题 |",
          "|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(compare.get("candidates") or [], 1):
        md.append("| %d | %s | %s | %s | %d | %s | %s | %s |" % (
            i, r.get("id"), r.get("version") or "—", "✅" if r.get("ok") else "❌",
            r.get("n_errors", 0), r.get("total_min"), r.get("budget_total"),
            "; ".join(r.get("errors", [])[:3]).replace("|", "/") or "—"))
    rev = compare.get("revised")
    rec = compare.get("best") or "—"
    if rev and rev.get("ok"):
        rec = "%s（原最佳 %s 不可行，修订后 PASS）" % (rev.get("version") or rev.get("id"), compare.get("best"))
    md += ["", "**推荐**：%s（先可行，再比预算/时长）。" % rec, ""]
    if rev:
        md += ["## 修订版对照", "",
               "| 版本 | 可行 | 硬伤数 | 关键路径(min) | 预算合计 | 说明 |",
               "|---|---|---|---|---|---|"]
        md.append("| %s | %s | %s | %s | %s | %s |" % (
            rev.get("version") or rev.get("id") or "revised", "✅" if rev.get("ok") else "❌",
            rev.get("n_errors", 0), rev.get("total_min"), rev.get("budget_total"),
            "changed=%s；unresolved=%d" % (rev.get("changed"), len(rev.get("unresolved") or []))))
        for x in rev.get("revision") or []:
            md.append("")
            md.append("- `%s`: `%s` → `%s`；原因：%s；来源：%s；影响：%s" % (
                x.get("field"), str(x.get("old")).replace("|", "/"), str(x.get("new")).replace("|", "/"),
                x.get("reason"), x.get("source"), x.get("impact")))
        for x in rev.get("unresolved") or []:
            md.append("- 未解决：%s" % x)
        md.append("")
    open(path_md, "w", encoding="utf-8", newline="\n").write("\n".join(md) + "\n")


def map_required(req, paths):
    low = req.lower()
    base = os.path.basename(low)
    for key, val in paths.items():
        if val and base == key.lower():
            return val
    if "plan_check" in low or "check" in low:
        return paths.get("plan_check.json")
    if "compare" in low:
        return paths.get("plan_compare.json")
    if "case_scan" in low or "scan" in low:
        return paths.get("case_scan.json")
    if "result" in low:
        return paths.get("result.json")
    if "plan" in low and low.endswith(".md"):
        return paths.get("plan.md")
    if "plan" in low:
        return paths.get("plan.json")
    return None


def required_names(output_contract):
    reqs = output_contract.get("required_files") if isinstance(output_contract, dict) else None
    if not reqs:
        return []
    if isinstance(reqs, dict):
        reqs = list(reqs.keys())
    names = []
    for x in reqs if isinstance(reqs, list) else [reqs]:
        if isinstance(x, dict):
            name = x.get("path") or x.get("name") or x.get("file")
        else:
            name = str(x)
        name = (name or "").strip().lstrip("/").replace("\\", "/")
        if name:
            names.append(name)
    return names


def ensure_required(out_dir, output_contract, paths):
    names = required_names(output_contract)
    if not names:
        return [], []
    copied, missing = [], []
    for name in names:
        dest = os.path.join(out_dir, name)
        src = map_required(name, paths)
        if src and os.path.isfile(src):
            os.makedirs(os.path.dirname(dest) or out_dir, exist_ok=True)
            if os.path.realpath(src) != os.path.realpath(dest):
                shutil.copyfile(src, dest)
            copied.append(name)
        else:
            missing.append(name)
    return copied, missing


def refresh_result_copies(out_dir, output_contract, paths, result_path):
    """最终 result.json 写完后，强制刷新所有映射到 result.json 的自定义复制件。"""
    missing = []
    for name in required_names(output_contract):
        src = map_required(name, paths)
        if not src or not os.path.isfile(src):
            continue
        if os.path.realpath(src) != os.path.realpath(result_path):
            continue
        dest = os.path.join(out_dir, name)
        os.makedirs(os.path.dirname(dest) or out_dir, exist_ok=True)
        if os.path.realpath(src) != os.path.realpath(dest):
            shutil.copyfile(src, dest)
        if not os.path.isfile(dest):
            missing.append(name)
    return missing


def merge_plan_uncertainty(res, plan):
    """状态判定后把草稿 uncertainty/notes 合入结果；不影响 status。"""
    vals = []
    u = plan.get("uncertainty")
    if isinstance(u, list):
        vals += [x for x in u if isinstance(x, str) and x.strip()]
    elif isinstance(u, str) and u.strip():
        vals.append(u)
    notes = plan.get("notes")
    if isinstance(notes, list):
        vals += [x for x in notes if isinstance(x, str) and x.strip()]
    elif isinstance(notes, str) and notes.strip():
        vals.append(notes)
    cur = res.setdefault("uncertainty", [])
    for x in vals:
        if x not in cur:
            cur.append(x)


def contract_truth(res, oc, plan_path, md_path):
    if not isinstance(oc, dict):
        return
    res["output_contract"] = oc
    notes = {}
    mapping = {
        "experimental_plan": plan_path,
        "plan": plan_path,
        "plan_json": plan_path,
        "plan_json_path": plan_path,
        "evidence_and_risks": md_path,
        "risks_and_evidence": md_path,
        "confirmations": plan_path,
        "plan_md": md_path,
        "plan_md_path": md_path,
    }
    for k, v in oc.items():
        if k == "must_include":
            if isinstance(v, list):
                res["must_include"] = v
                notes[k] = "kept as required section list; actual content is in plan.json / plan.md"
            else:
                res[k] = None
                notes[k] = "description/unmapped contract value; actual content is in plan.json / plan.md"
        elif k in ("required_files", "output_contract"):
            continue
        elif k in mapping:
            res[k] = mapping[k]
        elif k in ("plan_check", "plan_check_path"):
            res[k] = os.path.join(os.path.dirname(plan_path), "plan_check.json")
        elif k in ("case_scan", "case_scan_path"):
            res[k] = os.path.join(os.path.dirname(plan_path), "case_scan.json")
        elif k in ("plan_compare", "plan_compare_path"):
            p = os.path.join(os.path.dirname(plan_path), "plan_compare.json")
            res[k] = p if os.path.isfile(p) else None
        else:
            res[k] = None
            notes[k] = "unmapped output_contract key; actual produced artifact is plan.json / plan.md / result.json"
    res["output_contract_notes"] = notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--plan", default="")
    ap.add_argument("--case", default="")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    # 上一轮对照报告不得冒充本轮；本轮若有候选会重新生成。
    for _stale in ("plan_compare.json", "plan_compare.md"):
        _p = os.path.join(args.out, _stale)
        if os.path.isfile(_p):
            os.remove(_p)
    un, log = [], []

    case_path = args.case or find_case(args.input, args.work)
    case = {}
    case_id = None
    if case_path and os.path.exists(case_path):
        case = planlib.load_json(case_path)
        case_id = case.get("case_id") or case.get("id")
        log.append("case: %s" % os.path.basename(case_path))
    else:
        un.append("没有找到 case.json（用 --case 指定）；约束（时间/预算/允许域）未知")
        case_path = ""

    mat = planlib.read_materials(args.input, case, case_path)
    docs = mat.get("docs", [])
    cons = planlib.extract_constraints(case, docs=docs)
    cons["material_notes"] = mat.get("notes", [])
    un.extend(mat.get("notes", []))
    un.extend(cons.get("contract_conflicts", []))
    material = planlib.material_extras(docs)

    scan = {"time_limit_min": cons["time_limit_min"], "budget_cap": cons["budget_cap"],
            "prices": cons["prices"], "booking": cons["booking"], "domains": cons["domains"],
            "n_candidates": len(cons["candidates"]), "notes": cons["notes"],
            "materials": mat.get("metadata", []), "material_notes": mat.get("notes", []),
            "contract_conflicts": cons.get("contract_conflicts", []),
            "candidate_versions": [planlib.normalize_plan(x, case_id=case_id).get("version") or ""
                                   for x in cons["candidates"]]}
    json.dump(scan, open(os.path.join(args.out, "case_scan.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    plan_raw = None
    plan_origin = ""
    skeleton = False
    compare = None
    rows = []
    best_display = None
    revised_changed = False
    revision_unresolved = []

    if args.plan:
        if os.path.exists(args.plan):
            plan_raw = planlib.load_json(args.plan)
            plan_origin = "cli --plan"
            log.append("plan: %s（显式 --plan）" % os.path.basename(args.plan))
        else:
            un.append("--plan 指定的文件不存在：%s；回退到候选/骨架" % args.plan)
    elif os.path.exists(os.path.join(args.work, "plan_draft.json")):
        plan_raw = planlib.load_json(os.path.join(args.work, "plan_draft.json"))
        plan_origin = "work/plan_draft.json"
        log.append("plan: work/plan_draft.json（Agent 草稿）")
    elif cons["candidates"]:
        rows = planlib.rank(case, cons)
        best = rows[0] if rows else None
        best_display = best.get("id") if best else None
        compare = {"candidates": [{"id": r["id"], "version": r.get("version") or "", "ok": r["ok"],
                                   "n_errors": r["n_errors"], "total_min": r["total_min"],
                                   "budget_total": r["budget_total"], "errors": r["errors"],
                                   "warnings": r["warnings"], "stats": r["stats"]} for r in rows],
                   "best": best_display}
        log.append("candidates: %d, best=%s" % (len(rows), best_display))
        if best:
            plan_raw = best["plan"]
            plan_origin = "candidate_rank"
            if not best["ok"]:
                others = [r["plan"] for r in rows[1:]]
                revised, revisions, unresolved, changed = planlib.revise_plan(
                    best["plan"], cons, others=others, material=material)
                revised_changed = changed
                revision_unresolved = unresolved
                if changed:
                    plan_raw = revised
                    plan_origin = "candidate_revised"
                    create_rev = compare.setdefault("revised", {})
                    create_rev.update({"id": revised.get("title"), "version": revised.get("version") or "",
                                       "changed": changed, "unresolved": unresolved,
                                       "revision": revisions})
                    compare["final"] = revised.get("version") or revised.get("title")
                    log.append("revise: %d changes, %d unresolved" % (len(revisions), len(unresolved)))
                else:
                    compare["revised"] = {"id": best["plan"].get("title"),
                                          "version": best["plan"].get("version") or "",
                                          "changed": False, "unresolved": unresolved,
                                          "revision": revisions}
                    compare["final"] = best["plan"].get("version") or best["plan"].get("title")
                if unresolved:
                    log.append("revision unresolved: " + "; ".join(unresolved))
    if plan_raw is None:
        obj = planlib._get(case, "objective", "goal", "研究目标", default="") if isinstance(case, dict) else ""
        plan_raw = {"case_id": case_id, "title": "（待填写）", "objective": obj}
        skeleton = True
        plan_origin = "skeleton"
        un.append("没有候选方案也没有 --plan/work/plan_draft.json：只写了骨架 plan.json；请按 SKILL.md 填完后重跑")
        log.append("plan: skeleton（占位）")

    plan = planlib.normalize_plan(plan_raw, case_id=case_id)
    if plan_origin == "candidate_revised" and not plan.get("based_on"):
        plan["based_on"] = (rows[0]["plan"].get("version") or rows[0]["plan"].get("title")) if rows else ""
    plan_path = os.path.join(args.out, "plan.json")
    json.dump(plan, open(plan_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    rep = planlib.check(plan, cons)
    try:
        rep["suggestions"] = planlib.suggest_fixes(plan, cons, rep)
    except Exception:  # noqa: BLE001
        rep["suggestions"] = []
    check_path = os.path.join(args.out, "plan_check.json")
    json.dump(rep, open(check_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not rep.get("ok"):
        un.append("plan_check FAIL：%d 条硬伤（见 plan_check.json 的 errors）" % len(rep.get("errors", [])))

    md_path = os.path.join(args.out, "plan.md")
    run([os.path.join(HERE, "render_plan.py"), "--plan", plan_path, "--check", check_path, "--out", md_path])

    # 修订版/最终版对照（先算 check，再写 compare）
    if compare is not None:
        if "revised" in compare:
            compare["revised"].update({"ok": rep.get("ok"), "n_errors": len(rep.get("errors", [])),
                                       "total_min": rep.get("stats", {}).get("schedule_total_min"),
                                       "budget_total": rep.get("stats", {}).get("budget_total"),
                                       "errors": rep.get("errors", []), "warnings": rep.get("warnings", []),
                                       "stats": rep.get("stats", {})})
        json.dump(compare, open(os.path.join(args.out, "plan_compare.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        write_compare(os.path.join(args.out, "plan_compare.json"),
                      os.path.join(args.out, "plan_compare.md"), compare)

    st = rep.get("stats", {})
    conflicts = [e for e in rep.get("errors", []) if e.startswith(("V6", "V7", "V8", "BOOKING"))]
    res = {"case_id": case_id,
           "status": "success" if (rep.get("ok") and not skeleton) else "partial",
           "artifacts": {"plan_json": plan_path, "plan_md": md_path, "plan_check": check_path,
                         "case_scan": os.path.join(args.out, "case_scan.json"),
                         "plan_compare": os.path.join(args.out, "plan_compare.json") if compare else None},
           "summary": {"title": plan.get("title"), "version": plan.get("version") or "",
                       "plan_origin": plan_origin, "n_hypotheses": st.get("hypotheses"),
                       "n_controls": st.get("controls"), "n_steps": st.get("steps"),
                       "n_risks": st.get("risks"), "critical_path_min": st.get("schedule_total_min"),
                       "budget_total": st.get("budget_total"), "budget_cap": st.get("budget_cap"),
                       "time_limit_min": cons.get("time_limit_min"),
                       "n_candidates": len(cons["candidates"]), "best_candidate": best_display,
                       "final_candidate": plan.get("version") or plan.get("title"),
                       "n_materials": len(mat.get("metadata", [])),
                       "revision_count": len(plan.get("revision", []))},
           "conflicts": conflicts,
           "suggestions": rep.get("suggestions", []),
           "selfcheck": {"plan_check": "PASS" if rep.get("ok") else "FAIL",
                         "errors": rep.get("errors", []), "warnings": rep.get("warnings", [])},
           "uncertainty": un,
           "change_log": log + (plan.get("change_log") or []),
           "plan_origin": plan_origin,
           "version": plan.get("version") or "",
           "based_on": plan.get("based_on") or "",
           "revision": plan.get("revision", []),
           "revision_unresolved": revision_unresolved,
           "sources": ([{"kind": "input", "path": os.path.basename(case_path), "sha256": sha256_file(case_path)}]
                       if case_path and os.path.isfile(case_path) else [])
                      + [{"kind": "input", "path": x.get("path"), "sha256": x.get("sha256")}
                         for x in mat.get("metadata", [])]
                      + script_sources()
                      + [{"kind": "plan_source", "ref": s.get("ref"), "locator": s.get("locator")}
                         for s in plan.get("sources", [])],
           "contracts": {"time_limit_min": cons.get("time_limit_min"), "budget_cap": cons.get("budget_cap"),
                         "currency": cons.get("currency"), "prices": cons.get("prices"),
                         "booking": cons.get("booking"), "domains": cons.get("domains"),
                         "files": cons.get("contract_files", [])},
           "missing_required_files": []}
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if isinstance(oc, dict):
        contract_truth(res, oc, plan_path, md_path)
        res["required_files"] = oc.get("required_files") or []

    paths = {"plan.json": plan_path, "plan.md": md_path, "plan_check.json": check_path,
             "case_scan.json": os.path.join(args.out, "case_scan.json"),
             "plan_compare.json": os.path.join(args.out, "plan_compare.json") if compare else None,
             "result.json": os.path.join(args.out, "result.json")}
    result_path = paths["result.json"]
    json.dump(res, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # required_files: 非默认名强制从真实产物刷新；缺了就列缺项并降 partial
    copied, missing = ensure_required(args.out, oc or {}, paths)
    res["missing_required_files"] = missing
    if missing:
        res["status"] = "partial"
        res["uncertainty"].append("missing required_files: " + ", ".join(missing))
    # 状态已定后再合并草稿 uncertainty/notes；绝不反向改 status
    merge_plan_uncertainty(res, plan)
    json.dump(res, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 自定义 result 复制件必须在最终 result.json 落盘后再刷新一次
    for _ in range(2):
        rmissing = refresh_result_copies(args.out, oc or {}, paths, result_path)
        if not rmissing:
            break
        for name in rmissing:
            if name not in res["missing_required_files"]:
                res["missing_required_files"].append(name)
        res["status"] = "partial"
        res["uncertainty"].append("missing custom result copies: " + ", ".join(rmissing))
        json.dump(res, open(result_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("run: status=%s | origin=%s | candidates=%d best=%s | errors=%d warnings=%d -> %s"
          % (res["status"], plan_origin, len(cons["candidates"]), best_display,
             len(rep.get("errors", [])), len(rep.get("warnings", [])), args.out))
    sys.exit(0 if res["status"] == "success" else 6)


if __name__ == "__main__":
    main()
