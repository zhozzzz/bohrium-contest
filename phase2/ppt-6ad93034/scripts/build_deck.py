#!/usr/bin/env python3
"""build_deck.py — 把通过 lint 的页级大纲建成"可编辑 + 可讲解 + 可追溯"的学术 PPT。

用法:
  python scripts/build_deck.py --outline work/outline.json --ground work/ground/ground.json \
      --out out/paper_slides.pptx [--template template.pptx] [--deck starting_deck.pptx] \
      [--preview-dir out/preview] [--result out/result.json] [--case /input/case.json]

行为:
  * 给了 --template：用模板自带的母版/版式（标题页/内容页/图片页按占位符类型自动挑选），
    不改母版、不覆盖配色；给了 --deck（起始稿）：以它为底（保留其母版），清空旧页后重建。
  * 每页正文第一段是"页级主张"（加粗），下面才是 ≤5 条要点（挂在主张下，层级 1）。
  * 讲稿写进备注（notes），不放到页面文字里。
  * 页脚小字写 "p<N> · Fig. X" 证据锚（shape 名 EVIDENCE_FOOTER，自检时不当作内容）。
  * 有 LibreOffice 就导出 PDF + pdftoppm 出 PNG 预览；没有就如实记录 render.unavailable。

退出码: 0 成功；3 输入缺失；4 建稿失败（python-pptx 不可用等，会写 partial result）。
"""
import argparse
import csv
import json
import os
import shutil
import subprocess
import sys

try:
    from pptx import Presentation  # type: ignore
    from pptx.util import Inches, Pt, Emu  # type: ignore
    from pptx.dml.color import RGBColor  # type: ignore
    HAVE_PPTX = True
except Exception:  # noqa: BLE001
    HAVE_PPTX = False

EVIDENCE_TYPES = {"figure", "table"}
GRAY = (0x80, 0x80, 0x80) if HAVE_PPTX else (0, 0, 0)


