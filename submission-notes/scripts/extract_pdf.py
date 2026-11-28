#!/usr/bin/env python3
"""extract_pdf.py — 从论文 PDF 提取逐页文本块（含字号），三级回退。

用法: python3 extract_pdf.py <pdf路径> --out pages.json

输出 JSON 结构:
{
  "pdf": "<路径>",
  "extractor": "pymupdf|pypdf|pdftotext",
  "page_count": N,
  "pages": [
    {"page": 1, "blocks": [{"text": "...", "size": 10.5, "font": "...", "bbox": [x0,y0,x1,y1]}]}
  ],
  "error": null | "<失败原因>",
  "hints": {"encrypted": false, "scanned": false}
}
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import os


def extract_with_pymupdf(pdf_path):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # 旧版包名
    doc = fitz.open(pdf_path)
    if doc.needs_pass:
        return None, "encrypted", None
    pages = []
    for i, page in enumerate(doc):
        blocks = []
        d = page.get_text("dict")
        for b in d.get("blocks", []):
            if b.get("type") != 0:
                continue
            for line in b.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                text = "".join(s.get("text", "") for s in spans).strip()
                if not text:
                    continue
                max_size = max(s.get("size", 0) for s in spans)
                font = spans[0].get("font", "")
                blocks.append({
                    "text": text,
                    "size": round(max_size, 2),
                    "font": font,
                    "bbox": [round(v, 1) for v in line.get("bbox", [])],
                })
        pages.append({"page": i + 1, "height": round(page.rect.height, 1), "blocks": blocks})
    n = len(pages)
    return pages, None, n


def extract_with_pypdf(pdf_path):
    from pypdf import PdfReader
    reader = PdfReader(pdf_path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            return None, "encrypted", None
    pages = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        blocks = [{"text": ln.strip(), "size": 0.0, "font": "", "bbox": []}
                  for ln in text.splitlines() if ln.strip()]
        pages.append({"page": i + 1, "height": None, "blocks": blocks})
    return pages, None, len(pages)


def extract_with_pdftotext(pdf_path):
    if not shutil.which("pdftotext"):
        return None, "pdftotext not found", None
    tmp = tempfile.mkdtemp()
    try:
        subprocess.run(["pdftotext", "-layout", pdf_path,
                        os.path.join(tmp, "out.txt")], check=True, capture_output=True)
        with open(os.path.join(tmp, "out.txt"), encoding="utf-8", errors="replace") as f:
            text = f.read()
        pages_raw = text.split("\f")
        pages = []
        for i, ptext in enumerate(pages_raw):
            if not ptext.strip():
                continue
            blocks = [{"text": ln.strip(), "size": 0.0, "font": "", "bbox": []}
                      for ln in ptext.splitlines() if ln.strip()]
            pages.append({"page": i + 1, "height": None, "blocks": blocks})
        return pages, None, len(pages)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    result = {"pdf": args.pdf, "extractor": None, "page_count": 0,
              "pages": [], "error": None, "hints": {"encrypted": False, "scanned": False}}

    if not os.path.exists(args.pdf):
        result["error"] = f"file not found: {args.pdf}"
        _write(args.out, result)
        sys.exit(1)

    extractors = [("pymupdf", extract_with_pymupdf),
                  ("pypdf", extract_with_pypdf),
                  ("pdftotext", extract_with_pdftotext)]
    last_err = None
    for name, fn in extractors:
        try:
            pages, err, n = fn(args.pdf)
        except Exception as e:  # noqa: BLE001
            last_err = f"{name}: {e}"
            continue
        if err == "encrypted":
            result["error"] = "PDF encrypted or permission-restricted"
            result["hints"]["encrypted"] = True
            _write(args.out, result)
            sys.exit(2)
        if pages:
            total_chars = sum(len(b["text"]) for p in pages for b in p["blocks"])
            result.update(extractor=name, page_count=len(pages), pages=pages)
            if total_chars < 50 * len(pages):
                result["hints"]["scanned"] = True
            _write(args.out, result)
            sys.exit(0)
        last_err = f"{name}: no text"

    result["error"] = f"all extractors failed ({last_err}); likely scanned PDF, OCR required"
    result["hints"]["scanned"] = True
    _write(args.out, result)
    sys.exit(3)


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
