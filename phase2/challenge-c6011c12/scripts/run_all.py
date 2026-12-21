#!/usr/bin/env python3
"""run_all.py — 一条命令跑完系列图风格统一：case_brief → style → build_series（restyle/author + PNG 预览）→ check_series → result.json。

用法:
  python scripts/run_all.py --input /input --out /app/output --work /app/work \
      [--spec /app/work/figures_spec.json] [--palette "#0072B2,#E69F00"] [--fonts "Arial,Helvetica"] \
      [--canvas 1200x800] [--no-png]

说明：figures_spec.json 是唯一需要"读题后判断"的输入（图稿清单、每个图的节点/标签/边/方向、已有 SVG 路径）。
首次运行会生成草稿；Agent 按 task.md 校正后再跑一遍即可。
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
        sys.stderr.write(err[-1500:])
    return p.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--spec", default="")
    ap.add_argument("--palette", default="")
    ap.add_argument("--fonts", default="")
    ap.add_argument("--canvas", default="1200x800")
    ap.add_argument("--no-png", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    brief_path = os.path.join(args.work, "case_brief.json")
    spec_path = args.spec or os.path.join(args.work, "figures_spec.json")
    log = []

    c = run([os.path.join(HERE, "case_brief.py"), "--input", args.input, "--out", brief_path, "--spec", spec_path])
    log.append("case_brief rc=%d" % c)
    if c != 0:
        print("STOP: case_brief failed")
        sys.exit(3)

    c = run([os.path.join(HERE, "style.py"), "--brief", brief_path, "--out", os.path.join(args.out, "style.json"),
             "--canvas", args.canvas] + (["--palette", args.palette] if args.palette else []) +
            (["--fonts", args.fonts] if args.fonts else []))
    log.append("style rc=%d" % c)
    if c != 0:
        sys.exit(4)

    c = run([os.path.join(HERE, "build_series.py"), "--spec", spec_path, "--style", os.path.join(args.out, "style.json"),
             "--out", args.out, "--brief", brief_path] + (["--no-png"] if args.no_png else []))
    log.append("build_series rc=%d" % c)
    if c != 0:
        sys.exit(5)

    c = run([os.path.join(HERE, "check_series.py"), "--out", args.out, "--spec", spec_path, "--brief", brief_path])
    log.append("check_series rc=%d" % c)

    brief = json.load(open(brief_path, encoding="utf-8-sig"))
    build = json.load(open(os.path.join(args.out, "series_build.json"), encoding="utf-8-sig"))
    amap = json.load(open(os.path.join(args.out, "asset_map.json"), encoding="utf-8-sig"))
    rep = json.load(open(os.path.join(args.out, "series_report.json"), encoding="utf-8-sig"))

    figs = build.get("figures", [])
    res = {"case_id": brief.get("case_id"),
           "status": "success" if c == 0 else "partial",
           "artifacts": {"style": os.path.join(args.out, "style.json"),
                         "style_md": os.path.join(args.out, "style.md"),
                         "asset_map": os.path.join(args.out, "asset_map.json"),
                         "figures": [{"id": m["id"], "svg": m.get("svg"), "png": m.get("png"), "mode": m.get("mode")}
                                     for m in figs],
                         "series_report": os.path.join(args.out, "series_report.json")},
           "figures": [{"id": m["id"], "mode": m["mode"], "n_nodes": m.get("n_nodes"),
                        "required_labels": m.get("required_labels"),
                        "png_ok": m.get("png_ok"), "changes": m.get("changes")} for m in figs],
           "objects": {k: v.get("figures") for k, v in amap.get("objects", {}).items()},
           "selfcheck": {"check_series": "PASS" if rep.get("ok") else "FAIL",
                         "errors": rep.get("errors", []), "warnings": rep.get("warnings", [])},
           "uncertainty": [], "change_log": log}
    if brief.get("missing"):
        res["uncertainty"].extend(brief["missing"])
    n_png_bad = sum(1 for m in figs if m.get("png_ok") is False)
    if n_png_bad:
        res["uncertainty"].append("%d/%d PNG previews were not rendered (no Pillow/rasterizer): see series_build.json png_note" % (n_png_bad, len(figs)))
    if amap.get("unmapped_assets"):
        res["uncertainty"].append("assets not mapped to any figure: %s" % amap["unmapped_assets"])
    if brief.get("output_contract"):
        res["output_contract"] = brief["output_contract"]
        if isinstance(brief["output_contract"], dict):
            for k, v in brief["output_contract"].items():
                res.setdefault(k, v)
    sl_write = os.path.join(args.out, "result.json")
    json.dump(res, open(sl_write, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("run_all: status=%s figures=%d -> %s" % (res["status"], len(figs), sl_write))
    sys.exit(0 if res["status"] == "success" else 6)


if __name__ == "__main__":
    main()
