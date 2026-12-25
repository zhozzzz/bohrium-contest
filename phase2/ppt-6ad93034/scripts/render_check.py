#!/usr/bin/env python3
"""render_check.py — 把导出的 PDF 与 pptx 逐页对照，记录"导出件是否与源文件一致"。

检查:
  R1 PDF 页数 == deck 页数；
  R2 每页标题能在该页 PDF 文本里找到（去空白/标点后比较；找不到只记 warning，可能是字体/编码问题）；
  R3 PDF 里的字体清单 vs pptx 主题字体：列出"主题字体未出现"和"PDF 多出来的字体"，提示字体替换风险；
  R4 有图片的页：PDF 里 XObject 图片计数（只作提示，矢量/裁切会少计）；
  R5 每页可提取文本字符数（0 字符的页提示可能是整页图片或字体未嵌入）。

用法:
  python scripts/render_check.py --deck /app/output/slides.pptx --pdf /app/output/preview/slides.pdf \
      --out /app/output/render_check.json [--template target.pptx]

退出码: 0 通过/仅有 warning；5 page count 不匹配或 PDF 不可读。
"""
import argparse
import json
import os
import re
import sys
import zipfile

IMGMARK = re.compile(rb"/Subtype\s*/Image")


def compact(s):
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", (s or "").lower())


def read_pdf(path):
    """返回 (pages_text, page_count, backend)。优先 PyMuPDF，其次 pypdf。"""
    try:
        import fitz  # type: ignore
        doc = fitz.open(path)
        pages = []
        for pg in doc:
            try:
                pages.append(pg.get_text() or "")
            except Exception:  # noqa: BLE001
                pages.append("")
        return pages, len(pages), "PyMuPDF"
    except Exception:  # noqa: BLE001
        pass
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(path)
        pages = []
        for pg in reader.pages:
            try:
                pages.append(pg.extract_text() or "")
            except Exception:  # noqa: BLE001
                pages.append("")
        return pages, len(pages), "pypdf"
    except Exception:  # noqa: BLE001
        pass
    return [], 0, "unavailable"


def pdf_fonts(path, backend):
    names = set()
    try:
        if backend == "PyMuPDF":
            import fitz  # type: ignore
            doc = fitz.open(path)
            for pg in doc:
                for f in pg.get_fonts():
                    try:
                        names.add(str(f[3]))
                    except Exception:  # noqa: BLE001
                        pass
            return sorted(names)
        if backend == "pypdf":
            from pypdf import PdfReader  # type: ignore
            reader = PdfReader(path)
            for pg in reader.pages:
                res = pg.get("/Resources")
                try:
                    res = res.get_object() if res is not None else None
                except Exception:  # noqa: BLE001
                    pass
                if not res:
                    continue
                fonts = res.get("/Font")
                try:
                    fonts = fonts.get_object() if fonts is not None else None
                except Exception:  # noqa: BLE001
                    pass
                if not fonts:
                    continue
                for v in fonts.values():
                    try:
                        obj = v.get_object()
                        base = obj.get("/BaseFont")
                        if base:
                            names.add(str(base).lstrip("/"))
                    except Exception:  # noqa: BLE001
                        pass
            return sorted(names)
    except Exception:  # noqa: BLE001
        pass
    try:
        with open(path, "rb") as f:
            raw = f.read()
        for m in re.finditer(rb"/BaseFont\s*/([A-Za-z0-9._+\-]+)", raw):
            names.add(m.group(1).decode("latin-1"))
    except Exception:  # noqa: BLE001
        pass
    return sorted(names)


def pdf_image_counts(path, page_count, backend):
    counts = [0] * page_count
    try:
        if backend == "pypdf":
            from pypdf import PdfReader  # type: ignore
            reader = PdfReader(path)
            for i, pg in enumerate(reader.pages[:page_count]):
                res = pg.get("/Resources")
                try:
                    res = res.get_object() if res is not None else None
                except Exception:  # noqa: BLE001
                    pass
                if not res:
                    continue
                xo = res.get("/XObject")
                try:
                    xo = xo.get_object() if xo is not None else None
                except Exception:  # noqa: BLE001
                    pass
                if not xo:
                    continue
                n = 0
                for v in xo.values():
                    try:
                        if str(v.get_object().get("/Subtype")) == "/Image":
                            n += 1
                    except Exception:  # noqa: BLE001
                        pass
                counts[i] = n
            return counts
        if backend == "PyMuPDF":
            import fitz  # type: ignore
            doc = fitz.open(path)
            for i, pg in enumerate(doc):
                if i < page_count:
                    counts[i] = len(pg.get_images(full=True))
            return counts
    except Exception:  # noqa: BLE001
        pass
    try:
        with open(path, "rb") as f:
            raw = f.read()
        total = len(IMGMARK.findall(raw))
        if page_count:
            counts[0] = total
    except Exception:  # noqa: BLE001
        pass
    return counts


def theme_fonts(pptx_path):
    faces = set()
    try:
        with zipfile.ZipFile(pptx_path) as z:
            for name in z.namelist():
                if re.match(r"ppt/theme/theme\d+\.xml$", name):
                    xml = z.read(name).decode("utf-8", "replace")
                    for m in re.finditer(r'<a:(?:latin|ea|cs)\s+typeface="([^"]*)"', xml):
                        face = m.group(1).strip()
                        if face and not face.startswith("+"):
                            faces.add(face)
    except Exception:  # noqa: BLE001
        pass
    return sorted(faces)


