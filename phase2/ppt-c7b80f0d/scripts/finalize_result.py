#!/usr/bin/env python3
"""finalize_result.py — 合并各步自检、来源与不确定性，写出最终 result.json。

原则:
  * 不把没做的检查写成通过；失败/未渲染/缺材料分别写进 uncertainty 的三个 category；
  * case 的 output_contract 原样保留；顶层只填真实值，绝不把契约说明文案当结果；
  * status 只降不升：success 只有在 deck 建立、lint/check 通过、版面 severe=0、
    渲染 PDF 存在且 render_check 无 error、（给了模板时）母版/版式/主题字节未变 时才保留。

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
        return {"slides": len(slides), "source_images": src_images, "source_tables": src_tables,
                "source_notes_pages": src_notes,
                "source_total_slides": (o.get("source") or {}).get("total_source_slides")
                if isinstance(o.get("source"), dict) else None,
                "source_kind": (o.get("source") or {}).get("kind") if isinstance(o.get("source"), dict) else None}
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
    ap.add_argument("--ground", default="", help="论文 ground.json；用于 must_keep 的页数/事实核对")
    ap.add_argument("--case", default="")
    ap.add_argument("--sources", default="")
    ap.add_argument("--uncertainty-file", default="")
    ap.add_argument("--outline", default="")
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
    ground = load(args.ground)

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
    res["uncertainty"] = dedupe(items)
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
                     ("template_report", args.template_report)):
        if val and os.path.exists(val):
            arts[key] = os.path.abspath(val)
    if sources:
        for inp in sources.get("inputs", []) if isinstance(sources, dict) else []:
            role = inp.get("role")
            if role in ("template", "starting_deck", "paper_pdf", "case") and inp.get("path"):
                key = "paper_pdf" if role == "paper_pdf" else role
                if not arts.get(key):
                    arts[key] = inp["path"]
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
        req = oc.get("required_files")
        existing_req, missing_req = [], []
        if isinstance(req, list):
            known = {
                "result.json": args.result,
                "outline.json": args.outline or arts.get("outline"),
                "slides_evidence_map.json": arts.get("evidence_map_json"),
                "slides_evidence_map.csv": arts.get("evidence_map_csv"),
                "layout_report.json": arts.get("layout_report"),
                "render_check.json": arts.get("render_check"),
                "template_inheritance.json": arts.get("template_inheritance"),
                "template_report.json": arts.get("template_report"),
            }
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
                    elif ext in (".json", ".csv"):
                        cand = known.get(os.path.basename(rel))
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

        contract_deck = next((x for x in existing_req if x.lower().endswith(".pptx")), None)
        contract_preview = next((x for x in existing_req if x.lower().endswith(".pdf")), None)
        if isinstance(req, list):
            res["required_files"] = existing_req
            res["missing_required_files"] = missing_req
            # 外部预览/补文件后重跑 finalize：旧的“required_files missing”不保留，按当前实际重算
            res["uncertainty"] = [x for x in norm_uncertainty(res.get("uncertainty"))
                                  if not str(x.get("detail", "")).startswith("required_files missing:")]
            if missing_req:
                res.setdefault("uncertainty", []).append(
                    {"category": "material_missing",
                     "detail": "required_files missing: %s" % ", ".join(missing_req)})
        for k in ("deck", "slides", "pptx", "presentation"):
            if k in oc:
                res[k] = contract_deck or _rel(final_deck)
        if "preview" in oc:
            res["preview"] = contract_preview or _rel(preview_pdf)
        if "preview_pdf" in oc:
            res["preview_pdf"] = _rel(preview_pdf)
        if "preview_png" in oc:
            png = arts.get("preview_png") or (res.get("render") or {}).get("png") or []
            res["preview_png"] = [_rel(p) for p in png if os.path.exists(p)] or []
        if "outline" in oc:
            res["outline"] = _rel(args.outline or arts.get("outline"))
        if "evidence_map" in oc or "evidence_map_json" in oc:
            val = _rel(arts.get("evidence_map_json"))
            for k in ("evidence_map", "evidence_map_json"):
                if k in oc:
                    res[k] = val
        if "evidence_map_csv" in oc:
            res["evidence_map_csv"] = _rel(arts.get("evidence_map_csv"))
        if "result" in oc or "result_json" in oc:
            val = _rel(args.result)
            for k in ("result", "result_json"):
                if k in oc:
                    res[k] = val
        if "report" in oc or "markdown" in oc or "md" in oc:
            for k in ("report", "markdown", "md"):
                if k in oc:
                    res[k] = None
            notes.append("report/markdown requested but this Skill produces no separate markdown report; set to null")
        if "must_keep" in oc:
            o = load(args.outline or arts.get("outline")) or {}
            slides = o.get("slides", []) if isinstance(o, dict) else []
            dst = deck_stats(final_deck) if final_deck and os.path.exists(final_deck) else {}
            g = ground or {}
            st = (lint or {}).get("stats", {}) if lint else {}
            figs = sum(1 for s in slides if s.get("type") == "figure" or s.get("image") or s.get("images"))
            tabs = sum(1 for s in slides if s.get("type") == "table" or s.get("table"))
            res["must_keep"] = {
                "paper_pdf": (os.path.abspath(arts.get("paper_pdf"))
                              if arts.get("paper_pdf") and os.path.exists(arts.get("paper_pdf")) else None),
                "paper_pages": len(g.get("pages", [])) if isinstance(g, dict) else None,
                "slides": dst.get("slides"),
                "notes_pages": dst.get("notes_pages"),
                "evidence_slides": (res.get("selfcheck") or {}).get("evidence_slides"),
                "quotes": ("%d/%d" % (st.get("quotes_verified", 0), st.get("quotes", 0))) if st else None,
                "numbers": ("%d/%d" % (st.get("numbers_traceable", 0), st.get("numbers_checked", 0))) if st else None,
                "figures": figs if slides else None,
                "tables": tabs if slides else None,
                "template_inheritance": (res.get("selfcheck") or {}).get("template_inheritance"),
                "render_check": (res.get("selfcheck") or {}).get("render_check"),
            }
        known_keys = {"deck", "slides", "pptx", "presentation", "preview", "preview_pdf", "preview_png",
                      "outline", "evidence_map", "evidence_map_json", "evidence_map_csv",
                      "result", "result_json", "report", "markdown", "md",
                      "required_files", "missing_required_files", "must_keep", "output_contract"}
        for k in oc:
            if k in known_keys:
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
        # 把复制出来的必需文件也列进 deliverables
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
