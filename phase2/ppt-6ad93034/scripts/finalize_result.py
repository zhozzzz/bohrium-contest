#!/usr/bin/env python3
"""finalize_result.py — 合并各步自检、来源与不确定性，写出最终 result.json。

原则:
  * 不把没做的检查写成通过；失败/未渲染/缺材料分别写进 uncertainty 的三个 category；
  * case 的 output_contract 原样保留；顶层只填真实值，绝不把契约说明文案当结果；
  * status 以交付物为准：success 只有在 deck 建立、lint/check 通过、版面 severe=0、
    渲染 PDF 存在且 render_check 无 error、（给了模板时）母版/版式/主题字节未变 时才保留；
    任何检查失败降 partial，输入不可读 failed；预览补齐后可恢复 success。

用法:
  python scripts/finalize_result.py --result /app/output/result.json \
      --lint work/selfcheck_lint.json --check work/selfcheck_check.json \
      --layout out/layout_report.json --render-check out/render_check.json \
      --inheritance out/template_inheritance.json --case /input/case.json \
      --sources work/sources.json --uncertainty-file work/uncertainties.json \
      --change "..." [--outline work/outline.json]
"""
import argparse
import json
import os
import shutil


def load(p):
    if p and os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            return None
    return None


def norm_uncertainty(items):
    out = []
    for it in items or []:
        if isinstance(it, dict):
            cat = it.get("category") or "cannot_judge"
            detail = it.get("detail") or it.get("message") or json.dumps(it, ensure_ascii=False)
            out.append({"category": cat, "detail": str(detail)})
        else:
            out.append({"category": "cannot_judge", "detail": str(it)})
    return out


def dedupe(items):
    seen, out = set(), []
    for it in items:
        key = (it.get("category"), it.get("detail"))
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def deck_stats(path):
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(path)
        pics = tables = notes = 0
        for slide in prs.slides:
            for sh in slide.shapes:
                try:
                    if getattr(sh, "has_table", False) and sh.has_table:
                        tables += 1
                    elif not getattr(sh, "has_chart", False):
                        try:
                            _ = sh.image
                            pics += 1
                        except Exception:  # noqa: BLE001
                            pass
                except Exception:  # noqa: BLE001
                    pass
            try:
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
                    notes += 1
            except Exception:  # noqa: BLE001
                pass
        return {"slides": len(prs.slides), "pictures": pics, "tables": tables, "notes_pages": notes}
    except Exception:  # noqa: BLE001
        return {}


