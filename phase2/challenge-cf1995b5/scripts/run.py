#!/usr/bin/env python3
"""run.py — 一条命令：读 case →（有候选方案就比较排序 / 否则用你写的 plan.json）→ 复核 → 渲染 → result.json。

用法:
  python scripts/run.py                       # 默认 --input /input --out /app/output --work /app/work
  python scripts/run.py --input /input --out /app/output --work /app/work
  python scripts/run.py --plan /app/work/plan.json     # 指定你写的方案（缺省取 <work>/plan.json）
产物（<out>）: plan.json（最终采用的方案）、plan_check.json、plan.md、plan_compare.json/.md（有候选时）、
              case_scan.json（从 case 里认出的约束）、result.json
"""
import argparse
import glob
import json
import os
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

    cons = planlib.extract_constraints(case)
    json.dump({"time_limit_min": cons["time_limit_min"], "budget_cap": cons["budget_cap"],
               "prices": cons["prices"], "booking": cons["booking"], "domains": cons["domains"],
               "n_candidates": len(cons["candidates"]), "notes": cons["notes"]},
              open(os.path.join(args.out, "case_scan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    compare = None
    plan_raw = None
    skeleton = False
    if args.plan and os.path.exists(args.plan):
        plan_raw = planlib.load_json(args.plan)
        log.append("plan: %s（手写）" % os.path.basename(args.plan))
    elif os.path.exists(os.path.join(args.work, "plan.json")):
        plan_raw = planlib.load_json(os.path.join(args.work, "plan.json"))
        log.append("plan: work/plan.json（手写）")
    elif cons["candidates"]:
        rows = planlib.rank(case, cons)
        compare = {"candidates": [{"id": r["id"], "ok": r["ok"], "n_errors": r["n_errors"],
                                   "total_min": r["total_min"], "budget_total": r["budget_total"],
                                   "errors": r["errors"], "warnings": r["warnings"], "stats": r["stats"]}
                                  for r in rows], "best": rows[0]["id"] if rows else None}
        json.dump(compare, open(os.path.join(args.out, "plan_compare.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        md = ["# 候选方案比较（共 %d 个）" % len(rows), "",
              "| 排名 | 方案 | 可行 | 硬伤数 | 关键路径(min) | 预算合计 | 主要问题 |",
              "|---|---|---|---|---|---|---|"]
        for i, r in enumerate(rows, 1):
            md.append("| %d | %s | %s | %d | %s | %s | %s |" % (
                i, r["id"], "✅" if r["ok"] else "❌", r["n_errors"], r["total_min"], r["budget_total"],
                "; ".join(r["errors"][:3]).replace("|", "/") or "—"))
        md += ["", "**推荐**：%s（先可行，再比预算/时长）。" % (rows[0]["id"] if rows else "—"), ""]
        open(os.path.join(args.out, "plan_compare.md"), "w", encoding="utf-8", newline="\n").write("\n".join(md) + "\n")
        plan_raw = rows[0]["plan"] if rows else None
        log.append("candidates: %d, best=%s" % (len(rows), rows[0]["id"] if rows else None))
    if plan_raw is None:
        # 没有候选也没有手写 plan：写骨架并如实标 partial
        obj = planlib._get(case, "objective", "goal", "研究目标", default="") if isinstance(case, dict) else ""
        plan_raw = {"case_id": case_id, "title": "（待填写）", "objective": obj}
        skeleton = True
        un.append("没有候选方案也没有 work/plan.json：只写了骨架 plan.json；请按 SKILL.md 的 schema 填完后重跑")
        log.append("plan: skeleton（占位）")

    plan = planlib.normalize_plan(plan_raw, case_id=case_id)
    plan_path = os.path.join(args.out, "plan.json")
    json.dump(plan, open(plan_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    check_path = os.path.join(args.out, "plan_check.json")
    rc = run([os.path.join(HERE, "check_plan.py"), "--plan", plan_path, "--out", check_path] +
             (["--case", case_path] if case_path else []))
    rep = json.load(open(check_path, encoding="utf-8"))
    try:
        rep["suggestions"] = planlib.suggest_fixes(plan, cons, rep)
    except Exception:  # noqa: BLE001
        rep["suggestions"] = []
    json.dump(rep, open(check_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not rep.get("ok"):
        un.append("plan_check FAIL：%d 条硬伤（见 plan_check.json 的 errors）" % len(rep.get("errors", [])))

    md_path = os.path.join(args.out, "plan.md")
    run([os.path.join(HERE, "render_plan.py"), "--plan", plan_path, "--check", check_path, "--out", md_path])

    st = rep.get("stats", {})
    conflicts = [e for e in rep.get("errors", []) if e.startswith(("V6", "V7", "V8"))]
    res = {"case_id": case_id,
           "status": "success" if (rep.get("ok") and not skeleton) else "partial",
           "artifacts": {"plan_json": plan_path, "plan_md": md_path, "plan_check": check_path,
                         "case_scan": os.path.join(args.out, "case_scan.json"),
                         "plan_compare": os.path.join(args.out, "plan_compare.json") if compare else None},
           "summary": {"title": plan.get("title"), "n_hypotheses": st.get("hypotheses"), "n_controls": st.get("controls"),
                       "n_steps": st.get("steps"), "n_risks": st.get("risks"),
                       "critical_path_min": st.get("schedule_total_min"), "budget_total": st.get("budget_total"),
                       "budget_cap": st.get("budget_cap"), "time_limit_min": cons.get("time_limit_min"),
                       "n_candidates": len(cons["candidates"]), "best_candidate": (compare or {}).get("best")},
           "conflicts": conflicts,
           "suggestions": rep.get("suggestions", []),
           "selfcheck": {"plan_check": "PASS" if rep.get("ok") else "FAIL",
                         "errors": rep.get("errors", []), "warnings": rep.get("warnings", [])},
           "uncertainty": un,
           "change_log": log}
    if isinstance(case, dict) and isinstance(case.get("output_contract"), dict):
        for k, v in case["output_contract"].items():
            res.setdefault(k, v)
    json.dump(res, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("run: status=%s | candidates=%d best=%s | errors=%d warnings=%d -> %s"
          % (res["status"], len(cons["candidates"]), (compare or {}).get("best"),
             len(rep.get("errors", [])), len(rep.get("warnings", [])), args.out))
    sys.exit(0 if res["status"] == "success" else 6)


if __name__ == "__main__":
    main()
