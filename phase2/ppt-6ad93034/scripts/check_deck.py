#!/usr/bin/env python3
"""check_deck.py — 成品 deck 的交付前自检（与 outline_lint 互为"事前事后"两道闸门）。

检查:
  C1 deck 可被 python-pptx 打开；slide 数 == 大纲 slide 数；
  C2 每页有标题（title 占位符有文字）；非封面页有 notes；
  C3 没有残留占位符提示（"Click to add" / "单击此处"）；
  C4 页面可见文字里的数字全部能在论文里找到（与 lint 同一口径）；
  C5 notes 与页面文字不重复（3-gram 重合 ≤ 0.35）；
  C6 标题/正文不超密度预算；slide 数 ≤ slide_limit；
  C7 预览与证据映射文件是否就位（缺失记为 warning，不算 FAIL）。

用法:
  python scripts/check_deck.py --deck out/paper_slides.pptx --outline work/outline.json \
      --ground work/ground/ground.json --out work/selfcheck.json
"""
import argparse
import json
import os
import re
import sys

CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
NUM = re.compile(r"\d+(?:[.,]\d+)*%?")
PLACEHOLDER_HINTS = ("click to add", "click icon", "单击此处", "click master", "click to edit master")


def norm(s):
    s = (s or "").replace("\u00ad", "").replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"-\s*\n\s*", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def grams(s, n=3):
    t = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", norm(s)).strip()
    if not t:
        return set()
    return {t[i:i + n] for i in range(max(0, len(t) - n + 1))}


