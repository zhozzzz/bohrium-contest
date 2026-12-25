#!/usr/bin/env python3
"""adopt_preview.py — 把外部 Office 渲染工具产出的 PDF/PNG 登记进 result.json。

场景：`build_deck.py` 没找到 soffice/LibreOffice，但 Harness 提供了别的 Office 渲染工具
（如 resources.yaml 里的 office-renderer / document_render）。先用那个工具把
`/app/output/slides.pptx` 导出为 `preview/slides.pdf`（和逐页 PNG），再用本脚本登记；
随后跑 `render_check.py` 与 `finalize_result.py`，让导出件进入自检与最终状态。

用法:
  python scripts/adopt_preview.py --result /app/output/result.json \
      --pdf /app/output/preview/slides.pdf [--png-dir /app/output/preview] \
      [--engine-label document_render] [--out /app/output/result.json]

它只登记真实存在的文件；page_count 用 pypdf/PyMuPDF 读 PDF，读不到就写 null，不猜。
退出码: 0 已登记；3 文件缺失；4 result.json 不可读。
"""
import argparse
import glob
import hashlib
import json
import os
import sys


def pdf_pages(path):
    try:
        import fitz  # type: ignore
        doc = fitz.open(path)
        return len(doc)
    except Exception:  # noqa: BLE001
        pass
    try:
        from pypdf import PdfReader  # type: ignore
        return len(PdfReader(path).pages)
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--png-dir", default="")
    ap.add_argument("--engine-label", default="external_office_renderer")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    if not os.path.exists(args.pdf):
        print("PDF_MISSING:", args.pdf)
        sys.exit(3)
    try:
        res = json.load(open(args.result, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print("RESULT_UNREADABLE:", e)
        sys.exit(4)

    pngs = []
    if args.png_dir and os.path.isdir(args.png_dir):
        pngs = sorted(glob.glob(os.path.join(args.png_dir, "*.png")))
    render = res.get("render") or {}
    render.update({
        "pdf": os.path.abspath(args.pdf),
        "png": pngs,
        "engine": args.engine_label,
        "engine_version": None,
        "unavailable_reason": None,
        "pdf_bytes": os.path.getsize(args.pdf),
        "page_count": pdf_pages(args.pdf),
    })
    try:
        render["pdf_sha256"] = hashlib.sha256(open(args.pdf, "rb").read()).hexdigest()
    except Exception:  # noqa: BLE001
        pass
    res["render"] = render
    arts = res.setdefault("artifacts", {})
    arts["preview_pdf"] = render["pdf"]
    arts["preview_png"] = pngs

    # 去掉"没有预览"的 run_failed 记录；其它（材料缺失/无法判断/真实失败）保留。
    kept = []
    for it in res.get("uncertainty", []) or []:
        if isinstance(it, dict):
            cat = it.get("category")
            detail = str(it.get("detail", ""))
            if cat == "run_failed" and ("preview" in detail or "office preview" in detail or "render" in detail):
                continue
        kept.append(it)
    res["uncertainty"] = kept
    # 只有"缺预览"这一条导致 partial 时才升级；其它限制仍保留 partial。
    if res.get("status") == "partial" and not any(
            isinstance(x, dict) and x.get("category") in ("material_missing", "cannot_judge")
            for x in kept) and not any(
            isinstance(x, dict) and x.get("category") == "run_failed" for x in kept):
        res["status"] = "success"
        res["status_reasons"] = []
    res.setdefault("change_log", []).append(
        "adopt_preview: %s pages=%s png=%d engine=%s"
        % (os.path.basename(args.pdf), render.get("page_count"), len(pngs), args.engine_label))
    res["change_records"] = list(res.get("change_log", []))

    out = args.out or args.result
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("adopt_preview: pdf=%s pages=%s png=%d -> %s"
          % (os.path.basename(args.pdf), render.get("page_count"), len(pngs), out))


if __name__ == "__main__":
    main()
