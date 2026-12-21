#!/usr/bin/env python3
"""run_all.py — 一条命令跑完：数据审计/描述统计/假设/检验/效应量/CI → 报告 → 独立复核 → result.json。

用法:
  python scripts/run_all.py --data /input/data.csv --group 处理组 --value 细胞活力(%) \
      --out /app/output --work /app/work [--pair 受试者ID] [--alpha 0.05] \
      [--question "..."] [--table T] [--case /input/case.json]
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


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
    ap.add_argument("--group", required=True)
    ap.add_argument("--value", required=True)
    ap.add_argument("--pair", default="")
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--question", default="")
    ap.add_argument("--table", default="")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--case", default="")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    log = []

    c = run([os.path.join(HERE, "analysis.py"), "--data", args.data, "--group", args.group,
             "--value", args.value, "--out", args.out, "--alpha", str(args.alpha),
             "--question", args.question] +
            (["--pair", args.pair] if args.pair else []) + (["--table", args.table] if args.table else []))
    log.append("analysis rc=%d" % c)
    if c != 0:
        print("STOP: analysis failed")
        sys.exit(4)

    c2 = run([os.path.join(HERE, "stat_check.py"), "--data", args.data,
              "--result", os.path.join(args.out, "stats_result.json"),
              "--report", os.path.join(args.out, "stats_report.md"),
              "--out", os.path.join(args.out, "stat_check.json")] +
             (["--table", args.table] if args.table else []))
    log.append("stat_check rc=%d" % c2)

    chk = {}
    if os.path.exists(os.path.join(args.out, "stat_check.json")):
        chk = json.load(open(os.path.join(args.out, "stat_check.json"), encoding="utf-8"))
    sres = json.load(open(os.path.join(args.out, "stats_result.json"), encoding="utf-8"))
    res = {"case_id": None,
           "status": "success" if (c == 0 and c2 == 0) else "partial",
           "artifacts": {"stats_result": os.path.join(args.out, "stats_result.json"),
                         "stats_report": os.path.join(args.out, "stats_report.md"),
                         "stat_check": os.path.join(args.out, "stat_check.json")},
           "summary": sres.get("summary"),
           "test": sres.get("test", {}).get("test"),
           "p": sres.get("test", {}).get("p"),
           "effect_size": sres.get("effect_size"),
           "selfcheck": {"stat_check": "PASS" if chk.get("ok") else "FAIL",
                         "errors": chk.get("errors", []), "warnings": chk.get("warnings", [])},
           "uncertainty": list(sres.get("caveats", [])),
           "change_log": log}
    if c2 != 0:
        res["uncertainty"].append("stat_check failed: see stat_check.json")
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
    json.dump(res, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("run_all: status=%s -> %s" % (res["status"], os.path.join(args.out, "result.json")))
    sys.exit(0 if res["status"] == "success" else 6)


if __name__ == "__main__":
    main()