def outline_stats(path):
    try:
        o = json.load(open(path, encoding="utf-8-sig"))
        slides = o.get("slides", [])
        src_images = src_tables = src_notes = 0
        for s in slides:
            src = s.get("source") or {}
            src_images += len(src.get("images", []) or [])
            if src.get("has_table"):
                src_tables += 1
            if src.get("notes_origin") == "source":
                src_notes += 1
        src = o.get("source") if isinstance(o.get("source"), dict) else {}
        return {"slides": len(slides), "source_images": src_images, "source_tables": src_tables,
                "source_notes_pages": src_notes,
                "source_total_slides": src.get("total_source_slides"),
                "source_kind": src.get("kind")}
    except Exception:  # noqa: BLE001
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--lint", default="")
    ap.add_argument("--check", default="")
    ap.add_argument("--layout", default="")
    ap.add_argument("--render-check", default="")
    ap.add_argument("--inheritance", default="")
    ap.add_argument("--template-report", default="")
    ap.add_argument("--migration-map", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--sources", default="")
    ap.add_argument("--uncertainty-file", default="")
    ap.add_argument("--outline", default="")
    ap.add_argument("--final-deck", default="", help="编辑后的最终 deck；不给则用 result.artifacts.deck_pptx")
    ap.add_argument("--edit-log", default="")
    ap.add_argument("--versions", default="")
    ap.add_argument("--diff-json", default="")
    ap.add_argument("--diff-md", default="")
    ap.add_argument("--evidence-map", default="")
    ap.add_argument("--evidence-map-csv", default="")
    ap.add_argument("--render-json", default="", help="最终 deck 的 render_deck.py 输出")
    ap.add_argument("--uncertainty", default="")
    ap.add_argument("--change", default="")
    args = ap.parse_args()

    res = load(args.result) or {"status": "failed", "artifacts": {}, "uncertainty": [], "change_log": []}
    lint = load(args.lint)
    chk = load(args.check)
    layout = load(args.layout)
    rcheck = load(args.render_check)
    inherit = load(args.inheritance)
    case = load(args.case)
    sources = load(args.sources)
    unc_file = load(args.uncertainty_file)
    edit_log = load(args.edit_log)
    versions = load(args.versions)
    diff_json = load(args.diff_json)
    render_json = load(args.render_json)

    arts = res.setdefault("artifacts", {})
    final_deck_changed = False
    if args.final_deck and os.path.exists(args.final_deck):
        old_deck = arts.get("deck_pptx")
        if old_deck and os.path.abspath(old_deck) != os.path.abspath(args.final_deck):
            arts["deck_initial_pptx"] = old_deck
            res["edited"] = True
            final_deck_changed = True
        arts["deck_pptx"] = os.path.abspath(args.final_deck)
        try:
            from pptx import Presentation  # type: ignore
            res["slide_count"] = len(Presentation(args.final_deck).slides)
        except Exception:  # noqa: BLE001
            pass
        res["edited"] = bool(res.get("edited", False))
    if render_json is not None:
        res["render"] = render_json
        arts["preview_pdf"] = render_json.get("pdf")
        arts["preview_png"] = render_json.get("png", [])
        if args.render_json and os.path.exists(args.render_json):
            arts["render_json"] = os.path.abspath(args.render_json)
    elif final_deck_changed:
        # 编辑后没有重新渲染：不能把初版预览冒充最终版预览
        res["render"] = {"pdf": None, "png": [], "engine": None,
                         "unavailable_reason": "preview_not_regenerated_after_edits"}
        arts["preview_pdf"] = None
        arts["preview_png"] = []

    sc = {}
    reasons = []
    if lint:
        st = lint.get("stats", {})
        sc["outline_lint"] = "PASS" if lint.get("ok") else "FAIL"
        sc["quotes"] = "%d/%d" % (st.get("quotes_verified", 0), st.get("quotes", 0))
        sc["numbers"] = "%d/%d" % (st.get("numbers_traceable", 0), st.get("numbers_checked", 0))
        sc["evidence_slides"] = "%d/%d" % (st.get("slides_with_evidence", 0), max(0, st.get("slides", 1) - 1))
        if not lint.get("ok"):
            reasons.append("outline_lint FAIL: %s" % "; ".join(lint.get("errors", [])[:3]))
    if chk:
        st = chk.get("stats", {})
        sc["check_deck"] = "PASS" if chk.get("ok") else "FAIL"
        sc["notes"] = "%d/%d" % (st.get("with_notes", 0), st.get("slides", 0))
        if not chk.get("ok"):
            reasons.append("check_deck FAIL: %s" % "; ".join(chk.get("errors", [])[:3]))
    if layout:
        sm = layout.get("summary", {})
        sc["layout_audit"] = {"severe": sm.get("severe", 0), "total": sm.get("total_issues", 0),
                              "by_code": sm.get("by_code", {})}
        if sm.get("severe", 0) > 0:
            reasons.append("layout_audit severe=%s %s" % (sm.get("severe"), sm.get("by_code")))
    if rcheck:
        sc["render_check"] = "PASS" if rcheck.get("ok") else "FAIL"
        sc["render_pages"] = "%s/%s" % (rcheck.get("page_count", 0), rcheck.get("deck_slides", 0))
        if not rcheck.get("ok"):
            reasons.append("render_check FAIL: %s" % "; ".join(rcheck.get("errors", [])[:3]))
    if inherit and inherit.get("applicable"):
        sc["template_inheritance"] = "PASS" if inherit.get("inheritance_ok") else "FAIL"
        if not inherit.get("inheritance_ok"):
            reasons.append("template_inheritance FAIL: changed=%d missing=%d"
                           % (len(inherit.get("changed", [])), len(inherit.get("missing", []))))
    res["selfcheck"] = sc
    res["selfcheck_warnings"] = {
        "outline_lint": (lint or {}).get("warnings", [])[:20],
        "check_deck": (chk or {}).get("warnings", [])[:20],
        "render_check": (rcheck or {}).get("warnings", [])[:20] if rcheck else [],
    }

    status = res.get("status") or "failed"
    if status == "success" and reasons:
        status = "partial"
    if status != "failed" and not (res.get("render") or {}).get("pdf"):
        if status == "success":
            status = "partial"
        reasons.append("render.pdf missing (%s)"
                       % ((res.get("render") or {}).get("unavailable_reason") or "no renderer"))
    res["status"] = status
    res["status_reasons"] = reasons

    # 来源与依赖
    if sources:
        res["sources"] = sources
    # 不确定性
    items = norm_uncertainty(res.get("uncertainty"))
    items += norm_uncertainty(unc_file)
    if case is None and args.case:
        items.append({"category": "material_missing", "detail": "case.json missing or unreadable: %s" % args.case})
    if chk and not chk.get("ok"):
        items.append({"category": "cannot_judge", "detail": "check_deck errors: %s" % "; ".join(chk.get("errors", [])[:5])})
    if rcheck and not rcheck.get("ok"):
        items.append({"category": "run_failed", "detail": "render_check errors: %s" % "; ".join(rcheck.get("errors", [])[:5])})
    if status != "failed" and not (res.get("render") or {}).get("pdf") and not any(
            x.get("category") == "run_failed" and ("render" in x.get("detail", "") or "preview" in x.get("detail", ""))
            for x in items):
        items.append({"category": "run_failed",
                      "detail": "preview PDF not produced: %s"
                                % ((res.get("render") or {}).get("unavailable_reason") or "no renderer")})
    if args.uncertainty:
        items.append({"category": "cannot_judge", "detail": args.uncertainty})
    if (res.get("render") or {}).get("pdf"):
        def _render_only(d):
            d = str(d)
            return ("office preview not rendered" in d or "preview PDF not produced" in d
                    or "preview_not_regenerated_after_edits" in d or "preview is for initial" in d)
        items = [x for x in items
                 if not (x.get("category") == "run_failed" and _render_only(x.get("detail", "")))]
    res["uncertainty"] = dedupe(items)
    if (res.get("status") == "partial" and (res.get("render") or {}).get("pdf")
            and not reasons and not res["uncertainty"]):
        res["status"] = "success"
    # 按三类分列，便于评审直接看
    res["uncertainty_by_category"] = {
        cat: [x["detail"] for x in res["uncertainty"] if x["category"] == cat]
        for cat in ("material_missing", "cannot_judge", "run_failed")
    }

    # artifacts 补齐
    arts = res.setdefault("artifacts", {})
    if args.outline and os.path.exists(args.outline):
        arts["outline"] = os.path.abspath(args.outline)
    for key, val in (("layout_report", args.layout), ("render_check", args.render_check),
                     ("template_inheritance", args.inheritance),
                     ("template_report", args.template_report),
                     ("migration_map", args.migration_map)):
        if val and os.path.exists(val):
            arts[key] = os.path.abspath(val)
    if sources:
        for inp in sources.get("inputs", []) if isinstance(sources, dict) else []:
            role = inp.get("role")
            if role in ("template", "starting_deck", "paper_pdf", "case") and inp.get("path"):
                key = "paper_pdf" if role == "paper_pdf" else role
                if not arts.get(key):
                    arts[key] = inp["path"]
    if edit_log is not None:
        res["edit_summary"] = {"applied": len(edit_log.get("applied", [])),
                               "rejected": len(edit_log.get("rejected", [])),
                               "slides_after": edit_log.get("slides_after"),
                               "evidence_map": edit_log.get("evidence_map")}
        if args.edit_log and os.path.exists(args.edit_log):
            arts["edit_log"] = os.path.abspath(args.edit_log)
    if versions is not None:
        res["versions"] = versions
        res["version_count"] = len(versions) if isinstance(versions, list) else None
        if args.versions and os.path.exists(args.versions):
            arts["versions"] = os.path.abspath(args.versions)
    if diff_json is not None:
        res["diff_summary"] = diff_json.get("summary")
        if args.diff_json and os.path.exists(args.diff_json):
            arts["diff_json"] = os.path.abspath(args.diff_json)
    if args.diff_md and os.path.exists(args.diff_md):
        arts["diff_md"] = os.path.abspath(args.diff_md)
    if args.evidence_map and os.path.exists(args.evidence_map):
        arts["evidence_map_json"] = os.path.abspath(args.evidence_map)
    if args.evidence_map_csv and os.path.exists(args.evidence_map_csv):
        arts["evidence_map_csv"] = os.path.abspath(args.evidence_map_csv)
    # 交付清单（只列实际存在的文件）
    deliverables = []
    for k, v in arts.items():
        if isinstance(v, str) and os.path.exists(v):
            deliverables.append({"field": k, "path": v})
        elif isinstance(v, list):
            for p in v:
                if isinstance(p, str) and os.path.exists(p):
                    deliverables.append({"field": k, "path": p})
    res["deliverables"] = deliverables

    # 契约字段：output_contract 原样保留；顶层只填真实值，绝不把说明文案当结果
    out_dir = os.path.dirname(os.path.abspath(args.result))
    notes = []
    oc = None
    if case:
        cid = case.get("case_id") or case.get("caseId") or case.get("caseID") or case.get("id")
        if cid:
            res["case_id"] = cid
        else:
            res.setdefault("case_id", None)
        oc = case.get("output_contract")
        if isinstance(oc, dict):
            res["output_contract"] = oc
    if isinstance(oc, dict):
        final_deck = arts.get("deck_pptx")
        preview_pdf = arts.get("preview_pdf") or (res.get("render") or {}).get("pdf")
        preview_png = arts.get("preview_png") or (res.get("render") or {}).get("png") or []
        req = oc.get("required_files")
        known_files = {
            "result.json": args.result,
            "outline.json": args.outline or arts.get("outline"),
            "slides_evidence_map.json": arts.get("evidence_map_json"),
            "slides_evidence_map.csv": arts.get("evidence_map_csv"),
            "edit_log.json": arts.get("edit_log"),
            "versions.json": arts.get("versions"),
            "diff.json": arts.get("diff_json"),
            "diff.md": arts.get("diff_md"),
            "report.md": arts.get("diff_md"),
            "report.markdown": arts.get("diff_md"),
            "layout_report.json": arts.get("layout_report"),
            "render_check.json": arts.get("render_check"),
            "template_inheritance.json": arts.get("template_inheritance"),
            "template_report.json": arts.get("template_report"),
            "migration_map.json": arts.get("migration_map"),
        }
        existing_req, missing_req = [], []
        if isinstance(req, list):
            for raw in req:
                rel = str(raw).replace("\\", "/").strip()
                if not rel or rel.startswith("/") or ".." in rel.split("/"):
                    missing_req.append(str(raw))
                    continue
                target = os.path.join(out_dir, rel)
                if not os.path.exists(target):
                    ext = os.path.splitext(rel)[1].lower()
                    src = None
                    if ext == ".pptx" and final_deck and os.path.exists(final_deck):
                        src = final_deck
                    elif ext == ".pdf" and preview_pdf and os.path.exists(preview_pdf):
                        src = preview_pdf
                    elif ext in (".json", ".csv", ".md"):
                        cand = known_files.get(os.path.basename(rel))
                        if cand and os.path.exists(cand):
                            src = cand
                    if src:
                        try:
                            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
                            if os.path.abspath(src) != os.path.abspath(target):
                                shutil.copyfile(src, target)
                        except Exception:  # noqa: BLE001
                            pass
                if os.path.exists(target):
                    if rel not in existing_req:
                        existing_req.append(rel)
                else:
                    if rel not in missing_req:
                        missing_req.append(rel)

        def _rel(p):
            if not p or not os.path.exists(p):
                return None
            try:
                if os.path.commonpath([os.path.abspath(p), os.path.abspath(out_dir)]) == os.path.abspath(out_dir):
                    return os.path.relpath(os.path.abspath(p), os.path.abspath(out_dir)).replace("\\", "/")
            except Exception:  # noqa: BLE001
                pass
            return os.path.basename(p)

        for k in ("deck", "slides", "pptx"):
            if k in oc:
                res[k] = _rel(final_deck)
        if "preview" in oc:
            if preview_pdf and os.path.exists(preview_pdf):
                res["preview"] = _rel(preview_pdf)
            elif preview_png:
                res["preview"] = [_rel(p) for p in preview_png if os.path.exists(p)] or None
            else:
                res["preview"] = None
        if "outline" in oc:
            res["outline"] = _rel(args.outline or arts.get("outline"))
        if "edit_log" in oc:
            res["edit_log"] = _rel(arts.get("edit_log"))
            if res["edit_log"] is None:
                notes.append("output_contract.edit_log requested but no edit_log artifact; set to null")
        if "versions" in oc:
            if isinstance(res.get("versions"), list):
                res["versions_file"] = _rel(arts.get("versions"))
                notes.append("output_contract.versions maps to the result.versions records; file path is versions_file")
            else:
                res["versions"] = _rel(arts.get("versions"))
        if "diff" in oc:
            res["diff"] = _rel(arts.get("diff_json")) or _rel(arts.get("diff_md"))
        if "diff_json" in oc:
            res["diff_json"] = _rel(arts.get("diff_json"))
        if "diff_md" in oc:
            res["diff_md"] = _rel(arts.get("diff_md"))
        if "report" in oc or "markdown" in oc or "md" in oc:
            val = _rel(arts.get("diff_md"))
            for k in ("report", "markdown", "md"):
                if k in oc:
                    res[k] = val
            if val is None:
                notes.append("output_contract report/markdown requested but no markdown report artifact; set to null")
        if "evidence_map" in oc:
            res["evidence_map"] = _rel(arts.get("evidence_map_json"))
        if "evidence_map_csv" in oc:
            res["evidence_map_csv"] = _rel(arts.get("evidence_map_csv"))
        if "result" in oc:
            res["result"] = _rel(args.result)
        if isinstance(req, list):
            res["required_files"] = existing_req
            res["missing_required_files"] = missing_req
            if missing_req:
                res.setdefault("uncertainty", []).append(
                    {"category": "material_missing",
                     "detail": "required_files missing: %s" % ", ".join(missing_req)})
            if "slides.pptx" in existing_req and final_deck and os.path.basename(final_deck) != "slides.pptx":
                notes.append("required_files.slides.pptx is the initial deck; final edited deck is artifacts.deck_pptx / top-level deck")
            if ("preview/slides.pdf" in existing_req and preview_pdf
                    and os.path.abspath(preview_pdf) != os.path.abspath(os.path.join(out_dir, "preview/slides.pdf"))):
                notes.append("required_files.preview/slides.pdf is the initial preview; final preview is top-level preview")
        if "must_keep" in oc:
            outline_path = args.outline or arts.get("outline")
            ost = outline_stats(outline_path) if outline_path else {}
            dst = deck_stats(final_deck) if final_deck and os.path.exists(final_deck) else {}
            src_kind = ost.get("source_kind")
            em = (edit_log or {}).get("evidence_map") or {}
            res["must_keep"] = {
                "source_kind": src_kind,
                "source_slide_count": (ost.get("source_total_slides") or ost.get("slides")) if src_kind else None,
                "deck_slide_count": dst.get("slides"),
                "source_images": ost.get("source_images") if src_kind else None,
                "deck_pictures": dst.get("pictures"),
                "source_tables": ost.get("source_tables") if src_kind else None,
                "deck_tables": dst.get("tables"),
                "source_notes_pages": ost.get("source_notes_pages") if src_kind else None,
                "notes_pages": dst.get("notes_pages"),
                "initial_deck": _rel(arts.get("deck_initial_pptx")),
                "final_deck": _rel(final_deck),
                "edited": bool(res.get("edited")),
                "version_count": len(res.get("versions") or []) if isinstance(res.get("versions"), list) else None,
                "edit_applied": (res.get("edit_summary") or {}).get("applied"),
                "edit_rejected": (res.get("edit_summary") or {}).get("rejected"),
                "evidence_kept": em.get("kept"),
                "evidence_dropped": em.get("dropped_evidence"),
                "evidence_slides": (res.get("selfcheck") or {}).get("evidence_slides"),
                "migration_map": (os.path.abspath(args.migration_map)
                                  if args.migration_map and os.path.exists(args.migration_map) else None),
            }
        handled = {"deck", "slides", "pptx", "preview", "outline", "edit_log", "versions", "versions_file",
                   "diff", "diff_json", "diff_md", "report", "markdown", "md", "evidence_map",
                   "evidence_map_csv", "result", "required_files", "missing_required_files",
                   "must_keep", "output_contract"}
        for k in oc:
            if k in handled:
                continue
            if k in res and res[k] is not None:
                continue
            res[k] = None
            notes.append("unknown output_contract key %r set to null (no concrete result value)" % k)
            res.setdefault("uncertainty", []).append(
                {"category": "cannot_judge",
                 "detail": "output_contract key %r has no concrete result value; see output_contract" % k})
        if notes:
            res["output_contract_notes"] = notes
        for rel in res.get("required_files", []) if isinstance(res.get("required_files"), list) else []:
            p = os.path.join(out_dir, rel)
            if os.path.exists(p):
                res.setdefault("deliverables", []).append({"field": "required_file", "path": os.path.abspath(p)})
    if not res.get("case_id"):
        res["case_id"] = None
        res["uncertainty"] = dedupe(res["uncertainty"] + [
            {"category": "material_missing", "detail": "case_id not found in case.json"}])
        res["uncertainty_by_category"] = {
            cat: [x["detail"] for x in res["uncertainty"] if x["category"] == cat]
            for cat in ("material_missing", "cannot_judge", "run_failed")}
    res["uncertainty"] = dedupe(res.get("uncertainty", []))
    res["uncertainty_by_category"] = {
        cat: [x["detail"] for x in res["uncertainty"] if x["category"] == cat]
        for cat in ("material_missing", "cannot_judge", "run_failed")}

    if args.change:
        res.setdefault("change_log", []).append(args.change)
    # 题面用 "change records"；同时给两个键，避免契约侧只认其中一个。
    res["change_records"] = list(res.get("change_log", []))
    res["stage"] = "failed" if res.get("status") == "failed" else "finalized"

    os.makedirs(os.path.dirname(os.path.abspath(args.result)) or ".", exist_ok=True)
    json.dump(res, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("finalized:", args.result, "| status:", res.get("status"), "| selfcheck:", sc)
    if reasons:
        for r in reasons:
            print("  !", r)


if __name__ == "__main__":
    main()
