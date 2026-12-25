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
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

try:
    from pptx import Presentation  # type: ignore
    from pptx.util import Inches, Pt, Emu  # type: ignore
    from pptx.dml.color import RGBColor  # type: ignore
    HAVE_PPTX = True
except Exception:  # noqa: BLE001
    HAVE_PPTX = False

EVIDENCE_TYPES = {"figure", "table"}
GRAY = (0x80, 0x80, 0x80) if HAVE_PPTX else (0, 0, 0)


def find_office_backend():
    """找真实 Office 渲染后端。返回 {cmd, kind} 或 None。

    依次看：环境变量 OFFICE_RENDERER / SOFFICE_PATH -> PATH 里的 soffice/libreoffice/lowriter/
    unoconv -> 常见安装路径。只返回"能被实际执行"的可执行文件；不猜、不假装。
    """
    names = ("soffice", "libreoffice", "lowriter", "unoconv")
    env = (os.environ.get("OFFICE_RENDERER") or os.environ.get("SOFFICE_PATH") or "").strip()
    cands = []
    if env:
        cands.append(env)
    for name in names:
        p = shutil.which(name)
        if p:
            cands.append(p)
    cands += [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        r"C:\Program Files\OpenOffice\program\soffice.exe",
        "/usr/bin/soffice", "/usr/local/bin/soffice", "/usr/lib/libreoffice/program/soffice",
        "/opt/libreoffice/program/soffice", "/opt/libreoffice7.6/program/soffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]
    for c in cands:
        if c and os.path.exists(c):
            base = os.path.basename(c).lower()
            kind = "unoconv" if "unoconv" in base else "soffice"
            return {"cmd": c, "kind": kind}
    return None


def backend_version(backend):
    try:
        cp = subprocess.run([backend["cmd"], "--version"], capture_output=True, timeout=30)
        out = (cp.stdout or b"") + (cp.stderr or b"")
        line = out.decode("utf-8", "replace").strip().splitlines()
        return line[0][:120] if line else ""
    except Exception:  # noqa: BLE001
        return ""


def render_preview(pptx_path, preview_dir, render, backend):
    """用真实后端导出 PDF + 逐页 PNG；失败时把原因写进 render，不冒称成功。"""
    if not backend:
        render["unavailable_reason"] = "office_backend_not_found"
        return render
    if backend["kind"] not in ("soffice", "unoconv"):
        render["unavailable_reason"] = "unsupported_office_backend:%s" % backend["cmd"]
        return render
    render["engine"] = os.path.basename(backend["cmd"])
    render["engine_path"] = backend["cmd"]
    render["engine_version"] = backend_version(backend)
    os.makedirs(preview_dir, exist_ok=True)
    t0 = time.time()
    attempts = []
    if backend["kind"] == "soffice":
        attempts.append([backend["cmd"], "--headless", "--norestore", "--convert-to", "pdf",
                         "--outdir", preview_dir, pptx_path])
        if os.name != "nt":
            prof = os.path.join(preview_dir, ".lo_profile")
            attempts.append([backend["cmd"], "--headless", "--norestore",
                             "-env:UserInstallation=file://" + os.path.abspath(prof),
                             "--convert-to", "pdf", "--outdir", preview_dir, pptx_path])
    else:
        attempts.append([backend["cmd"], "-f", "pdf", "-o", preview_dir, pptx_path])
    pdf = os.path.join(preview_dir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
    last_err = ""
    for cmd in attempts:
        try:
            cp = subprocess.run(cmd, capture_output=True, timeout=180)
            last_err = ((cp.stdout or b"") + (cp.stderr or b"")).decode("utf-8", "replace")[-600:]
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
        if os.path.exists(pdf) and os.path.getsize(pdf) > 0:
            break
    if not os.path.exists(pdf) or os.path.getsize(pdf) == 0:
        render["unavailable_reason"] = "office_convert_failed:%s" % last_err.replace("\n", " ")[:300]
        return render
    render["pdf"] = pdf
    render["pdf_bytes"] = os.path.getsize(pdf)
    try:
        render["pdf_sha256"] = hashlib.sha256(open(pdf, "rb").read()).hexdigest()
    except Exception:  # noqa: BLE001
        pass

    pngs = []
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        prefix = os.path.join(preview_dir, "slide")
        try:
            subprocess.run([pdftoppm, "-png", "-r", "100", pdf, prefix],
                           capture_output=True, timeout=180)
            pngs = sorted(os.path.join(preview_dir, f) for f in os.listdir(preview_dir)
                          if f.startswith("slide") and f.endswith(".png"))
            if pngs:
                render["png_renderer"] = "pdftoppm"
        except Exception:  # noqa: BLE001
            pass
    if not pngs:
        try:
            import fitz  # type: ignore
            doc = fitz.open(pdf)
            for i, page in enumerate(doc, 1):
                pix = page.get_pixmap(dpi=100)
                p = os.path.join(preview_dir, "slide-%02d.png" % i)
                pix.save(p)
                pngs.append(p)
            if pngs:
                render["png_renderer"] = "PyMuPDF"
        except Exception:  # noqa: BLE001
            pass
    render["png"] = pngs
    try:
        if len(pngs) >= 2:
            render["page_count"] = len(pngs)
        else:
            from pypdf import PdfReader  # type: ignore
            render["page_count"] = len(PdfReader(pdf).pages)
    except Exception:  # noqa: BLE001
        pass
    render["elapsed_s"] = round(time.time() - t0, 2)
    return render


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


def layout_ok(layout, stype):
    ks = layout_kinds(layout)
    if stype in ("title", "section"):
        return "title" in ks
    if stype == "figure":
        return "title" in ks and ("pic" in ks or "body" in ks)
    if stype == "table":
        return "title" in ks and ("table" in ks or "body" in ks)
    return "title" in ks and "body" in ks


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


def place_fitted_picture(slide, path, left, top, width, height):
    """在给定框内等比放置图片（不拉伸、不裁切，居中留白）。"""
    pic = slide.shapes.add_picture(path, int(left), int(top))
    try:
        iw, ih = pic.image.size
    except Exception:  # noqa: BLE001
        return pic
    if not iw or not ih:
        return pic
    scale = min(width / iw, height / ih)
    w, h = int(iw * scale), int(ih * scale)
    pic.width, pic.height = w, h
    pic.left = int(left + (width - w) / 2)
    pic.top = int(top + (height - h) / 2)
    return pic


def place_picture_grid(slide, paths, left, top, width, height):
    """多图等比排成 1×N 或 2×N 网格；每张图保持原始宽高比。"""
    n = len(paths)
    cols = 1 if n == 1 else 2
    rows = (n + cols - 1) // cols
    gap = int(width * 0.02)
    cw = (width - gap * (cols - 1)) // cols
    ch = (height - gap * (rows - 1)) // rows
    for i, p in enumerate(paths):
        r, c = divmod(i, cols)
        place_fitted_picture(slide, p, left + c * (cw + gap), top + r * (ch + gap), cw, ch)


def shrink_body_to_top(body_ph, prs):
    """兜底放图/表时，把正文占位符收成一条（保持原 left/top/width），返回它的底边。"""
    if body_ph is None:
        return int(prs.slide_height * 0.20)
    try:
        left, top, width = body_ph.left, body_ph.top, body_ph.width
        height = int(prs.slide_height * 0.085)
        body_ph.left = left
        body_ph.top = top
        body_ph.width = width
        body_ph.height = height
        return top + height
    except Exception:  # noqa: BLE001
        return int(prs.slide_height * 0.20)


def add_table(slide, spec, prs, box=None):
    cols = spec.get("columns", [])
    rows = spec.get("rows", [])
    if not cols or not rows:
        return False
    nr, nc = len(rows) + 1, len(cols)
    w, h = prs.slide_width, prs.slide_height
    left, top, width, height = box or (int(w * 0.05), int(h * 0.24), int(w * 0.90), int(h * 0.60))
    shape = slide.shapes.add_table(nr, nc, int(left), int(top), int(width), int(height))
    tbl = shape.table
    for j in range(nc):
        tbl.columns[j].width = int(width / nc)
    for r in range(nr):
        tbl.rows[r].height = int(height / nr)
    for j, c in enumerate(cols):
        cell = tbl.cell(0, j)
        cell.text = str(c)
        for p in cell.text_frame.paragraphs:
            for run in p.runs:
                run.font.size = Pt(12)
                run.font.bold = True
    for i, r in enumerate(rows):
        for j in range(nc):
            cell = tbl.cell(i + 1, j)
            cell.text = str(r[j]) if j < len(r) else ""
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(11)
    for row in tbl.rows:
        for cell in row.cells:
            try:
                cell.margin_left = cell.margin_right = int(w * 0.006)
                cell.margin_top = cell.margin_bottom = int(h * 0.008)
            except Exception:  # noqa: BLE001
                pass
    return True


def build(outline, ground, out_path, template, deck, preview_dir, outline_dir, keep_template_slides=False):
    prs = Presentation(template if template else deck) if (template or deck) else Presentation()
    dropped_template_slides = 0
    if template and not keep_template_slides and len(prs.slides) > 0:
        dropped_template_slides = len(prs.slides)
        drop_all_slides(prs)
    if not template and deck:
        drop_all_slides(prs)

    layouts = list(prs.slide_layouts)
    if not layouts:
        raise RuntimeError("target template/presentation has no slide layouts")
    fallback_layout = layouts[0]
    title_layout = pick_layout(prs, ["title"], optional=["subtitle"]) or fallback_layout
    content_layout = pick_layout(prs, ["title", "body"]) or pick_layout(prs, ["title"]) or title_layout
    pic_layout = pick_layout(prs, ["title", "pic"]) or content_layout
    table_layout = pick_layout(prs, ["title", "table"]) or content_layout
    section_layout = None
    for lo in prs.slide_layouts:
        if re.search(r"(section|章节|过渡|divider)", lo.name or "", re.I):
            section_layout = lo
            break
    if section_layout is None:
        for lo in prs.slide_layouts:
            if layout_kinds(lo).count("title") >= 1 and not any(
                    k in ("body", "pic", "table") for k in layout_kinds(lo)):
                section_layout = lo
                break
    section_layout = section_layout or title_layout
    layout_by_name = {lo.name: lo for lo in prs.slide_layouts}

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

        lay = None
        preferred = str(((s.get("source") or {}).get("layout")) or "")
        if preferred and preferred in layout_by_name and layout_ok(layout_by_name[preferred], stype):
            lay = layout_by_name[preferred]
        if lay is None:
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
        table_ph = None
        for ph in slide.placeholders:
            k = ph_kind(ph)
            if k == "body" and body_ph is None:
                body_ph = ph
            if k == "pic" and pic_ph is None:
                pic_ph = ph
            if k == "table" and table_ph is None:
                table_ph = ph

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
            # 图 / 表页：claim 写进正文占位符；正文占位符保持模板给它的位置（图注区/正文区）
            if body_ph is not None:
                body_ph.text_frame.clear()
                p0 = body_ph.text_frame.paragraphs[0]
                p0.text = claim
                if p0.runs:
                    p0.runs[0].font.bold = True
                    p0.runs[0].font.size = Pt(14)
                    p0.runs[0].font.color.rgb = RGBColor(*GRAY)
            if stype == "figure":
                imgs = list(s.get("images") or [])
                if s.get("image") and s.get("image") not in imgs:
                    imgs.insert(0, s.get("image"))
                cands = []
                for img in imgs:
                    cand = img if os.path.isabs(img) else os.path.join(outline_dir, img)
                    if os.path.exists(cand):
                        cands.append(cand)
                    else:
                        image_missing.append({"slide": s.get("id"), "image": img})
                if cands:
                    if pic_ph is not None:
                        box = (pic_ph.left, pic_ph.top, pic_ph.width, pic_ph.height)
                        if len(cands) == 1:
                            # 在模板的图片占位符内等比放整张图（insert_picture 会裁切，这里先取消裁切再收进框）
                            pic = pic_ph.insert_picture(cands[0])
                            try:
                                pic.crop_left = pic.crop_right = pic.crop_top = pic.crop_bottom = 0.0
                                iw, ih = pic.image.size
                                scale = min(box[2] / iw, box[3] / ih)
                                w, h = int(iw * scale), int(ih * scale)
                                pic.width, pic.height = w, h
                                pic.left = int(box[0] + (box[2] - w) / 2)
                                pic.top = int(box[1] + (box[3] - h) / 2)
                            except Exception:  # noqa: BLE001
                                pass
                        else:
                            # 多图：删掉图片占位符，在它原来的框内排网格
                            try:
                                pic_ph._element.getparent().remove(pic_ph._element)
                            except Exception:  # noqa: BLE001
                                pass
                            place_picture_grid(slide, cands, box[0], box[1], box[2], box[3])
                    else:
                        # 模板没有图片占位符：正文收成顶部一条，在正文区等比排网格
                        body_bottom = shrink_body_to_top(body_ph, prs)
                        w, h = prs.slide_width, prs.slide_height
                        grid_top = body_bottom + int(h * 0.04)
                        place_picture_grid(slide, cands, int(w * 0.06), grid_top,
                                           int(w * 0.88), int(h * 0.86) - grid_top)
            if stype == "table":
                if table_ph is not None:
                    box = (table_ph.left, table_ph.top, table_ph.width, table_ph.height)
                    try:
                        table_ph._element.getparent().remove(table_ph._element)
                    except Exception:  # noqa: BLE001
                        pass
                    ok = add_table(slide, s.get("table", {}), prs, box=box)
                else:
                    body_bottom = shrink_body_to_top(body_ph, prs)
                    w, h = prs.slide_width, prs.slide_height
                    table_top = body_bottom + int(h * 0.04)
                    ok = add_table(slide, s.get("table", {}), prs,
                                   box=(int(w * 0.06), table_top, int(w * 0.88),
                                        int(h * 0.86) - table_top))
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

    # 预览渲染（真实 Office 后端；没有就如实记录，不假装）
    render = {"pdf": None, "png": [], "engine": None, "unavailable_reason": None}
    if preview_dir:
        render_preview(out_path, preview_dir, render, find_office_backend())

    return {"render": render, "notes_missing": notes_missing, "image_missing": image_missing,
            "dropped_template_slides": dropped_template_slides}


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
    ap.add_argument("--keep-template-slides", action="store_true",
                    help="保留模板里已有的示例页（默认先清空再按大纲重建，清空数量会写进 change_log）")
    args = ap.parse_args()

    for p in (args.outline, args.ground):
        if not os.path.exists(p):
            print("INPUT_MISSING: %s" % p)
            sys.exit(3)

    outline = json.load(open(args.outline, encoding="utf-8"))
    ground = json.load(open(args.ground, encoding="utf-8"))
    case_id = outline.get("case_id")
    if args.case and os.path.exists(args.case):
        try:
            cj = json.load(open(args.case, encoding="utf-8-sig"))
            cid = cj.get("case_id") or cj.get("caseId") or cj.get("caseID") or cj.get("id")
            if cid:
                case_id = cid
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

    try:
        info = build(outline, ground, args.out, args.template or None, args.deck or None,
                     args.preview_dir or None, os.path.dirname(os.path.abspath(args.outline)),
                     keep_template_slides=args.keep_template_slides)
    except Exception as e:  # noqa: BLE001
        result["status"] = "failed"
        result["uncertainty"].append({"category": "run_failed", "detail": "build failed: %s" % e})
        result["change_log"].append("build_deck: exception %s" % e)
        if args.result:
            os.makedirs(os.path.dirname(os.path.abspath(args.result)) or ".", exist_ok=True)
            json.dump(result, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("BUILD_FAILED:", e)
        sys.exit(4)
    render = info["render"]

    # 证据映射表
    emap = []
    for s in outline.get("slides", []):
        for e in s.get("evidence", []) or []:
            emap.append({"slide": s.get("id"), "slide_title": s.get("title", ""),
                         "page": e.get("page"), "kind": e.get("kind", ""),
                         "ref": e.get("ref", ""), "quote": e.get("quote", ""),
                         "source": e.get("source", "")})
    base = os.path.splitext(args.out)[0]
    emap_json = base + "_evidence_map.json"
    emap_csv = base + "_evidence_map.csv"
    json.dump(emap, open(emap_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(emap_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["slide", "slide_title", "page", "kind", "ref", "quote", "source"])
        w.writeheader()
        for r in emap:
            w.writerow(r)

    status = "success"
    if info["notes_missing"] or info["image_missing"] or not render.get("pdf"):
        status = "partial"
    uncertainty = []
    if info["notes_missing"]:
        uncertainty.append({"category": "cannot_judge", "detail": "slides missing notes: %s" % info["notes_missing"][:20]})
    if info["image_missing"]:
        uncertainty.append({"category": "material_missing", "detail": "image paths not found: %s" % info["image_missing"][:10]})
    if not render.get("pdf"):
        uncertainty.append({"category": "run_failed",
                            "detail": "office preview not rendered: %s" % (render.get("unavailable_reason") or "no preview dir")})
    try:
        deck_sha = hashlib.sha256(open(args.out, "rb").read()).hexdigest()
    except Exception:  # noqa: BLE001
        deck_sha = None
    try:
        prs2 = Presentation(args.out)
        slide_size = [round(prs2.slide_width / 914400.0, 3), round(prs2.slide_height / 914400.0, 3)]
    except Exception:  # noqa: BLE001
        slide_size = None
    result.update({
        "status": status,
        "artifacts": {"deck_pptx": os.path.abspath(args.out),
                      "preview_pdf": render.get("pdf"),
                      "preview_png": render.get("png", []),
                      "evidence_map_json": os.path.abspath(emap_json),
                      "evidence_map_csv": os.path.abspath(emap_csv),
                      "outline": os.path.abspath(args.outline),
                      "template": os.path.abspath(args.template) if args.template else None,
                      "starting_deck": os.path.abspath(args.deck) if args.deck else None},
        "render": render,
        "deck_sha256": deck_sha,
        "slide_size_in": slide_size,
        "slide_count": len(outline.get("slides", [])),
        "uncertainty": uncertainty,
        "change_log": ["build_deck: slides=%d template=%s deck=%s render_pdf=%s render_engine=%s"
                       % (len(outline.get("slides", [])), bool(args.template), bool(args.deck),
                          bool(render.get("pdf")), render.get("engine"))]
                      + (["template had %d sample slide(s); cleared before rebuilding (master/layout/theme untouched)"
                          % info["dropped_template_slides"]] if info["dropped_template_slides"] else []),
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
