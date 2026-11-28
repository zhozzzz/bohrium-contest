#!/usr/bin/env python3
"""extract_text.py — 把论文材料（PDF / txt / md / tex）抽成逐页文本。

用法: python3 extract_text.py <材料文件> --out pages.json

输出 pages.json:
{"pages": [{"page": 1, "text": "..."}], "source": "...", "method": "pymupdf|pypdf|pdftotext|text", "error": null}

三级回退: PyMuPDF -> pypdf -> 外部 pdftotext -> 纯文本直读。
不做 OCR；扫描件在此步如实标注（error/notes 中说明），交给阶段 0 的人工处置分支。
"""
import argparse
import json
import os
import subprocess


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def extract_pdf(path):
    # 1) PyMuPDF
    try:
        import fitz  # noqa: N813
        doc = fitz.open(path)
        pages = []
        image_only = 0
        for i, pg in enumerate(doc, 1):
            t = pg.get_text("text")
            if len(t.strip()) < 20:
                image_only += 1
            pages.append({"page": i, "text": t})
        notes = []
        if image_only:
            notes.append(f"{image_only} 页几乎无文字层，疑似扫描件/图片页，需人工核对")
        return {"pages": pages, "method": "pymupdf", "notes": notes, "error": None}
    except Exception:
        pass
    # 2) pypdf
    try:
        from pypdf import PdfReader
        r = PdfReader(path)
        pages = [{"page": i + 1, "text": (p.extract_text() or "")} for i, p in enumerate(r.pages)]
        return {"pages": pages, "method": "pypdf", "notes": [], "error": None}
    except Exception:
        pass
    # 3) pdftotext
    try:
        out = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, timeout=60)
        if out.returncode == 0 and out.stdout:
            return {"pages": _split_pages(out.stdout.decode("utf-8", "replace")),
                    "method": "pdftotext", "notes": [], "error": None}
    except Exception:
        pass
    return {"pages": [], "method": None, "notes": [], "error": "all pdf extractors failed"}


def _split_pages(text):
    # pdftotext 用 \f 分页
    parts = text.split("\f")
    return [{"page": i + 1, "text": p} for i, p in enumerate(parts) if p.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    result = {"pages": [], "source": args.source, "method": None, "notes": [], "error": None}
    if not os.path.exists(args.source):
        result["error"] = f"file not found: {args.source}"
        _write(args.out, result)
        return
    ext = os.path.splitext(args.source)[1].lower()
    if ext == ".pdf":
        r = extract_pdf(args.source)
        result.update(r)
    else:
        try:
            text = open(args.source, encoding="utf-8", errors="replace").read()
            result["pages"] = [{"page": 1, "text": text}]
            result["method"] = "text"
        except Exception as e:  # noqa: BLE001
            result["error"] = f"read failed: {e}"
    if not result["error"] and not result["pages"]:
        result["error"] = "no text extracted"
    _write(args.out, result)


if __name__ == "__main__":
    main()
