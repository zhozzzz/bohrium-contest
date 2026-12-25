#!/usr/bin/env python3
"""render_deck.py — 对任意一版 deck 做真实 Office 渲染（PDF + 逐页 PNG）。

用于"编辑后重新渲染"：`run.py` 用 build_deck 渲染初版，用本脚本渲染 `slides_v2.pptx`，
再把结果登记进 result.json；没有 Office 后端时如实写 unavailable_reason。

用法:
  python scripts/render_deck.py --deck /app/output/slides_v2.pptx --outdir /app/output/preview_v2 \
      [--json /app/output/preview_v2/render.json]

退出码: 0 已写 render JSON（即使没有后端）；3 deck 不存在。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    if not os.path.exists(args.deck):
        print("INPUT_MISSING:", args.deck)
        sys.exit(3)
    try:
        import build_deck  # type: ignore
    except Exception as e:  # noqa: BLE001
        print("BUILD_DECK_IMPORT_FAILED:", e)
        sys.exit(4)
    os.makedirs(args.outdir, exist_ok=True)
    render = {"pdf": None, "png": [], "engine": None, "unavailable_reason": None}
    backend = build_deck.find_office_backend()
    try:
        render = build_deck.render_preview(args.deck, args.outdir, render, backend)
    except Exception as e:  # noqa: BLE001
        render["unavailable_reason"] = "render_error:%s" % e
    render["deck"] = os.path.abspath(args.deck)
    out = args.json or os.path.join(args.outdir, "render.json")
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    json.dump(render, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("render_deck: pdf=%s png=%d engine=%s reason=%s -> %s"
          % (bool(render.get("pdf")), len(render.get("png", [])), render.get("engine"),
             render.get("unavailable_reason"), out))


if __name__ == "__main__":
    main()
