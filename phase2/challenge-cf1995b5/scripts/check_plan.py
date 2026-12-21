#!/usr/bin/env python3
"""check_plan.py — 复核一份 plan.json（V1–V12）。

用法: python scripts/check_plan.py --plan plan.json [--case case.json] --out check.json
退出码 0 = PASS；5 = FAIL（errors 非空）。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import planlib  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--case", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = planlib.normalize_plan(planlib.load_json(args.plan))
    cons = {}
    if args.case and os.path.exists(args.case):
        case = planlib.load_json(args.case)
        cons = planlib.extract_constraints(case)
    rep = planlib.check(plan, cons)
    json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    st = rep["stats"]
    print("check_plan: %s | errors=%d warnings=%d | steps=%s total_min=%s budget=%s/%s"
          % ("PASS" if rep["ok"] else "FAIL", len(rep["errors"]), len(rep["warnings"]),
             st.get("steps"), st.get("schedule_total_min"), st.get("budget_total"), st.get("budget_cap")))
    for e in rep["errors"][:20]:
        print("  E -", e)
    for w in rep["warnings"][:10]:
        print("  W -", w)
    sys.exit(0 if rep["ok"] else 5)


if __name__ == "__main__":
    main()
