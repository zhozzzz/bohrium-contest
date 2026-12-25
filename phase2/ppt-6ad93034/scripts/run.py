#!/usr/bin/env python3
"""run.py — 一条命令跑完整条 PPT 生成/编辑流程（零参数即可）。

识别输入里的三类对象，并自动选路线：
  * 目标模板 (target template)：母版/版式/主题/占位符的来源；
  * 起始稿 (starting deck)：已有页、图片、表格、备注的来源；
  * 论文 PDF (paper)：没有起始稿时，从论文地面真值起草大纲。

两条路线:
  migrate  — 有起始稿：起始稿 → 页级大纲（保留图片/表格/备注）→ 按目标模板重建；
  generate — 没有起始稿：论文 PDF → 地面真值 → 自动草稿 → 按目标模板重建。

用法（最简）:
  python scripts/run.py
  python scripts/run.py --input /input --out /app/output --work /app/work
  python scripts/run.py --template target.pptx --deck start.pptx --pdf paper.pdf
  python scripts/run.py --mode migrate --template target.pptx --deck start.pptx
  python scripts/run.py --mode generate --pdf paper.pdf --template target.pptx
选项:
  --template T.pptx  目标模板；缺省按 case.json 的文件角色/文件名/结构自动判断
  --deck S.pptx      起始稿；缺省同上
  --pdf P.pdf        论文；缺省取 /input 下的 PDF
  --outline O.json   使用已改写的大纲（仍会先建 ground 以便校验）
  --fresh            忽略 work/ 下已有 ground/outline，重新生成
  --no-draft         generate 路线下不自动起草（要求 outline 已存在）
  --slide-limit N    页数上限；缺省从 case.json 的 slide_limit/max_slides/slide_count 读取
  --mode auto|migrate|generate

产物（/app/output）:
  slides.pptx、slides_evidence_map.json/.csv、layout_report.json、
  preview/*.pdf|png、render_check.json、template_inheritance.json、result.json

退出码: 0 已写出结果（即使 partial）；3 输入缺失/不可读；4 抽稿失败；5 大纲缺失；6 lint 失败；7 建稿失败。
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MODE = "auto"


def run(cmd, timeout=240):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONUTF8", "1")
    try:
        p = subprocess.run([sys.executable] + cmd, capture_output=True, env=env, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("run error: %s\n" % e)
        return 1
    sys.stdout.write((p.stdout or b"").decode("utf-8", "replace"))
    if p.returncode != 0:
        sys.stderr.write((p.stderr or b"").decode("utf-8", "replace")[-1500:])
    return p.returncode


def load_json(path):
    try:
        return json.load(open(path, encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return None


def sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:  # noqa: BLE001
        return None


def walk_files(root, max_depth=4):
    out = []
    if not root or not os.path.isdir(root):
        return out
    base_depth = root.rstrip(os.sep).count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath.count(os.sep) - base_depth > max_depth:
            dirnames[:] = []
            continue
        for name in filenames:
            if name.startswith("."):
                continue
            p = os.path.join(dirpath, name)
            if not os.path.islink(p):
                out.append(p)
    return sorted(out)


def resolve_path(raw, bases, all_files):
    raw = (raw or "").strip().strip("\"'`")
    if not raw or len(raw) > 400 or raw.startswith(("http://", "https://")):
        return None
    ext = os.path.splitext(raw)[1].lower()
    if ext not in (".pptx", ".pdf", ".docx", ".md", ".txt"):
        return None
    cands = []
    if os.path.isabs(raw):
        cands.append(raw)
    else:
        for b in bases:
            if b:
                cands.append(os.path.normpath(os.path.join(b, raw)))
    for c in cands:
        if os.path.isfile(c):
            return c
    base = os.path.basename(raw.lower())
    for p in all_files:
        if os.path.basename(p.lower()) == base:
            return p
    return None


def case_entries(obj, ctx="", hint=""):
    """把 case.json 里所有像文件路径的字符串连同 key 路径/同级标签一起提出来。"""
    out = []
    if isinstance(obj, dict):
        labels = []
        for k in ("type", "role", "kind", "name", "title", "label", "description"):
            v = obj.get(k)
            if isinstance(v, str) and len(v) < 80:
                labels.append(v)
        h2 = (hint + " " + " ".join(labels)).strip()
        for k, v in obj.items():
            nctx = (ctx + "." + str(k)) if ctx else str(k)
            out.extend(case_entries(v, nctx, h2))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(case_entries(v, "%s[%d]" % (ctx, i), hint))
    elif isinstance(obj, str):
        ext = os.path.splitext(obj.strip().strip("\"'`"))[1].lower()
        if ext in (".pptx", ".pdf"):
            out.append({"key": ctx, "hint": hint, "raw": obj})
    return out


def find_case_id(case):
    if not isinstance(case, dict):
        return None
    for k in ("case_id", "caseId", "caseID", "id"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    inner = case.get("case")
    if isinstance(inner, dict):
        return find_case_id(inner)
    return None


def case_slide_limit(case):
    exact = {"slide_limit", "max_slides", "max_slide_count", "target_slide_count", "target_slides",
             "slides_max", "max_pages", "page_limit", "slide_count", "页数", "页数上限",
             "目标页数", "最多页数"}
    exclude = re.compile(r"(source|original|input|start|起始|原稿|源)", re.I)
    hits = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                nk = str(k).strip().lower().replace("-", "_").replace(" ", "_")
                if nk in exact and not exclude.search(nk):
                    try:
                        iv = int(v)
                        if 0 < iv < 200:
                            hits.append(iv)
                    except Exception:  # noqa: BLE001
                        pass
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(case)
    return min(hits) if hits else None


def pptx_metrics(path):
    m = {"path": path, "slides": 0, "content_slides": 0, "layouts": 0, "masters": 0,
         "text_chars": 0, "notes": 0, "pictures": 0, "tables": 0, "readable": False}
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(path)
        m["readable"] = True
        m["slides"] = len(prs.slides)
        m["layouts"] = len(prs.slide_layouts)
        m["masters"] = len(prs.slide_masters)
        for slide in prs.slides:
            txt = 0
            for sh in slide.shapes:
                try:
                    if sh.has_text_frame:
                        t = sh.text_frame.text.strip()
                        if t:
                            txt += len(t)
                    if getattr(sh, "has_table", False) and sh.has_table:
                        m["tables"] += 1
                    try:
                        if "PICTURE" in str(sh.shape_type).upper():
                            m["pictures"] += 1
                    except Exception:  # noqa: BLE001
                        pass
                except Exception:  # noqa: BLE001
                    pass
            try:
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
                    m["notes"] += 1
            except Exception:  # noqa: BLE001
                pass
            m["text_chars"] += txt
            if txt >= 30:
                m["content_slides"] += 1
    except Exception:  # noqa: BLE001
        pass
    m["template_score"] = m["layouts"] * 3 + m["masters"] * 2 - m["content_slides"] * 4 - min(20, m["text_chars"] / 200.0)
    m["deck_score"] = m["content_slides"] * 10 + min(80, m["text_chars"] / 100.0) + m["notes"] * 2
    return m


def choose_roles(pptx_files, case, args, input_dir, all_files):
    """返回 (template, deck, discovery_log)。显式参数 > case 角色 > 文件名 > 结构。"""
    log = []
    metrics = {p: pptx_metrics(p) for p in pptx_files}
    template = args.template if args.template and os.path.exists(args.template) else None
    deck = args.deck if args.deck and os.path.exists(args.deck) else None
    if args.template and not template:
        log.append("explicit template not found: %s" % args.template)
    if args.deck and not deck:
        log.append("explicit deck not found: %s" % args.deck)

    hint_t, hint_d = [], []

    def classify_entry(e, path):
        key = str(e.get("key", "")).lower()
        hint = str(e.get("hint", "")).lower()
        base = os.path.basename(path).lower()
        m = metrics.get(path, {})
        if re.search(r"(template[_-]?file|target[_-]?template|template[_-]?path|tpl[_-]?file|模板文件|目标模板)", key):
            return "template"
        if re.search(r"(starting[_-]?deck|source[_-]?deck|deck[_-]?file|starting[_-]?slides|input[_-]?deck|起始稿|原稿|已有演示)", key):
            return "deck"
        if re.search(r"(template|模板|master|母版)", hint):
            return "template"
        if re.search(r"(starting[_-]?deck|source[_-]?deck|deck|slide|presentation|起始|原稿|草稿)", hint):
            return "deck"
        if re.search(r"(template|模板)", base):
            return "template"
        if re.search(r"(deck|start|slides?|起始|原稿|草稿)", base):
            return "deck"
        if re.search(r"(target|目标)", key + " " + hint):
            if m.get("content_slides", 0) <= 1 or m.get("layouts", 0) >= 5:
                return "template"
        if re.search(r"(source|来源)", key + " " + hint):
            if m.get("content_slides", 0) >= 2:
                return "deck"
        return None

    if case is not None:
        bases = [input_dir, os.path.dirname(os.path.abspath(args.case)) if args.case else input_dir]
        for e in case_entries(case):
            if os.path.splitext(e["raw"])[1].lower() != ".pptx":
                continue
            p = resolve_path(e["raw"], bases, all_files)
            if not p:
                continue
            role = classify_entry(e, p)
            if role == "template":
                hint_t.append(p)
            elif role == "deck":
                hint_d.append(p)
            else:
                log.append("case path not classified: %s=%s" % (e["key"], e["raw"]))
    if not template and hint_t:
        template = hint_t[0]
        log.append("template from case hint: %s" % template)
    if not deck and hint_d:
        deck = hint_d[0]
        log.append("starting deck from case hint: %s" % deck)

    # 文件名只作弱提示：只在 case.json 没给出角色时才用。
    if not template:
        named = [p for p in pptx_files if re.search(r"(template|模板|master|母版)", os.path.basename(p), re.I)]
        if named:
            template = named[0]
            log.append("template from filename hint: %s" % template)
    if not deck:
        named = [p for p in pptx_files if re.search(r"(deck|slides?|start|起始|原稿|draft|草稿)", os.path.basename(p), re.I)]
        if named:
            deck = named[0]
            log.append("starting deck from filename hint: %s" % deck)

    others = [p for p in pptx_files if p not in (template, deck)]
    if not template and not deck:
        if len(pptx_files) == 1:
            p = pptx_files[0]
            if metrics[p]["content_slides"] >= 2:
                deck = p
                log.append("single pptx with content -> starting deck: %s" % p)
            else:
                template = p
                log.append("single pptx with no content slides -> template: %s" % p)
        elif len(pptx_files) >= 2:
            ranked_t = sorted(pptx_files, key=lambda p: metrics[p]["template_score"], reverse=True)
            ranked_d = sorted(pptx_files, key=lambda p: metrics[p]["deck_score"], reverse=True)
            template = ranked_t[0]
            deck = next((p for p in ranked_d if p != template and metrics[p]["content_slides"] >= 1), None)
            log.append("structural: template=%s deck=%s" % (template, deck))
    elif deck and not template and others:
        template = max(others, key=lambda p: metrics[p]["template_score"])
        log.append("template from remaining pptx: %s" % template)
    elif template and not deck and others:
        cand = max(others, key=lambda p: metrics[p]["deck_score"])
        if metrics[cand]["content_slides"] >= 1:
            deck = cand
            log.append("starting deck from remaining pptx: %s" % deck)
    return template, deck, log, metrics


def choose_pdf(pdf_files, case, args, input_dir, all_files, log):
    if args.pdf and os.path.exists(args.pdf):
        return args.pdf
    hinted = []
    if case is not None:
        bases = [input_dir, os.path.dirname(os.path.abspath(args.case)) if args.case else input_dir]
        for e in case_entries(case):
            if os.path.splitext(e["raw"])[1].lower() != ".pdf":
                continue
            p = resolve_path(e["raw"], bases, all_files)
            if p:
                blob = (e["key"] + " " + e["hint"] + " " + os.path.basename(p)).lower()
                hinted.append((p, bool(re.search(r"(paper|pdf|论文|论文全文|source|material|材料|main)", blob))))
    if hinted:
        preferred = [p for p, flag in hinted if flag] or [p for p, _ in hinted]
        log.append("pdf from case hint: %s" % preferred[0])
        return preferred[0]
    if pdf_files:
        # 多份 PDF 时取文件最大的那份（通常是正文/全文而不是附录单页）
        p = max(pdf_files, key=lambda x: os.path.getsize(x))
        log.append("pdf by size: %s" % p)
        return p
    return None


def find_renderer_brief():
    try:
        sys.path.insert(0, HERE)
        import build_deck  # type: ignore
        b = build_deck.find_office_backend()
        if b:
            return {"cmd": b["cmd"], "kind": b["kind"], "version": build_deck.backend_version(b)}
    except Exception:  # noqa: BLE001
        pass
    return None


def seed_versions(out_dir, deck_path, stage="generated"):
    """在 versions.json 里登记一个版本；同一 sha256 不重复登记。"""
    path = os.path.join(out_dir, "versions.json")
    vers = load_json(path) if os.path.exists(path) else []
    if not isinstance(vers, list):
        vers = []
    sha = sha256_file(deck_path)
    if any(v.get("sha256") == sha for v in vers):
        return path
    try:
        from pptx import Presentation  # type: ignore
        n = len(Presentation(deck_path).slides)
    except Exception:  # noqa: BLE001
        n = None
    vers.append({"version": len(vers) + 1, "file": os.path.basename(deck_path), "sha256": sha,
                 "slides": n, "stage": stage,
                 "time": datetime.datetime.now().isoformat(timespec="seconds")})
    json.dump(vers, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return path


def find_edits(args, case, input_dir, work_dir):
    if getattr(args, "no_edit", False):
        return "", ""
    if args.edits and os.path.exists(args.edits):
        return args.edits, "explicit"
    for p in (os.path.join(input_dir, "edits.json"), os.path.join(work_dir, "edits.json")):
        if os.path.exists(p):
            return p, "found"
    if isinstance(case, dict) and case.get("edits"):
        data = case["edits"]
        if isinstance(data, list):
            data = {"edits": data}
        if isinstance(data, dict) and data.get("edits") is not None:
            path = os.path.join(work_dir, "edits_from_case.json")
            json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            return path, "case.json"
    return "", ""


def write_skeleton(out_dir, case_id, case):
    """运行初期先落安全骨架 result.json，避免超时/早失败时什么都没有。"""
    res = {"case_id": case_id, "status": "partial", "stage": "started",
           "artifacts": {},
           "uncertainty": [{"category": "cannot_judge",
                            "detail": "run in progress; this is a partial skeleton result"}],
           "change_log": ["run: started; skeleton result written"]}
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if isinstance(oc, dict):
        res["output_contract"] = oc
        res["deck"] = None
        res["preview"] = None
        req = oc.get("required_files")
        if isinstance(req, list):
            res["required_files"] = []
            res["missing_required_files"] = [str(x) for x in req]
        res["must_keep"] = None
        for k in oc:
            if k not in ("deck", "preview", "required_files", "missing_required_files", "must_keep"):
                res.setdefault(k, None)
    os.makedirs(out_dir, exist_ok=True)
    json.dump(res, open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


def update_result(out_dir, fields):
    p = os.path.join(out_dir, "result.json")
    try:
        res = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    except Exception:  # noqa: BLE001
        res = {}
    res.update(fields)
    json.dump(res, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def main():
    global MODE
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--template", default="")
    ap.add_argument("--deck", default="")
    ap.add_argument("--pdf", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--outline", default="")
    ap.add_argument("--edits", default="", help="edits.json；不给则自动找 /input/edits.json、work/edits.json、case.json.edits")
    ap.add_argument("--no-edit", action="store_true", help="忽略 edits.json，只交初版")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--no-draft", action="store_true")
    ap.add_argument("--slide-limit", type=int, default=0)
    ap.add_argument("--mode", choices=["auto", "migrate", "generate"], default="auto")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    t_start = time.time()
    log = []

    input_dir = args.input
    files = walk_files(input_dir)
    case_path = args.case or (os.path.join(input_dir, "case.json") if os.path.exists(os.path.join(input_dir, "case.json")) else "")
    case = load_json(case_path) if case_path else None
    pptx_files = [p for p in files if p.lower().endswith(".pptx")]
    pdf_files = [p for p in files if p.lower().endswith(".pdf")]
    template, deck, role_log, metrics = choose_roles(pptx_files, case, args, input_dir, files)
    log.extend(role_log)
    pdf = choose_pdf(pdf_files, case, args, input_dir, files, log)
    limit = args.slide_limit or case_slide_limit(case)
    case_id = find_case_id(case)
    if case_path and case is None:
        log.append("case.json unreadable: %s" % case_path)
    write_skeleton(args.out, case_id, case)

    if template and deck and os.path.abspath(template) == os.path.abspath(deck):
        if pdf and args.mode != "migrate":
            log.append("same pptx used as both template and deck; with a PDF present, treat it as template")
            deck = None
        else:
            log.append("same pptx used as both template and deck; treat it as starting deck (no separate target template)")
            template = None
    if template and not deck and not pdf:
        log.append("no starting deck and no PDF: use the only pptx as starting deck (its own master is the target)")
        deck = template
        template = None

    mode = args.mode
    if mode == "auto":
        if deck and metrics.get(deck, {}).get("content_slides", 0) >= 2:
            mode = "migrate"
        elif deck and not pdf:
            mode = "migrate"
        elif pdf:
            mode = "generate"
        elif deck:
            mode = "migrate"
        else:
            mode = "generate"
    MODE = mode
    log.append("mode=%s template=%s deck=%s pdf=%s" % (mode, template, deck, pdf))

    sources = []

    def add_source(role, path):
        if path and os.path.exists(path):
            sources.append({"role": role, "path": os.path.abspath(path),
                            "bytes": os.path.getsize(path), "sha256": sha256_file(path)})

    add_source("case", case_path)
    add_source("paper_pdf", pdf)
    add_source("template", template)
    add_source("starting_deck", deck)

    out_deck = os.path.join(args.out, "slides.pptx")
    preview_dir = os.path.join(args.out, "preview")
    ground_dir = os.path.join(args.work, "ground")
    deck_ground_dir = os.path.join(args.work, "ground_deck")
    paper_ground_dir = os.path.join(args.work, "ground_paper")
    outline = args.outline or os.path.join(args.work, "outline.json")
    lint_out = os.path.join(args.work, "selfcheck_lint.json")
    check_out = os.path.join(args.work, "selfcheck_check.json")
    uncertainties = []
    runner_log = []

    ground = None
    paper_ground = None
    if mode == "migrate" and deck:
        default_outline = os.path.join(args.work, "outline.json")
        if args.outline and os.path.exists(args.outline):
            auto_outline = os.path.join(args.work, "outline_from_deck.json")
        elif not args.outline and os.path.exists(default_outline) and not args.fresh:
            auto_outline = os.path.join(args.work, "_ingest_regen.json")
        else:
            auto_outline = outline
        if args.fresh and not args.outline:
            try:
                os.remove(outline)
            except OSError:
                pass
        cmd = [os.path.join(HERE, "deck_ingest.py"), "--deck", deck, "--out", auto_outline,
               "--ground", os.path.join(deck_ground_dir, "ground.json"),
               "--asset-dir", os.path.join(args.work, "assets"),
               "--map", os.path.join(args.work, "migration_map.json"),
               "--notes-out", os.path.join(args.work, "source_notes.json")]
        if case_path:
            cmd += ["--case", case_path]
        if limit:
            cmd += ["--slide-limit", str(limit)]
        if template:
            cmd += ["--template", template]
        rc = run(cmd)
        runner_log.append("deck_ingest rc=%d" % rc)
        if rc != 0:
            print("DECK_INGEST_FAILED")
            _write_failed(args, case_id, "run_failed", "deck_ingest failed to read the starting deck",
                          log + runner_log, case_path, sources, uncertainties, outline)
            sys.exit(4)
        ground = os.path.join(deck_ground_dir, "ground.json")
        auto_data = load_json(auto_outline) if os.path.exists(auto_outline) else None
        if auto_data:
            uncertainties.extend(auto_data.get("uncertainty") or [])
        if args.outline and os.path.exists(args.outline):
            log.append("using user outline: %s (deck ground generated separately)" % args.outline)
        elif auto_outline != outline and os.path.exists(outline):
            log.append("reused existing outline (not overwritten; use --fresh to re-extract from the starting deck): %s"
                       % outline)
        if pdf:
            paper_ground = os.path.join(paper_ground_dir, "ground.json")
            if args.fresh or not os.path.exists(paper_ground):
                rc = run([os.path.join(HERE, "paper_ground.py"), "--pdf", pdf, "--out", paper_ground_dir])
                runner_log.append("paper_ground(migrate) rc=%d" % rc)
                if rc != 0:
                    uncertainties.append({"category": "cannot_judge",
                                          "detail": "论文 PDF 文本抽取失败；迁移仍可用起始稿证据，但论文级证据不可用"})
                    paper_ground = None
    else:
        if mode == "migrate" and not deck:
            log.append("mode=migrate but no starting deck found; falling back to generate")
            mode = "generate"
        if not pdf:
            print("NO_INPUT: 没找到可用的起始稿或论文 PDF（可传 --deck/--pdf）")
            _write_failed(args, case_id, "material_missing",
                          "no starting deck and no paper PDF found under %s" % input_dir,
                          log + runner_log, case_path, sources, uncertainties, outline)
            sys.exit(3)
        ground = os.path.join(ground_dir, "ground.json")
        if args.fresh or not os.path.exists(ground):
            rc = run([os.path.join(HERE, "paper_ground.py"), "--pdf", pdf, "--out", ground_dir])
            runner_log.append("paper_ground rc=%d" % rc)
            if rc != 0:
                print("PAPER_GROUND_FAILED")
                _write_failed(args, case_id, "material_missing",
                              "paper_ground could not extract text from %s (scanned/encrypted PDF or no backend)" % pdf,
                              log + runner_log, case_path, sources, uncertainties, outline)
                sys.exit(4)
        if args.fresh and not args.outline:
            try:
                os.remove(outline)
            except OSError:
                pass
        if not os.path.exists(outline):
            if args.no_draft:
                print("NO_OUTLINE: 需要 outline.json")
                _write_failed(args, case_id, "material_missing", "outline.json missing and --no-draft was set",
                              log + runner_log, case_path, sources, uncertainties, outline)
                sys.exit(5)
            cmd = [os.path.join(HERE, "outline_draft.py"), "--ground", ground, "--out", outline]
            if limit:
                cmd += ["--slide-limit", str(limit)]
            rc = run(cmd)
            runner_log.append("outline_draft rc=%d" % rc)
            if rc != 0:
                _write_failed(args, case_id, "run_failed", "outline_draft failed",
                              log + runner_log, case_path, sources, uncertainties, outline)
                sys.exit(5)
        g = load_json(ground) or {}
        if str(g.get("extractor", "")).startswith("pypdf"):
            uncertainties.append({"category": "cannot_judge",
                                  "detail": "pdftotext 不可用，改用 pypdf 抽取文本（不保留版面）；引用页码仍需人工核对"})

    if not os.path.exists(outline):
        print("NO_OUTLINE:", outline)
        _write_failed(args, case_id, "material_missing", "outline.json was not produced",
                      log + runner_log, case_path, sources, uncertainties, outline)
        sys.exit(5)
    outline_data = load_json(outline)
    if not outline_data or not outline_data.get("slides"):
        _write_failed(args, case_id, "material_missing",
                      "输入材料里没有可用的页（没有起始稿内容，也没有可抽取的论文页）",
                      log + runner_log, case_path, sources, uncertainties, outline)
        sys.exit(3)

    # 证据闸门（失败也继续建稿：交给 finalize 降 partial，不丢可编辑 pptx）
    lint_cmd = [os.path.join(HERE, "outline_lint.py"), "--outline", outline, "--ground", ground,
                "--out", lint_out]
    if paper_ground:
        lint_cmd += ["--paper-ground", paper_ground]
    rc = run(lint_cmd)
    runner_log.append("outline_lint rc=%d" % rc)
    if rc != 0:
        log.append("outline_lint reported errors; continuing to build a partial deck (see selfcheck_lint)")
    update_result(args.out, {"stage": "outline_ready", "case_id": case_id,
                             "artifacts": {"outline": os.path.abspath(outline)},
                             "selfcheck": {"outline_lint": "PASS" if rc == 0 else "FAIL"}})

    # 构建
    cmd = [os.path.join(HERE, "build_deck.py"), "--outline", outline, "--ground", ground,
           "--out", out_deck, "--result", os.path.join(args.out, "result.json"),
           "--preview-dir", preview_dir]
    if template:
        cmd += ["--template", template]
    if deck:
        cmd += ["--deck", deck]
    if case_path:
        cmd += ["--case", case_path]
    rc = run(cmd, timeout=300)
    runner_log.append("build_deck rc=%d" % rc)
    if rc != 0:
        # build_deck 会写 partial/failed result.json；补上来源与来源判定后收尾
        _finalize(args, lint_out, "", "", "", "", case_path, sources, uncertainties, log + runner_log, outline)
        sys.exit(7)
    update_result(args.out, {"stage": "deck_built"})

    # 版本账：初版先登记（v1）；编辑成功后 edit_deck 追加 v2
    versions_path = seed_versions(args.out, out_deck, stage="initial")
    runner_log.append("seed_versions: %s" % os.path.basename(versions_path))

    # 可选编辑：按 edits.json 做受约束改稿，再 diff / 重新渲染
    final_deck = out_deck
    final_preview_dir = preview_dir
    edit_log_path = ""
    diff_json = ""
    diff_md = ""
    final_evidence_map = os.path.join(args.out, "slides_evidence_map.json")
    final_evidence_csv = os.path.join(args.out, "slides_evidence_map.csv")
    render_json_path = ""
    edits_path, edits_source = find_edits(args, case, input_dir, args.work)
    if edits_path:
        add_source("edits", edits_path)
    if edits_path:
        edits_data = load_json(edits_path) or {}
        if edits_data.get("edits"):
            edited_deck = os.path.join(args.out, "slides_v2.pptx")
            maybe_log = os.path.join(args.out, "edit_log.json")
            cmd = [os.path.join(HERE, "edit_deck.py"), "--deck", out_deck, "--ground", ground,
                   "--edits", edits_path, "--out", edited_deck, "--log", maybe_log,
                   "--evidence-map", final_evidence_map,
                   "--evidence-map-out", os.path.join(args.out, "slides_v2_evidence_map.json"),
                   "--evidence-map-csv-out", os.path.join(args.out, "slides_v2_evidence_map.csv")]
            if paper_ground:
                cmd += ["--paper-ground", paper_ground]
            rc = run(cmd)
            runner_log.append("edit_deck rc=%d" % rc)
            if rc == 0:
                final_deck = edited_deck
                edit_log_path = maybe_log
                final_evidence_map = os.path.join(args.out, "slides_v2_evidence_map.json")
                final_evidence_csv = os.path.join(args.out, "slides_v2_evidence_map.csv")
                diff_json = os.path.join(args.out, "diff.json")
                diff_md = os.path.join(args.out, "diff.md")
                rc = run([os.path.join(HERE, "diff_decks.py"), "--old", out_deck, "--new", edited_deck,
                          "--out-json", diff_json, "--out-md", diff_md])
                runner_log.append("diff_decks rc=%d" % rc)
                final_preview_dir = os.path.join(args.out, "preview_v2")
                render_json_path = os.path.join(final_preview_dir, "render.json")
                rc = run([os.path.join(HERE, "render_deck.py"), "--deck", edited_deck,
                          "--outdir", final_preview_dir, "--json", render_json_path])
                runner_log.append("render_deck rc=%d" % rc)
                log.append("edits applied from %s (%s); final deck = %s"
                           % (edits_path, edits_source, os.path.basename(edited_deck)))
            else:
                log.append("edit_deck failed (rc=%d); keeping initial deck" % rc)
        else:
            log.append("edits file has no edits: %s" % edits_path)
    else:
        log.append("no edits.json found; delivering initial deck")
    if final_deck != out_deck:
        update_result(args.out, {"stage": "edited"})

    # 成品自检（对最终 deck）
    try:
        from pptx import Presentation  # type: ignore
        expected_slides = len(Presentation(final_deck).slides)
    except Exception:  # noqa: BLE001
        expected_slides = None
    cmd = [os.path.join(HERE, "check_deck.py"), "--deck", final_deck, "--outline", outline,
           "--ground", ground, "--out", check_out, "--preview-dir", final_preview_dir,
           "--evidence-map", final_evidence_map]
    if expected_slides is not None:
        cmd += ["--expected-slides", str(expected_slides)]
    if paper_ground:
        cmd += ["--paper-ground", paper_ground]
    if edits_path:
        cmd += ["--allowed-numbers-file", edits_path]
    rc = run(cmd)
    runner_log.append("check_deck rc=%d" % rc)

    # 模板/基底清单（版式、占位符类型、画布尺寸）
    template_report_out = ""
    probe_target = template or final_deck
    if probe_target:
        template_report_out = os.path.join(args.out, "template_report.json")
        rc = run([os.path.join(HERE, "pptx_probe.py"), "--pptx", probe_target, "--out", template_report_out])
        runner_log.append("pptx_probe rc=%d" % rc)

    # 版式体检
    layout_out = os.path.join(args.out, "layout_report.json")
    cmd = [os.path.join(HERE, "layout_audit.py"), "--deck", final_deck, "--out", layout_out]
    if template:
        cmd += ["--template", template]
    rc = run(cmd)
    runner_log.append("layout_audit rc=%d" % rc)

    # 模板继承证明（没有目标模板时脚本会写 applicable=false）
    inherit_out = os.path.join(args.out, "template_inheritance.json")
    cmd = [os.path.join(HERE, "template_inheritance.py"), "--deck", final_deck, "--out", inherit_out]
    if template:
        cmd += ["--template", template]
    rc = run(cmd)
    runner_log.append("template_inheritance rc=%d" % rc)

    # 渲染核对（有 PDF 才做）
    render_out = os.path.join(args.out, "render_check.json")
    pdf_preview = ""
    if render_json_path and os.path.exists(render_json_path):
        rj = load_json(render_json_path) or {}
        pdf_preview = rj.get("pdf") or ""
    else:
        pdf_preview = os.path.join(preview_dir, "slides.pdf")
    if os.path.exists(pdf_preview):
        rc = run([os.path.join(HERE, "render_check.py"), "--deck", final_deck, "--pdf", pdf_preview,
                  "--out", render_out] + (["--template", template] if template else []))
        runner_log.append("render_check rc=%d" % rc)
    else:
        log.append("preview PDF not produced; render_check skipped (see result.render.unavailable_reason)")

    _finalize(args, lint_out, check_out, layout_out, render_out if os.path.exists(render_out) else "",
              inherit_out, case_path, sources, uncertainties, log + runner_log, outline,
              template_report_out, final_deck=final_deck, edit_log=edit_log_path,
              versions=versions_path, diff_json=diff_json, diff_md=diff_md,
              evidence_map=final_evidence_map, evidence_map_csv=final_evidence_csv,
              render_json=render_json_path,
              migration_map=(os.path.join(args.work, "migration_map.json")
                             if os.path.exists(os.path.join(args.work, "migration_map.json")) else ""))
    res = load_json(os.path.join(args.out, "result.json")) or {}
    print("run: mode=%s slides=%s status=%s render_pdf=%s"
          % (mode, res.get("slide_count"), res.get("status"),
             bool((res.get("render") or {}).get("pdf"))))
    print("run: took %.1fs; output %s" % (time.time() - t_start, args.out))
    sys.exit(0)


def _write_failed(args, case_id, category, detail, log, case_path, sources, uncertainties,
                  outline="", lint_out=""):
    res = {"case_id": case_id, "status": "failed",
           "artifacts": ({"outline": os.path.abspath(outline)} if outline and os.path.exists(outline) else {}),
           "uncertainty": [{"category": category, "detail": detail}],
           "change_log": ["run: " + "; ".join(log)]}
    json.dump(res, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    _finalize(args, lint_out, "", "", "", "", case_path, sources, uncertainties, log, outline)


def _finalize(args, lint_out, check_out, layout_out, render_out, inherit_out, case_path,
              sources, uncertainties, log, outline, template_report="",
              final_deck="", edit_log="", versions="", diff_json="", diff_md="",
              evidence_map="", evidence_map_csv="", render_json="", migration_map=""):
    src = {"mode": MODE, "discovered": log,
           "inputs": sources,
           "renderer": find_renderer_brief(),
           "versions": {"python": sys.version.split()[0]}}
    try:
        import pptx  # type: ignore
        src["versions"]["python-pptx"] = getattr(pptx, "__version__", "unknown")
    except Exception:  # noqa: BLE001
        src["versions"]["python-pptx"] = None
    try:
        import pypdf  # type: ignore
        src["versions"]["pypdf"] = getattr(pypdf, "__version__", "unknown")
    except Exception:  # noqa: BLE001
        src["versions"]["pypdf"] = None
    src_path = os.path.join(args.work, "sources.json")
    json.dump(src, open(src_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    unc_path = os.path.join(args.work, "uncertainties.json")
    json.dump(uncertainties, open(unc_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    cmd = [os.path.join(HERE, "finalize_result.py"), "--result", os.path.join(args.out, "result.json"),
           "--case", case_path or "", "--sources", src_path, "--uncertainty-file", unc_path,
           "--outline", outline or ""]
    for flag, val in (("--lint", lint_out), ("--check", check_out), ("--layout", layout_out),
                      ("--render-check", render_out), ("--inheritance", inherit_out),
                      ("--template-report", template_report), ("--final-deck", final_deck),
                      ("--edit-log", edit_log), ("--versions", versions),
                      ("--diff-json", diff_json), ("--diff-md", diff_md),
                      ("--evidence-map", evidence_map), ("--evidence-map-csv", evidence_map_csv),
                      ("--render-json", render_json), ("--migration-map", migration_map)):
        if val and os.path.exists(val):
            cmd += [flag, val]
    if log:
        cmd += ["--change", "; ".join(log)]
    run(cmd)


if __name__ == "__main__":
    main()