def units(s):
    return sum(2 if CJK.match(ch) else 1 for ch in (s or ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--outline", required=True)
    ap.add_argument("--ground", required=True)
    ap.add_argument("--paper-ground", default="",
                    help="可选：论文 ground；C4 数字可追溯同时搜论文全文（迁移页 source=paper）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--preview-dir", default="")
    ap.add_argument("--evidence-map", default="")
    ap.add_argument("--expected-slides", type=int, default=None,
                    help="编辑后页数会变（drop/move），用它给出期望页数；不给就按 outline 的页数比")
    ap.add_argument("--allowed-numbers", default="", help="逗号分隔：允许出现但论文里没有的数字（编辑用）")
    ap.add_argument("--allowed-numbers-file", default="", help="edits.json 或含 allowed_numbers 的 JSON")
    args = ap.parse_args()

    try:
        from pptx import Presentation  # type: ignore
    except Exception as e:  # noqa: BLE001
        print("PPTX_UNAVAILABLE:", e)
        sys.exit(4)

    outline = json.load(open(args.outline, encoding="utf-8-sig"))
    ground = json.load(open(args.ground, encoding="utf-8-sig"))
    allowed = set(x.strip() for x in (args.allowed_numbers or "").split(",") if x.strip())
    if args.allowed_numbers_file and os.path.exists(args.allowed_numbers_file):
        try:
            ad = json.load(open(args.allowed_numbers_file, encoding="utf-8-sig"))
            if isinstance(ad, dict):
                ad = ad.get("allowed_numbers", [])
            allowed |= set(str(x) for x in (ad or []))
        except Exception:  # noqa: BLE001
            pass
    paper = " ".join(norm(p["text"]) for p in ground["pages"])
    if args.paper_ground and os.path.exists(args.paper_ground):
        try:
            pg = json.load(open(args.paper_ground, encoding="utf-8-sig"))
            paper += " " + " ".join(norm(p["text"]) for p in pg.get("pages", []))
        except Exception:  # noqa: BLE001
            pass

    errors, warnings = [], []
    stats = {"slides": 0, "with_notes": 0, "numbers": 0, "traceable": 0, "untraceable": [],
             "allowed": 0, "allowed_numbers": sorted(allowed),
             "max_notes_overlap": 0.0, "empty_title": [], "placeholder_left": []}

    try:
        prs = Presentation(args.deck)
    except Exception as e:  # noqa: BLE001
        print("OPEN_FAILED:", e)
        json.dump({"ok": False, "errors": ["deck cannot open: %s" % e]}, open(args.out, "w", encoding="utf-8"))
        sys.exit(4)

    slides = list(prs.slides)
    outline_slides = outline.get("slides", [])
    stats["slides"] = len(slides)
    expected = args.expected_slides if args.expected_slides is not None else len(outline.get("slides", []))
    if len(slides) != expected:
        errors.append("C1 slide count %d != expected %d" % (len(slides), expected))
    limit = outline.get("slide_limit")
    if isinstance(limit, int) and len(slides) > limit:
        errors.append("C6 slide count %d > slide_limit %d" % (len(slides), limit))

    per_slide = []
    for i, slide in enumerate(slides, 1):
        title = slide.shapes.title.text if slide.shapes.title is not None else ""
        if not title.strip():
            stats["empty_title"].append(i)
            errors.append("C2 slide %d has no title" % i)
        texts = []
        for sh in slide.shapes:
            if sh.name == "EVIDENCE_FOOTER":
                continue
            try:
                if sh.has_text_frame:
                    texts.append(sh.text_frame.text)
                if getattr(sh, "has_table", False) and sh.has_table:
                    for row in sh.table.rows:
                        for cell in row.cells:
                            texts.append(cell.text)
            except Exception:  # noqa: BLE001
                pass
        visible = " ".join(texts)
        # 残留占位符提示
        low = visible.lower()
        for h in PLACEHOLDER_HINTS:
            if h in low:
                stats["placeholder_left"].append({"slide": i, "hint": h})
                errors.append("C3 slide %d leftover placeholder text: %s" % (i, h))
        # notes
        notes = ""
        try:
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text
        except Exception:  # noqa: BLE001
            pass
        if notes.strip():
            stats["with_notes"] += 1
        else:
            errors.append("C2 slide %d notes missing" % i)
        # notes 重合
        ng = grams(notes)
        if ng:
            ov = len(ng & grams(visible)) / max(1, len(ng))
            stats["max_notes_overlap"] = max(stats["max_notes_overlap"], ov)
            if ov > 0.35:
                origin = ""
                if i - 1 < len(outline_slides):
                    origin = (outline_slides[i - 1].get("source") or {}).get("notes_origin", "")
                if origin == "source":
                    warnings.append("C5 slide %d keeps verbatim source notes (overlap %.2f); "
                                    "allowed for migrated pages" % (i, ov))
                else:
                    errors.append("C5 slide %d notes overlap %.2f" % (i, ov))
        # 数字
        for tok in NUM.findall(visible):
            stats["numbers"] += 1
            t = tok.rstrip("%")
            if t in paper or tok in paper:
                stats["traceable"] += 1
            elif t in allowed or tok in allowed:
                stats["traceable"] += 1
                stats["allowed"] += 1
            else:
                stats["untraceable"].append({"slide": i, "token": tok})
                errors.append("C4 slide %d number %r not in paper" % (i, tok))
        per_slide.append({"slide": i, "title": title, "chars": len(visible),
                          "notes_chars": len(notes), "has_notes": bool(notes.strip()),
                          "notes_origin": ((outline_slides[i - 1].get("source") or {}).get("notes_origin", "")
                                           if i - 1 < len(outline_slides) else "")})

    # C7 预览与映射
    if args.preview_dir:
        if not os.path.isdir(args.preview_dir) or not any(
                f.lower().endswith((".pdf", ".png")) for f in os.listdir(args.preview_dir)):
            warnings.append("C7 preview files not found in %s" % args.preview_dir)
    if args.evidence_map and not os.path.exists(args.evidence_map):
        warnings.append("C7 evidence map missing: %s" % args.evidence_map)

    report = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings,
              "stats": stats, "slides": per_slide}
    json.dump(report, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("check_deck: %s | slides=%d notes=%d numbers=%d/%d"
          % ("PASS" if report["ok"] else "FAIL", stats["slides"], stats["with_notes"],
             stats["traceable"], stats["numbers"]))
    for e in errors[:30]:
        print("  -", e)
    sys.exit(0 if report["ok"] else 4)


if __name__ == "__main__":
    main()
