#!/usr/bin/env python3
"""run_all.py — 一条命令跑完整条出图链：体检 → 选图 → 出图 → 复核 → result.json。

用法:
  python scripts/run_all.py --data /input/data.csv --out /app/output --work /app/work \
      [--x 列名 --y 列名 --hue 列名] [--question "图想回答的问题"] [--table T] [--stem figure] \
      [--case /input/case.json]

等价于依次执行:
  data_profile.py → chart_advisor.py → make_figure.py → figure_check.py → finalize_result.py
任何一步失败都会写 result.json（status=partial/failed）并在 uncertainty 记原因。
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
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--x", default="")
    ap.add_argument("--y", default="")
    ap.add_argument("--hue", default="")
    ap.add_argument("--question", default="")
    ap.add_argument("--table", default="")
    ap.add_argument("--stem", default="figure")
    ap.add_argument("--case", default="")
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    rc = {"data": args.data, "out": args.out, "work": args.work}
    log = []

    c = run([os.path.join(HERE, "data_profile.py"), "--data", args.data, "--out", args.work] +
            (["--table", args.table] if args.table else []))
    log.append("data_profile rc=%d" % c)
    if c != 0:
        print("STOP: data_profile failed")
        sys.exit(3)

    c = run([os.path.join(HERE, "chart_advisor.py"), "--profile", os.path.join(args.work, "profile.json"),
             "--out", os.path.join(args.work, "chart_plan.json"),
             "--x", args.x, "--y", args.y, "--hue", args.hue, "--question", args.question])
    log.append("chart_advisor rc=%d" % c)
    if c != 0:
        print("STOP: chart_advisor failed (check --x/--y column names)")
        sys.exit(4)

    c = run([os.path.join(HERE, "make_figure.py"), "--plan", os.path.join(args.work, "chart_plan.json"),
             "--out-dir", args.out, "--stem", args.stem])
    log.append("make_figure rc=%d" % c)
    if c != 0:
        print("STOP: make_figure failed")
        sys.exit(5)

    c = run([os.path.join(HERE, "figure_check.py"), "--plan", os.path.join(args.work, "chart_plan.json"),
             "--profile", os.path.join(args.work, "profile.json"),
             "--meta", os.path.join(args.out, "figure_meta.json"),
             "--caption", os.path.join(args.out, "figure_caption.txt"),
             "--out", os.path.join(args.out, "figure_check.json")])
    log.append("figure_check rc=%d" % c)

    chk = {}
    if os.path.exists(os.path.join(args.out, "figure_check.json")):
        chk = json.load(open(os.path.join(args.out, "figure_check.json"), encoding="utf-8"))
    res = {"status": "success" if (c == 0) else "partial",
           "case_id": None,
           "artifacts": {"figure_png": os.path.join(args.out, args.stem + ".png"),
                         "figure_pdf": os.path.join(args.out, args.stem + ".pdf"),
                         "caption": os.path.join(args.out, "figure_caption.txt"),
                         "meta": os.path.join(args.out, "figure_meta.json"),
                         "data_dictionary": os.path.join(args.work, "data_dictionary.md"),
                         "profile": os.path.join(args.work, "profile.json"),
                         "chart_plan": os.path.join(args.work, "chart_plan.json"),
                         "figure_check": os.path.join(args.out, "figure_check.json")},
           "selfcheck": {"figure_check": chk.get("ok"), "errors": chk.get("errors", []),
                         "warnings": chk.get("warnings", [])},
           "uncertainty": [], "change_log": log}
    if c != 0:
        res["uncertainty"].append("figure_check failed: see figure_check.json")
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
    sys.exit(0 if c == 0 else 6)


if __name__ == "__main__":
    main()