def find_soffice():
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    for c in (r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
              "/usr/bin/soffice", "/usr/lib/libreoffice/program/soffice",
              "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if os.path.exists(c):
            return c
    return None


def ph_kind(ph):
    """把占位符类型归一成 title/body/pic/table/none。"""
    name = str(ph.placeholder_format.type).upper()
    if "CENTER_TITLE" in name or "TITLE" in name and "SUB" not in name:
        return "title"
    if "SUBTITLE" in name:
        return "subtitle"
    if "PICTURE" in name:
        return "pic"
    if "TABLE" in name:
        return "table"
    if "BODY" in name or "OBJECT" in name:
        return "body"
    return "none"


def layout_kinds(layout):
    return [ph_kind(ph) for ph in layout.placeholders]


def pick_layout(prs, want, optional=()):
    """按占位符类型挑选最贴近的版式。want/optional 是 kind 列表。"""
    best, best_score = None, -10 ** 9
    for lo in prs.slide_layouts:
        ks = layout_kinds(lo)
        score = 0
        ok = True
        for w in want:
            c = ks.count(w)
            if c:
                score += 3 - 2 * (c - 1)  # 同类型占位符多于一个会带来空的占位符
            else:
                ok = False
        if not ok:
            continue
        for o in optional:
            if o in ks:
                score += 1
        # 不想要的内容型占位符扣分，避免选到复杂版式（Two Content / Comparison 等）
        score -= 2 * sum(1 for k in ks if k in ("body", "pic", "table") and k not in want)
        if score > best_score:
            best, best_score = lo, score
    return best


def drop_all_slides(prs):
    xml_slides = prs.slides._sldIdLst
    for sldId in list(xml_slides):
        rId = sldId.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        prs.part.drop_rel(rId)
        xml_slides.remove(sldId)


def set_bullets(tf, claim, bullets, body_size):
    tf.clear()
    first = tf.paragraphs[0]
    first.text = claim
    first.level = 0
    if first.runs:
        first.runs[0].font.bold = True
        first.runs[0].font.size = Pt(body_size)
    for b in bullets:
        p = tf.add_paragraph()
        p.text = b
        p.level = 1
        if p.runs:
            p.runs[0].font.size = Pt(max(12, body_size - 4))
    return tf


def add_footer(slide, refs, prs):
    if not refs:
        return
    txt = " · ".join(refs)
    w, h = prs.slide_width, prs.slide_height
    box = slide.shapes.add_textbox(int(w * 0.62), int(h * 0.93), int(w * 0.36), int(h * 0.055))
    box.name = "EVIDENCE_FOOTER"
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = txt
    p.alignment = 3  # right
    if p.runs:
        p.runs[0].font.size = Pt(9)
        p.runs[0].font.color.rgb = RGBColor(*GRAY)


def add_caption(slide, text, prs):
    w, h = prs.slide_width, prs.slide_height
    box = slide.shapes.add_textbox(int(w * 0.05), int(h * 0.84), int(w * 0.9), int(h * 0.08))
    box.name = "FIG_CAPTION"
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    if p.runs:
        p.runs[0].font.size = Pt(11)
        p.runs[0].font.italic = True
        p.runs[0].font.color.rgb = RGBColor(*GRAY)


def add_table(slide, spec, prs):
    cols = spec.get("columns", [])
    rows = spec.get("rows", [])
    if not cols or not rows:
        return False
    nr, nc = len(rows) + 1, len(cols)
    w, h = prs.slide_width, prs.slide_height
    shape = slide.shapes.add_table(nr, nc, int(w * 0.06), int(h * 0.30), int(w * 0.88), int(h * 0.55))
    tbl = shape.table
    for j, c in enumerate(cols):
        tbl.cell(0, j).text = str(c)
    for i, r in enumerate(rows):
        for j in range(nc):
            tbl.cell(i + 1, j).text = str(r[j]) if j < len(r) else ""
    return True


def build(outline, ground, out_path, template, deck, preview_dir, outline_dir):
    prs = Presentation(template if template else deck) if (template or deck) else Presentation()
    if not template and deck:
        drop_all_slides(prs)

    title_layout = pick_layout(prs, ["title"], optional=["subtitle"])
    content_layout = pick_layout(prs, ["title", "body"]) or pick_layout(prs, ["title"])
    pic_layout = pick_layout(prs, ["title", "pic"]) or content_layout
    table_layout = pick_layout(prs, ["title", "table"]) or content_layout
    section_layout = None
    for lo in prs.slide_layouts:
        if layout_kinds(lo).count("title") >= 1 and not any(k in ("body", "pic", "table") for k in layout_kinds(lo)):
            section_layout = lo
            break
    section_layout = section_layout or title_layout

    notes_missing = []
    image_missing = []
    for s in outline.get("slides", []):
        stype = s.get("type", "claim")
        title = s.get("title", "")
        claim = s.get("claim", "")
        bullets = s.get("bullets", []) or []
        notes = s.get("notes", "")
        ev = s.get("evidence", []) or []
        refs = [("%s p%s" % (e.get("ref", ""), e.get("page", ""))).strip() for e in ev]

        if stype == "title":
            lay = title_layout
        elif stype == "section":
            lay = section_layout
        elif stype == "figure":
            lay = pic_layout
        elif stype == "table":
            lay = table_layout
        else:
            lay = content_layout
        slide = prs.slides.add_slide(lay)

        # 标题
        if slide.shapes.title is not None:
            slide.shapes.title.text = title
        # 副标题（封面）
        if stype == "title":
            for ph in slide.placeholders:
                if ph_kind(ph) == "subtitle":
                    ph.text = claim
                    break
            if bullets:
                w, h = prs.slide_width, prs.slide_height
                tb = slide.shapes.add_textbox(int(w * 0.12), int(h * 0.62), int(w * 0.76), int(h * 0.22))
                tb.name = "TITLE_BULLETS"
                tf = tb.text_frame
                tf.word_wrap = True
                for i, b in enumerate(bullets):
                    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    p.text = b
                    if p.runs:
                        p.runs[0].font.size = Pt(16)
            if notes:
                slide.notes_slide.notes_text_frame.text = notes
            else:
                notes_missing.append(s.get("id"))
            add_footer(slide, refs[:2], prs)
            continue

        # 正文（claim + bullets）
        body_ph = None
        pic_ph = None
        for ph in slide.placeholders:
            k = ph_kind(ph)
            if k == "body" and body_ph is None:
                body_ph = ph
            if k == "pic" and pic_ph is None:
                pic_ph = ph

        # 版式里多余的正文/图片占位符直接删掉，避免交付件里留下空的 "Click to add text"
        body_el = body_ph._element if body_ph is not None else None
        pic_el = pic_ph._element if pic_ph is not None else None
        for ph in list(slide.placeholders):
            k = ph_kind(ph)
            if (k == "body" and ph._element is not body_el) or (k == "pic" and ph._element is not pic_el):
                try:
                    ph._element.getparent().remove(ph._element)
                except Exception:  # noqa: BLE001
                    pass

        size = 20 if len(bullets) <= 3 else (18 if len(bullets) == 4 else 16)
        if stype not in EVIDENCE_TYPES:
            if body_ph is not None:
                set_bullets(body_ph.text_frame, claim, bullets, size)
            elif bullets or claim:
                # 版式没有正文占位符：退化为一个常规文本框
                w, h = prs.slide_width, prs.slide_height
                tb = slide.shapes.add_textbox(int(w * 0.06), int(h * 0.22), int(w * 0.88), int(h * 0.66))
                tb.name = "BODY_FALLBACK"
                set_bullets(tb.text_frame, claim, bullets, size)
        else:
            # 图 / 表页：把 claim 写进正文占位符，图片/表格另放
            if body_ph is not None and stype == "figure":
                body_ph.text_frame.clear()
                p0 = body_ph.text_frame.paragraphs[0]
                p0.text = claim
                if p0.runs:
                    p0.runs[0].font.bold = True
                    p0.runs[0].font.size = Pt(16)
                    p0.runs[0].font.color.rgb = RGBColor(*GRAY)
                # 占位符缩到顶部一条，给图片腾位置
                try:
                    body_ph.top = int(prs.slide_height * 0.155)
                    body_ph.height = int(prs.slide_height * 0.085)
                except Exception:  # noqa: BLE001
                    pass
            if stype == "figure":
                img = s.get("image")
                if img:
                    cand = img if os.path.isabs(img) else os.path.join(outline_dir, img)
                    if os.path.exists(cand):
                        if pic_ph is not None:
                            pic_ph.insert_picture(cand)
                        else:
                            w, h = prs.slide_width, prs.slide_height
                            slide.shapes.add_picture(cand, int(w * 0.08), int(h * 0.25),
                                                     width=int(w * 0.84), height=int(h * 0.56))
                    else:
                        image_missing.append({"slide": s.get("id"), "image": img})
            if stype == "table":
                ok = add_table(slide, s.get("table", {}), prs)
                if not ok:
                    if body_ph is not None:
                        set_bullets(body_ph.text_frame, claim, bullets, size)

        cap = s.get("caption") or ""
        if stype in EVIDENCE_TYPES and cap:
            add_caption(slide, cap, prs)
        add_footer(slide, refs[:2], prs)

        if notes:
            slide.notes_slide.notes_text_frame.text = notes
        else:
            notes_missing.append(s.get("id"))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    prs.save(out_path)

    # 预览渲染
    render = {"pdf": None, "png": [], "engine": None, "unavailable_reason": None}
    soffice = find_soffice()
    if preview_dir and soffice:
        os.makedirs(preview_dir, exist_ok=True)
        try:
            subprocess.run([soffice, "--headless", "--norestore", "--convert-to", "pdf",
                            "--outdir", preview_dir, out_path],
                           capture_output=True, timeout=300)
            pdf = os.path.join(preview_dir, os.path.splitext(os.path.basename(out_path))[0] + ".pdf")
            if os.path.exists(pdf):
                render["pdf"] = pdf
                render["engine"] = "libreoffice"
                pdftoppm = shutil.which("pdftoppm")
                if pdftoppm:
                    prefix = os.path.join(preview_dir, "slide")
                    subprocess.run([pdftoppm, "-png", "-r", "72", pdf, prefix],
                                   capture_output=True, timeout=300)
                    render["png"] = sorted(
                        os.path.join(preview_dir, f) for f in os.listdir(preview_dir)
                        if f.startswith("slide") and f.endswith(".png"))
            else:
                render["unavailable_reason"] = "soffice_convert_failed"
        except Exception as e:  # noqa: BLE001
            render["unavailable_reason"] = "render_error:%s" % e
    elif preview_dir:
        render["unavailable_reason"] = "soffice_not_found"

    return {"render": render, "notes_missing": notes_missing, "image_missing": image_missing}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outline", required=True)
    ap.add_argument("--ground", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default="")
    ap.add_argument("--deck", default="")
    ap.add_argument("--preview-dir", default="")
    ap.add_argument("--result", default="")
    ap.add_argument("--case", default="")
    args = ap.parse_args()

    for p in (args.outline, args.ground):
        if not os.path.exists(p):
            print("INPUT_MISSING: %s" % p)
            sys.exit(3)

    outline = json.load(open(args.outline, encoding="utf-8-sig"))
    ground = json.load(open(args.ground, encoding="utf-8-sig"))
    case_id = outline.get("case_id")
    if args.case and os.path.exists(args.case):
        try:
            cj = json.load(open(args.case, encoding="utf-8-sig"))
            case_id = case_id or cj.get("case_id") or cj.get("id")
        except Exception:  # noqa: BLE001
            pass

    result = {"case_id": case_id, "status": "failed", "slide_count": len(outline.get("slides", [])),
              "artifacts": {}, "render": {}, "uncertainty": [], "change_log": []}
    if not HAVE_PPTX:
        result["uncertainty"].append("python-pptx not importable: deck not built")
        result["change_log"].append("build_deck: python-pptx unavailable; tried import pptx -> failed")
        if args.result:
            json.dump(result, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("PPTX_UNAVAILABLE")
        sys.exit(4)

    info = build(outline, ground, args.out, args.template or None, args.deck or None,
                 args.preview_dir or None, os.path.dirname(os.path.abspath(args.outline)))
    render = info["render"]

    # 证据映射表
    emap = []
    for s in outline.get("slides", []):
        for e in s.get("evidence", []) or []:
            emap.append({"slide": s.get("id"), "slide_title": s.get("title", ""),
                         "page": e.get("page"), "kind": e.get("kind", ""),
                         "ref": e.get("ref", ""), "quote": e.get("quote", "")})
    base = os.path.splitext(args.out)[0]
    emap_json = base + "_evidence_map.json"
    emap_csv = base + "_evidence_map.csv"
    json.dump(emap, open(emap_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(emap_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["slide", "slide_title", "page", "kind", "ref", "quote"])
        w.writeheader()
        for r in emap:
            w.writerow(r)

    status = "success"
    if info["notes_missing"] or info["image_missing"] or not render.get("pdf"):
        status = "partial"
    result.update({
        "status": status,
        "artifacts": {"deck_pptx": os.path.abspath(args.out),
                      "preview_pdf": render.get("pdf"),
                      "preview_png": render.get("png", [])[:20],
                      "evidence_map_json": os.path.abspath(emap_json),
                      "evidence_map_csv": os.path.abspath(emap_csv),
                      "outline": os.path.abspath(args.outline)},
        "render": render,
        "uncertainty": ([{"notes_missing": info["notes_missing"]}] if info["notes_missing"] else [])
                       + ([{"image_missing": info["image_missing"]}] if info["image_missing"] else []),
        "change_log": ["build_deck: slides=%d template=%s deck=%s"
                       % (len(outline.get("slides", [])), bool(args.template), bool(args.deck))],
    })
    if args.result:
        os.makedirs(os.path.dirname(os.path.abspath(args.result)) or ".", exist_ok=True)
        json.dump(result, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("result ->", args.result)

    print("built:", args.out, "| slides:", len(outline.get("slides", [])),
          "| render_pdf:", bool(render.get("pdf")), "| status:", status)
    sys.exit(0)


if __name__ == "__main__":
    main()
