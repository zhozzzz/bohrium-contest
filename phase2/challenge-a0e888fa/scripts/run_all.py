#!/usr/bin/env python3
"""run_all.py — 一条命令跑完清洗链：clean.py → verify_clean.py → 整理产物到 out → result.json。

用法:
  python scripts/run_all.py --data /input/raw.csv --out /app/output --work /app/work \
      [--rules /app/work/rules.json] [--key 样品编号,采样日期] [--case /input/case.json]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MOVE = ["cleaned.csv", "cleaning_log.json", "row_changes.csv", "dq_report.json", "dq_report.md", "manifest.json"]


def run(cmd):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable] + cmd, capture_output=True, env=env)
    out = (p.stdout or b"").decode("utf-8", "replace")
    err = (p.stderr or b"").decode("utf-8", "replace")
    sys.stdout.write(out)
    if p.returncode != 0:
        sys.stderr.write(err[-2000:])
    return p.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--rules", default="")
    ap.add_argument("--key", default="")
    ap.add_argument("--case", default="")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    log = []

    c = run([os.path.join(HERE, "clean.py"), "--data", args.data, "--out", args.work] +
            (["--rules", args.rules] if args.rules else []) + (["--key", args.key] if args.key else []))
    log.append("clean rc=%d" % c)
    if c != 0:
        print("STOP: clean failed")
        sys.exit(4)

    for f in MOVE:
        src = os.path.join(args.work, f)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(args.out, f))

    c2 = run([os.path.join(HERE, "verify_clean.py"), "--data", args.data, "--out", args.work,
              "--outfile", os.path.join(args.out, "clean_check.json")])
    log.append("verify_clean rc=%d" % c2)

    chk = {}
    if os.path.exists(os.path.join(args.out, "clean_check.json")):
        chk = json.load(open(os.path.join(args.out, "clean_check.json"), encoding="utf-8"))
    rep = json.load(open(os.path.join(args.out, "dq_report.json"), encoding="utf-8"))

    res = {"case_id": None,
           "status": "success" if (c == 0 and c2 == 0) else "partial",
           "artifacts": {"cleaned_csv": os.path.join(args.out, "cleaned.csv"),
                         "dq_report_md": os.path.join(args.out, "dq_report.md"),
                         "dq_report_json": os.path.join(args.out, "dq_report.json"),
                         "cleaning_log": os.path.join(args.out, "cleaning_log.json"),
                         "row_changes": os.path.join(args.out, "row_changes.csv"),
                         "manifest": os.path.join(args.out, "manifest.json"),
                         "clean_check": os.path.join(args.out, "clean_check.json")},
           "rows": rep.get("rows"),
           "action_counts": rep.get("action_counts"),
           "selfcheck": {"clean_check": "PASS" if chk.get("ok") else "FAIL",
                         "errors": chk.get("errors", []), "warnings": chk.get("warnings", [])},
           "uncertainty": [],
           "change_log": log}
    if rep.get("residual_issues"):
        res["uncertainty"].append("%d residual unit issues flagged (see dq_report.json residual_issues)" % len(rep["residual_issues"]))
    res["uncertainty"].append("limits and dedup_key come from rules; confirm they match the data's physical/business definition")
    res["uncertainty"].append("outliers are flagged, not removed; sensitivity analysis (drop vs keep) left to the analyst")
    if c2 != 0:
        res["uncertainty"].append("verify_clean reported errors; see clean_check.json")
    if args.case and os.path.exists(args.case):
        try:
            cj = json.load(open(args.case, encoding="utf-8-sig"))
            res["case_id"] = cj.get("case_id") or cj.get("id")
            oc = cj.get("output_contract")
            if isinstance(oc, dict):
                res["output_contract"] = oc
                for k, v in oc.items():
                    if k not in res:
                        res[k] = v
        except Exception as e:  # noqa: BLE001
            res["uncertainty"].append("case.json parse failed: %s" % e)
    json.dump(res, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("run_all: status=%s -> %s" % (res["status"], os.path.join(args.out, "result.json")))
    sys.exit(0 if res["status"] == "success" else 6)


if __name__ == "__main__":
    main()
