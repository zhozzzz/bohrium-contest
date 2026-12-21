#!/usr/bin/env python3
"""diff_decks.py — 两版 deck 的逐页 diff，回答"这一版改了哪几页、改了什么、能不能回退"。

用法:
  python scripts/diff_decks.py --old out/slides.pptx --new out/slides_v2.pptx \
      --out-json out/diff.json --out-md out/diff.md

输出:
  {"old": .., "new": .., "slides_old": n, "slides_new": m,
   "changed": [{"slide": i, "fields": {"title": {"before":..,"after":..}, ...}}],
   "unchanged_slides": [...], "summary": {"changed_slides": k, "changed_fields": f, "slide_delta": d}}

比较字段: title / claim / bullets / notes / caption / evidence(页脚) / image(图片数)
"""
import argparse
import json
import os
import sys


def load_fields(slide):
    d = {"title": "", "claim": "", "bullets": [], "notes": "", "caption": "", "evidence": "", "images": 0}
    try:
        if slide.shapes.title is not None:
            d["title"] = slide.shapes.title.text
    except Exception:  # noqa: BLE001
        pass
    # body = 第一个有文本的正文占位符/文本框（不含 title/footer/caption）
    title_el = slide.shapes.title._element if slide.shapes.title is not None else None
    for sh in slide.shapes:
        if sh.name in ("EVIDENCE_FOOTER", "FIG_CAPTION"):
            continue
        if sh.shape_type is not None and "PICTURE" in str(sh.shape_type).upper():
            d["images"] += 1
        if getattr(sh, "has_text_frame", False) and sh._element is not title_el:
            t = sh.text_frame.text
            if not d["claim"] and not d["bullets"] and t.strip():
                paras = [p.text for p in sh.text_frame.paragraphs]
                d["claim"] = paras[0] if paras else ""
                d["bullets"] = [x for x in paras[1:] if x.strip()]
    for sh in slide.shapes:
        if sh.name == "FIG_CAPTION" and sh.has_text_frame:
            d["caption"] = sh.text_frame.text
        if sh.name == "EVIDENCE_FOOTER" and sh.has_text_frame:
            d["evidence"] = sh.text_frame.text
    try:
        if slide.has_notes_slide:
            d["notes"] = slide.notes_slide.notes_text_frame.text
    except Exception:  # noqa: BLE001
        pass
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--out-json", default="")
    ap.add_argument("--out-md", default="")
    args = ap.parse_args()
    for p in (args.old, args.new):
        if not os.path.exists(p):
            print("INPUT_MISSING:", p)
            sys.exit(3)
    try:
        from pptx import Presentation  # type: ignore
    except Exception as e:  # noqa: BLE001
        print("PPTX_UNAVAILABLE:", e)
        sys.exit(4)

    A = list(Presentation(args.old).slides)
    B = list(Presentation(args.new).slides)
    n = max(len(A), len(B))
    res = {"old": os.path.abspath(args.old), "new": os.path.abspath(args.new),
           "slides_old": len(A), "slides_new": len(B), "changed": [], "unchanged_slides": []}
    nfields = 0
    for i in range(n):
        if i >= len(A):
            res["changed"].append({"slide": i + 1, "fields": {"<slide>": {"before": None, "after": "added"}}})
            nfields += 1
            continue
        if i >= len(B):
            res["changed"].append({"slide": i + 1, "fields": {"<slide>": {"before": "removed", "after": None}}})
            nfields += 1
            continue
        fa, fb = load_fields(A[i]), load_fields(B[i])
        diff = {}
        for k in fa:
            if fa[k] != fb[k]:
                diff[k] = {"before": fa[k], "after": fb[k]}
        if diff:
            res["changed"].append({"slide": i + 1, "fields": diff})
            nfields += len(diff)
        else:
            res["unchanged_slides"].append(i + 1)
    res["summary"] = {"changed_slides": len(res["changed"]), "changed_fields": nfields,
                      "slide_delta": len(B) - len(A)}

    if args.out_json:
        os.makedirs(os.path.dirname(os.path.abspath(args.out_json)) or ".", exist_ok=True)
        json.dump(res, open(args.out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if args.out_md:
        lines = ["# deck diff", "",
                 "- old: `%s`（%d 页）" % (args.old, len(A)),
                 "- new: `%s`（%d 页）" % (args.new, len(B)),
                 "- 变更页: %d，变更字段: %d，页数差: %+d" % (len(res["changed"]), nfields, len(B) - len(A)), ""]
        for c in res["changed"]:
            lines.append("## slide %s" % c["slide"])
            for f, v in c["fields"].items():
                lines.append("- **%s**: %s → %s" % (f, json.dumps(v["before"], ensure_ascii=False),
                                                    json.dumps(v["after"], ensure_ascii=False)))
            lines.append("")
        if res["unchanged_slides"]:
            lines.append("未变页: " + ", ".join(str(x) for x in res["unchanged_slides"]))
        os.makedirs(os.path.dirname(os.path.abspath(args.out_md)) or ".", exist_ok=True)
        open(args.out_md, "w", encoding="utf-8").write("\n".join(lines))

    print("diff_decks: slides %d -> %d | changed %d (%d fields) | unchanged %d"
          % (len(A), len(B), len(res["changed"]), nfields, len(res["unchanged_slides"])))
    sys.exit(0)


if __name__ == "__main__":
    main()
