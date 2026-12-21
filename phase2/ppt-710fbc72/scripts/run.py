#!/usr/bin/env python3
"""run.py — 一条命令跑完整条 PPT 流程（零参数即可）：ground →（草稿大纲）→ lint → build → check →（编辑/版式审计）→ result.json。

用法（最简）:
  python scripts/run.py                       # 自动找 /input 下的 pdf / pptx / case.json
  python scripts/run.py --input /input --out /app/output --work /app/work
  python scripts/run.py --outline /app/work/outline.json     # 用你自己改写的大纲
选项:
  --template T.pptx   指定模板；缺省自动取 /input 下的 .pptx
  --fresh             忽略 work/ 下已有 ground/outline，重新生成
  --no-draft          不自动起草大纲（要求 work/outline.json 已存在）
产物（/app/output）: slides.pptx、result.json（+ 编辑模式的 slides_v2.pptx / edit_log.json / diff.md；版式模式的 layout_report.json）
中间件（/app/work）: ground/ground.json、outline.json、selfcheck_lint.json、selfcheck_check.json
"""
import argparse
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MODE = "layout"  # "edit" | "layout"


def run(cmd):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable] + cmd, capture_output=True, env=env)
    sys.stdout.write((p.stdout or b"").decode("utf-8", "replace"))
    if p.returncode != 0:
        sys.stderr.write((p.stderr or b"").decode("utf-8", "replace")[-1500:])
    return p.returncode


def find(pattern, root):
    if not root or not os.path.isdir(root):
        return None
    hits = sorted(glob.glob(os.path.join(root, pattern)) + glob.glob(os.path.join(root, "*", pattern)) +
                  glob.glob(os.path.join(root, "*", "*", pattern)))
    return hits[0] if hits else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--template", default="")
    ap.add_argument("--outline", default="")
    ap.add_argument("--pdf", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--no-draft", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    log = []

    pdf = args.pdf or find("*.pdf", args.input)
    pptx_in = args.template or find("*.pptx", args.input)
    case = args.case or (os.path.join(args.input, "case.json") if os.path.exists(os.path.join(args.input, "case.json")) else "")
    if not pdf or not os.path.exists(pdf):
        print("NO_PDF: 没找到论文 PDF（可传 --pdf）"); sys.exit(3)

    ground = os.path.join(args.work, "ground", "ground.json")
    if args.fresh or not os.path.exists(ground):
        c = run([os.path.join(HERE, "paper_ground.py"), "--pdf", pdf, "--out", os.path.join(args.work, "ground")])
        log.append("paper_ground rc=%d" % c)
        if c != 0:
            sys.exit(4)

    outline = args.outline or os.path.join(args.work, "outline.json")
    if args.fresh:
        try: os.remove(outline)
        except OSError: pass
    if not os.path.exists(outline):
        if args.no_draft:
            print("NO_OUTLINE: 需要 outline.json"); sys.exit(5)
        c = run([os.path.join(HERE, "outline_draft.py"), "--ground", ground, "--out", outline])
        log.append("outline_draft rc=%d" % c)
        if c != 0:
            sys.exit(5)

    lint_out = os.path.join(args.work, "selfcheck_lint.json")
    c = run([os.path.join(HERE, "outline_lint.py"), "--outline", outline, "--ground", ground, "--out", lint_out])
    log.append("outline_lint rc=%d" % c)
    if c != 0:
        print("LINT FAILED: 改 outline.json 里的 claim/quote（必须逐字来自该页）后重跑"); sys.exit(6)

    n_slides = len(json.load(open(outline, encoding="utf-8-sig")).get("slides", []))
    try:
        import pptx  # noqa: F401
        have_pptx = True
    except Exception:  # noqa: BLE001
        have_pptx = False
    if not have_pptx:
        res = {"case_id": None, "status": "partial",
               "artifacts": {"outline": os.path.abspath(outline), "lint": os.path.abspath(lint_out),
                             "ground": os.path.abspath(ground)},
               "selfcheck": {"outline_lint": "PASS"},
               "uncertainty": ["python-pptx not installed: deck not built (pip install python-pptx, then rerun run.py)"],
               "change_log": log}
        if case and os.path.exists(case):
            try:
                cj = json.load(open(case, encoding="utf-8-sig"))
                res["case_id"] = cj.get("case_id") or cj.get("id")
                if isinstance(cj.get("output_contract"), dict):
                    res["output_contract"] = cj["output_contract"]
            except Exception:  # noqa: BLE001
                pass
        json.dump(res, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("NO_PPTX: 已交 outline + lint；result.json 标 partial 并写明原因")
        sys.exit(0)

    deck = os.path.join(args.out, "slides.pptx")
    cmd = [os.path.join(HERE, "build_deck.py"), "--outline", outline, "--ground", ground, "--out", deck,
           "--result", os.path.join(args.out, "result.json")]
    if pptx_in and os.path.exists(pptx_in):
        cmd += ["--template", pptx_in]
    if case:
        cmd += ["--case", case]
    c = run(cmd)
    log.append("build_deck rc=%d" % c)
    if c != 0:
        sys.exit(7)

    check_out = os.path.join(args.work, "selfcheck_check.json")
    c = run([os.path.join(HERE, "check_deck.py"), "--deck", deck, "--outline", outline, "--ground", ground,
             "--out", check_out, "--expected-slides", str(n_slides)])
    log.append("check_deck rc=%d" % c)
    if c != 0:
        print("WARN check_deck 未通过，见", check_out)

    if MODE == "edit":
        edits = os.path.join(args.work, "edits.json")
        if os.path.exists(edits):
            deck2 = os.path.join(args.out, "slides_v2.pptx")
            c = run([os.path.join(HERE, "edit_deck.py"), "--deck", deck, "--ground", ground, "--edits", edits,
                     "--out", deck2, "--log", os.path.join(args.out, "edit_log.json")])
            log.append("edit_deck rc=%d" % c)
            if c == 0:
                run([os.path.join(HERE, "diff_decks.py"), "--old", deck, "--new", deck2,
                     "--out-json", os.path.join(args.out, "diff.json"), "--out-md", os.path.join(args.out, "diff.md")])
    elif MODE == "layout":
        cmd = [os.path.join(HERE, "layout_audit.py"), "--deck", deck, "--out", os.path.join(args.out, "layout_report.json")]
        if pptx_in and os.path.exists(pptx_in):
            cmd += ["--template", pptx_in]
        c = run(cmd)
        log.append("layout_audit rc=%d" % c)

    run([os.path.join(HERE, "finalize_result.py"), "--result", os.path.join(args.out, "result.json"),
         "--lint", lint_out, "--check", check_out] + (["--case", case] if case else []) +
        (["--change", "; ".join(log)] if log else []))
    print("run: mode=%s pdf=%s template=%s slides=%d -> %s" % (MODE, os.path.basename(pdf),
          os.path.basename(pptx_in) if pptx_in else "-", n_slides, args.out))
    sys.exit(0)


if __name__ == "__main__":
    main()