def deck_titles(pptx_path, limit=200):
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(pptx_path)
        out = []
        for i, slide in enumerate(prs.slides, 1):
            try:
                out.append(slide.shapes.title.text if slide.shapes.title is not None else "")
            except Exception:  # noqa: BLE001
                out.append("")
            if i >= limit:
                break
        return out
    except Exception:  # noqa: BLE001
        return []


def deck_pic_counts(pptx_path):
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(pptx_path)
        out = []
        for slide in prs.slides:
            n = 0
            for sh in slide.shapes:
                try:
                    if "PICTURE" in str(sh.shape_type).upper() or "PLACEHOLDER" in str(sh.shape_type).upper():
                        try:
                            _ = sh.image
                            n += 1
                        except Exception:  # noqa: BLE001
                            pass
                except Exception:  # noqa: BLE001
                    pass
            out.append(n)
        return out
    except Exception:  # noqa: BLE001
        return []


def norm_font(s):
    s = (s or "").strip().strip("/")
    s = re.sub(r"^[A-Z]{6}\+", "", s)
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", s.lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default="")
    args = ap.parse_args()

    errors, warnings = [], []
    if not os.path.exists(args.deck) or not os.path.exists(args.pdf):
        rep = {"ok": False, "errors": ["missing deck or pdf: %s / %s" % (args.deck, args.pdf)],
               "warnings": [], "page_count": 0, "deck_slides": 0}
        json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("render_check: FAIL missing input")
        sys.exit(5)

    pages, page_count, backend = read_pdf(args.pdf)
    titles = deck_titles(args.deck)
    n_slides = len(titles)
    rep = {"ok": True, "pdf": os.path.abspath(args.pdf), "deck": os.path.abspath(args.deck),
           "backend": backend, "page_count": page_count, "deck_slides": n_slides,
           "per_page": [], "errors": errors, "warnings": warnings,
           "fonts": {}, "images": {}}
    if backend == "unavailable":
        errors.append("no PDF text backend available (install pypdf or PyMuPDF)")
    if page_count != n_slides:
        errors.append("R1 page count %d != deck slides %d" % (page_count, n_slides))

    found = 0
    checked = 0
    for i in range(1, page_count + 1):
        txt = pages[i - 1] if i - 1 < len(pages) else ""
        title = titles[i - 1] if i - 1 < len(titles) else ""
        ct, cp = compact(title), compact(txt)
        needle = ct[: min(18, len(ct))] if ct else ""
        ok_title = True
        if needle:
            checked += 1
            ok_title = needle in cp
            if ok_title:
                found += 1
        rep["per_page"].append({"page": i, "chars": len(txt), "title_expected": title[:80],
                                "title_found": ok_title,
                                "text_sample": re.sub(r"\s+", " ", txt)[:160]})
        if len(txt.strip()) == 0:
            warnings.append("R5 page %d has no extractable text (image-only page or missing font)" % i)
        if title and not ok_title:
            warnings.append("R2 page %d title not found in PDF text: %r" % (i, title[:60]))

    if checked and found < checked * 0.5:
        warnings.append("R2 only %d/%d titles found — PDF text may be glyph outlines or font encoding is incomplete"
                        % (found, checked))
    rep["title_check"] = {"checked": checked, "found": found}

    fonts_pdf = pdf_fonts(args.pdf, backend)
    faces = theme_fonts(args.deck)
    norm_pdf = [norm_font(x) for x in fonts_pdf]
    unexpected = [f for f in fonts_pdf
                  if norm_font(f) and not any(norm_font(t) and (norm_font(t) in norm_font(f) or norm_font(f) in norm_font(t))
                                              for t in faces)]
    missing_theme = [t for t in faces if not any(norm_font(t) and (norm_font(t) in n or n in norm_font(t))
                                                for n in norm_pdf)]
    rep["fonts"] = {"pdf_fonts": fonts_pdf, "theme_fonts": faces,
                    "theme_fonts_not_in_pdf": missing_theme, "pdf_fonts_not_in_theme": unexpected}
    if missing_theme:
        warnings.append("R3 theme font(s) not present in PDF: %s" % ", ".join(missing_theme))
    if unexpected:
        warnings.append("R3 PDF fonts not declared by theme (possible substitution): %s" % ", ".join(unexpected[:12]))

    pic_deck = deck_pic_counts(args.deck)
    pic_pdf = pdf_image_counts(args.pdf, page_count, backend)
    rep["images"] = {"deck_per_slide": pic_deck, "pdf_per_page": pic_pdf}
    for i, n in enumerate(pic_deck[:page_count], 1):
        if n and i - 1 < len(pic_pdf) and pic_pdf[i - 1] == 0:
            warnings.append("R4 page %d deck has %d picture(s) but PDF page shows 0 image XObjects" % (i, n))

    rep["ok"] = len(errors) == 0
    for e in errors:
        print("  -", e)
    for w in warnings[:20]:
        print("  ~", w)
    json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("render_check: %s | pages=%d/%d titles=%d/%d pdf_fonts=%d theme_fonts=%d"
          % ("PASS" if rep["ok"] else "FAIL", page_count, n_slides, found, checked,
             len(fonts_pdf), len(faces)))
    sys.exit(0 if rep["ok"] else 5)


if __name__ == "__main__":
    main()
