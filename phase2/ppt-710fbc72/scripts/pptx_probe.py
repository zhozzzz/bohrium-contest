#!/usr/bin/env python3
"""pptx_probe.py — 读模板/起始稿：版式、占位符、尺寸、母版数、已有页，写到 template_report.json。

用法:
  python scripts/pptx_probe.py --pptx template.pptx [--out work/template_report.json]
"""
import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    if not os.path.exists(args.pptx):
        print("INPUT_MISSING:", args.pptx)
        sys.exit(3)
    try:
        from pptx import Presentation  # type: ignore
    except Exception as e:  # noqa: BLE001
        print("PPTX_UNAVAILABLE:", e)
        sys.exit(4)

    prs = Presentation(args.pptx)
    rep = {"file": os.path.abspath(args.pptx),
           "slide_width_in": round(prs.slide_width / 914400, 2),
           "slide_height_in": round(prs.slide_height / 914400, 2),
           "masters": len(prs.slide_masters),
           "slides": len(prs.slides),
           "layouts": [], "existing_slides": []}
    for lo in prs.slide_layouts:
        rep["layouts"].append({"name": lo.name,
                               "placeholders": [{"idx": ph.placeholder_format.idx,
                                                  "type": str(ph.placeholder_format.type),
                                                  "name": ph.name} for ph in lo.placeholders]})
    for i, s in enumerate(prs.slides, 1):
        texts = []
        for sh in s.shapes:
            try:
                if sh.has_text_frame and sh.text_frame.text.strip():
                    texts.append(sh.text_frame.text.strip()[:120])
            except Exception:  # noqa: BLE001
                pass
        rep["existing_slides"].append({"n": i, "texts": texts[:6]})
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("probe:", os.path.basename(args.pptx), "| layouts:", len(rep["layouts"]),
          "| slides:", rep["slides"], "| %.2fx%.2f in" % (rep["slide_width_in"], rep["slide_height_in"]))
    for lo in rep["layouts"][:12]:
        print("  -", lo["name"], "|", ",".join(p["type"].split(".")[-1].split(" ")[0] for p in lo["placeholders"]))


if __name__ == "__main__":
    main()
