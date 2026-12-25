#!/usr/bin/env python3
"""run_all.py — v2_candidate：系列图风格统一一条命令。

在 75.75 版的基础上只做两处低风险增强：
  1) 契约真值：output_contract 原样保留；顶层不抄说明串；required_files 真实检查/复制；
     顶层按真实产物填 figures/asset_map/preview/style/series_report/count_check；must_keep 结构化；
     sources 记录输入/输出/脚本路径+sha256；未知契约键 null+notes。
  2) 素材数量核对：check_series.py 产出 count_check；数量不足记 warning/uncertainty，
     不阻断出图、不改 status（除非 S1-S10 error / required_files 缺失）。

用法:
  python scripts/run_all.py --input /input --out /app/output --work /app/work \
      [--spec /app/work/figures_spec.json] [--palette "#0072B2,#E69F00"] [--fonts "Arial,Helvetica"] \
      [--canvas 1200x800] [--no-png]
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_NAMES = ["case_brief.py", "style.py", "glyphs.py", "build_series.py", "svg_preview.py",
                "check_series.py", "run_all.py", "serieslib.py"]


def sha256_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def _load_json(p, default=None):
    try:
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def _norm_key(v):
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


def _rel(p, out):
    if not p:
        return None
    try:
        if os.path.isabs(p) and os.path.commonpath([os.path.abspath(p), os.path.abspath(out)]) == os.path.abspath(out):
            return os.path.relpath(p, out).replace("\\", "/")
    except Exception:  # noqa: BLE001
        pass
    return p.replace("\\", "/")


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


def _resolve_asset(p, case_dir):
    if not p:
        return None
    if os.path.isabs(p):
        return p
    for base in (case_dir, os.path.join(case_dir, "assets"), "."):
        q = os.path.join(base, p)
        if os.path.isfile(q):
            return os.path.abspath(q)
    return os.path.abspath(os.path.join(case_dir, p))


def _source_for_required(rel, out, brief, spec_path):
    bn = os.path.basename(rel).lower()
    ext = os.path.splitext(bn)[1].lower()
    defaults = {
        "style.json": os.path.join(out, "style.json"),
        "style.md": os.path.join(out, "style.md"),
        "asset_map.json": os.path.join(out, "asset_map.json"),
        "series_build.json": os.path.join(out, "series_build.json"),
        "series_report.json": os.path.join(out, "series_report.json"),
        "result.json": os.path.join(out, "result.json"),
    }
    if bn in defaults and os.path.isfile(defaults[bn]):
        return defaults[bn]
    # 图稿文件：按 id/文件名匹配 out/figures
    for f in brief.get("figures", []) or []:
        fid = str(f.get("id"))
        if bn in (("%s.svg" % fid).lower(), ("%s.png" % fid).lower()):
            cand = os.path.join(out, "figures", "%s.%s" % (fid, ext.lstrip(".")))
            if os.path.isfile(cand):
                return cand
    if ext in (".svg", ".png"):
        cand = os.path.join(out, "figures", bn)
        if os.path.isfile(cand):
            return cand
    if ext == ".json":
        if "style" in bn:
            return os.path.join(out, "style.json")
        if "asset" in bn or "map" in bn:
            return os.path.join(out, "asset_map.json")
        if "build" in bn:
            return os.path.join(out, "series_build.json")
        if "report" in bn or "check" in bn:
            return os.path.join(out, "series_report.json")
        if "result" in bn:
            return os.path.join(out, "result.json")
        if "spec" in bn:
            return spec_path
    if ext == ".md" and "style" in bn:
        return os.path.join(out, "style.md")
    return None


def _required_plan(out, oc, brief, spec_path):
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
        if os.path.basename(rel).lower() == "result.json":
            present.append(rel)
            continue
        src = _source_for_required(rel, out, brief, spec_path)
        if src and os.path.isfile(src):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(src, target)
            present.append(rel)
            copied.append({"required": rel, "from": os.path.abspath(src)})
        else:
            missing.append(rel)
    return present, missing, copied


def _sources(brief, args, out, brief_path, spec_path):
    case_dir = brief.get("case_dir") or (os.path.dirname(os.path.abspath(args.input))
                                         if os.path.abspath(args.input).endswith(".json") else os.path.abspath(args.input))
    case_path = os.path.join(case_dir, "case.json")
    task_path = os.path.join(case_dir, "task.md")
    src = {}
    for key, p in (("case", case_path), ("task", task_path), ("case_brief", brief_path),
                   ("figures_spec", spec_path), ("style", os.path.join(out, "style.json")),
                   ("asset_map", os.path.join(out, "asset_map.json")),
                   ("series_build", os.path.join(out, "series_build.json")),
                   ("series_report", os.path.join(out, "series_report.json"))):
        if p and os.path.isfile(p):
            src[key] = {"path": os.path.abspath(p), "sha256": sha256_file(p)}
    # 输入图稿
    figs = []
    for f in brief.get("figures", []) or []:
        p = f.get("svg")
        rec = {"id": f.get("id"), "mode": f.get("mode")}
        if p and os.path.isfile(p):
            rec.update({"path": os.path.abspath(p), "sha256": sha256_file(p)})
        elif p:
            rec.update({"path": p, "sha256": None, "missing": True})
        figs.append(rec)
    src["input_figures"] = figs
    # 输入素材
    assets = []
    for a in brief.get("assets", []) or []:
        p = _resolve_asset(a.get("path"), case_dir)
        rec = {"id": a.get("id"), "object": a.get("object"), "required_count": a.get("count")}
        if p and os.path.isfile(p):
            rec.update({"path": p, "sha256": sha256_file(p)})
        elif p:
            rec.update({"path": p, "sha256": None, "missing": True})
        assets.append(rec)
    src["input_assets"] = assets
    # 输出图稿
    out_figs = []
    for m in _load_json(os.path.join(out, "series_build.json"), {}).get("figures", []) or []:
        rec = {"id": m.get("id")}
        for k in ("svg", "png"):
            p = m.get(k)
            if p and os.path.isfile(p):
                rec[k] = {"path": os.path.abspath(p), "sha256": sha256_file(p)}
            elif p:
                rec[k] = {"path": p, "sha256": None, "missing": True}
        out_figs.append(rec)
    src["output_figures"] = out_figs
    src["scripts"] = [{"name": n, "path": os.path.join(HERE, n),
                       "sha256": sha256_file(os.path.join(HERE, n))}
                      for n in SCRIPT_NAMES if os.path.isfile(os.path.join(HERE, n))]
    return src


def _must_keep(figs, style, amap, rep, count_check, present, missing, out):
    errors = rep.get("errors", []) or []
    s6 = [e for e in errors if str(e).startswith("S6")]
    s7 = [e for e in errors if str(e).startswith("S7")]
    restyle = [f for f in figs if f.get("mode") == "restyle"]
    must = {
        "figure_count": len(figs),
        "figures": [{"id": m.get("id"), "mode": m.get("mode"), "n_nodes": m.get("n_nodes"),
                     "required_labels": m.get("required_labels"), "png_ok": m.get("png_ok"),
                     "svg": _rel(m.get("svg"), out), "png": _rel(m.get("png"), out)} for m in figs],
        "required_labels_preserved": len(s6) == 0,
        "restyle_text_unchanged": len(s7) == 0 and len(restyle) >= 0,
        "author_node_counts_match": not any("node count" in str(e) or "node glyphs" in str(e) for e in s6),
        "check_series_ok": bool(rep.get("ok")),
        "count_check_ok": bool((count_check or {}).get("ok", True)),
        "count_shortfalls": len((count_check or {}).get("shortfalls", []) or []),
        "assets_total": len(amap.get("assets", []) or []),
        "assets_mapped": sum(1 for a in amap.get("assets", []) or [] if a.get("mapped")),
        "unmapped_assets": amap.get("unmapped_assets", []),
        "png_ok": sum(1 for m in figs if m.get("png_ok")),
        "style": {"font_family": style.get("font_family"), "palette": style.get("palette"),
                  "stroke_ladder": style.get("stroke_ladder")},
        "required_files_ok": len(missing) == 0,
        "required_files": present,
        "missing_required_files": missing,
    }
    return must


def uniq(items):
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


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

    brief = _load_json(brief_path, {})
    build = _load_json(os.path.join(args.out, "series_build.json"), {})
    amap = _load_json(os.path.join(args.out, "asset_map.json"), {})
    rep = _load_json(os.path.join(args.out, "series_report.json"), {})
    style = _load_json(os.path.join(args.out, "style.json"), {})
    count_check = rep.get("count_check") or {"ok": True, "assets": [], "shortfalls": []}
    figs = build.get("figures", []) or []
    oc = brief.get("output_contract") if isinstance(brief, dict) else None
    present, missing, copied = _required_plan(args.out, oc, brief, spec_path)

    # 真实顶层产物字段（不把 output_contract 的说明串抄上来）
    fig_public = []
    for m in figs:
        fig_public.append({
            "id": m.get("id"), "mode": m.get("mode"), "n_nodes": m.get("n_nodes"),
            "required_labels": m.get("required_labels"), "png_ok": m.get("png_ok"),
            "changes": m.get("changes"), "svg": _rel(m.get("svg"), args.out), "png": _rel(m.get("png"), args.out),
        })
    preview = [x["png"] for x in fig_public if x.get("png") and os.path.isfile(os.path.join(args.out, x["png"]))]
    res = {
        "case_id": brief.get("case_id"),
        "status": "success" if (c == 0 and not missing) else "partial",
        "artifacts": {"style": os.path.join(args.out, "style.json"),
                      "style_md": os.path.join(args.out, "style.md"),
                      "asset_map": os.path.join(args.out, "asset_map.json"),
                      "figures": [{"id": m["id"], "svg": m.get("svg"), "png": m.get("png"), "mode": m.get("mode")}
                                  for m in figs],
                      "series_report": os.path.join(args.out, "series_report.json")},
        "figures": fig_public,
        "objects": {k: v.get("figures") for k, v in amap.get("objects", {}).items()},
        "style": "style.json",
        "asset_map": "asset_map.json",
        "preview": preview,
        "series_report": "series_report.json",
        "count_check": count_check,
        "selfcheck": {"check_series": "PASS" if rep.get("ok") else "FAIL",
                      "errors": rep.get("errors", []), "warnings": rep.get("warnings", []),
                      "count_check_ok": bool((count_check or {}).get("ok", True)),
                      "required_files_ok": not missing},
        "uncertainty": [],
        "change_log": log,
    }
    if brief.get("missing"):
        res["uncertainty"].extend(brief["missing"])
    n_png_bad = sum(1 for m in figs if m.get("png_ok") is False)
    if n_png_bad:
        res["uncertainty"].append("%d/%d PNG previews were not rendered (no Pillow/rasterizer): see series_build.json png_note" % (n_png_bad, len(figs)))
    if amap.get("unmapped_assets"):
        res["uncertainty"].append("assets not mapped to any figure: %s" % amap["unmapped_assets"])
    for s in (count_check.get("shortfalls", []) or []):
        res["uncertainty"].append("asset_count_shortfall: %s (%s) %s" % (s.get("id"), s.get("glyph"), s.get("message")))
    if missing:
        res["uncertainty"].append("required_files missing: %s" % missing)
    if copied:
        log.append("required_files copied: %s" % json.dumps([c["required"] for c in copied], ensure_ascii=False))
    if missing:
        log.append("required_files missing: %s" % json.dumps(missing, ensure_ascii=False))
    if not count_check.get("ok", True):
        log.append("count_check shortfalls=%d" % len(count_check.get("shortfalls", []) or []))

    must_keep = _must_keep(figs, style, amap, rep, count_check, present, missing, args.out)
    res["must_keep"] = must_keep
    res["required_files"] = present
    res["missing_required_files"] = missing
    res["sources"] = _sources(brief, args, args.out, brief_path, spec_path)
    res["output_contract"] = oc
    res["output_contract_notes"] = {}

    # 契约键：只填真实值；未知/无法映射 → null + note；deck 映射到真实 figures 列表
    for k in (oc or {}).keys():
        if k in res:
            continue
        nk = _norm_key(k)
        if nk == "requiredfiles":
            res[k] = present
            continue
        if nk == "mustkeep":
            res[k] = must_keep
            continue
        if nk == "deck":
            res[k] = res["figures"]
            res["output_contract_notes"][k] = "c601 无独立 deck 文件；顶层 deck 映射为真实 figures 列表"
            continue
        if nk in ("figures",):
            res[k] = res["figures"]
            continue
        if nk in ("assetmap",):
            res[k] = res["asset_map"]
            continue
        if nk in ("preview", "previews"):
            res[k] = res["preview"]
            continue
        if nk in ("style",):
            res[k] = res["style"]
            continue
        if nk in ("seriesreport", "report"):
            res[k] = res["series_report"]
            continue
        if nk in ("countcheck",):
            res[k] = res["count_check"]
            continue
        if nk in ("result", "resultjson", "resultfile"):
            res[k] = "result.json"
            continue
        res[k] = None
        res["output_contract_notes"][k] = "未识别的 output_contract 键；原说明保留在 output_contract.%s，顶层为 null" % k

    res.setdefault("required_files", present)
    res.setdefault("must_keep", must_keep)
    if "output_contract_notes" in res and not res["output_contract_notes"]:
        res["output_contract_notes"] = {}

    sl_write = os.path.join(args.out, "result.json")
    with open(sl_write, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("run_all: status=%s figures=%d count_check=%s required=%d missing=%d -> %s" % (
        res["status"], len(figs), "PASS" if count_check.get("ok", True) else "WARN",
        len(present), len(missing), sl_write))
    sys.exit(0 if res["status"] == "success" else 6)


if __name__ == "__main__":
    main()
