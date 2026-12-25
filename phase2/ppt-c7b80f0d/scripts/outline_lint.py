#!/usr/bin/env python3
"""outline_lint.py — 页级大纲的证据闸门（建 deck 之前必须先通过）。

检查（FAIL 会记录进 selfcheck 并让 result 降 partial；run.py 仍会建 partial deck 保留可编辑产物）:
  E1  slide 的每条 evidence.quote 必须是该 evidence.page 页文本的逐字子串
      （空白/连字符/引号归一化后比较）——防"引用的原文不存在"；
  E2  页面文字里的每个数字都必须能在论文全文中找到——防数字被改写/编造；
  E3  提到的 Fig./Figure/Table 编号必须在题注清单里存在——防张冠李戴；
  E4  除 title/section/agenda 外，每页必须 claim + ≥1 条 evidence；
  E5  notes 必须存在，且与页面文字的 3-gram 重合率 ≤ 0.35——防"备注复述页面"；
  E6  信息密度：bullets ≤ 5，单条 ≤110 单位，正文合计 ≤380 单位（CJK 记 2 单位）；
  E7  slide 数 ≤ slide_limit；主线四个字段齐全。

用法:
  python scripts/outline_lint.py --outline work/outline.json --ground work/ground/ground.json \
      --out work/selfcheck_lint.json [--paper-ground work/ground_paper/ground.json]

退出码: 0 通过；4 未通过（打印失败项）。
"""
import argparse
import json
import os
import re
import sys

CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
NUM = re.compile(r"\d+(?:[.,]\d+)*%?")
FIGREF = re.compile(r"(?:Fig(?:ure)?s?\.?\s*(\d+)|Table\s*(\d+)|图\s*(\d+)|表\s*(\d+))", re.I)
NO_EVIDENCE_TYPES = {"title", "section", "agenda"}

BUDGET = {"max_bullets": 5, "max_bullet_units": 110, "max_body_units": 380,
          "max_title_units": 46, "notes_overlap_max": 0.35}


def norm(s):
    s = (s or "").replace("\u00ad", "").replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"-\s*\n\s*", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def units(s):
    return sum(2 if CJK.match(ch) else 1 for ch in (s or ""))


def grams(s, n=3):
    t = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", norm(s)).strip()
    if not t:
        return set()
    return {t[i:i + n] for i in range(max(0, len(t) - n + 1))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outline", required=True)
    ap.add_argument("--ground", required=True)
    ap.add_argument("--paper-ground", default="",
                    help="可选：论文 ground；evidence.source='paper' 时按论文页核验，E3 题注白名单合并")
    ap.add_argument("--out", required=True)
    ap.add_argument("--budget", default="")
    args = ap.parse_args()

    budget = dict(BUDGET)
    if args.budget and not isinstance(args.budget, dict):
        try:
            budget.update(json.load(open(args.budget, encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass

    outline = json.load(open(args.outline, encoding="utf-8"))
    ground = json.load(open(args.ground, encoding="utf-8"))
    pages = {p["page"]: norm(p["text"]) for p in ground["pages"]}
    paper_pages = {}
    paper = None
    if args.paper_ground and os.path.exists(args.paper_ground):
        try:
            paper = json.load(open(args.paper_ground, encoding="utf-8"))
            paper_pages = {p["page"]: norm(p["text"]) for p in paper.get("pages", [])}
        except Exception:  # noqa: BLE001
            paper = None
    full_text = " ".join(list(pages.values()) + list(paper_pages.values()))
    caption_refs = set()
    for c in ground.get("captions", []):
        if c.get("num"):
            caption_refs.add(str(c["num"]).lower())
    for c in (paper or {}).get("captions", []):
        if c.get("num"):
            caption_refs.add(str(c["num"]).lower())

    errors, warnings = [], []
    stats = {"slides": 0, "slides_with_evidence": 0, "quotes": 0, "quotes_verified": 0,
             "paper_quotes": 0, "paper_quotes_verified": 0,
             "numbers_checked": 0, "numbers_traceable": 0, "untraceable": [],
             "missing_refs": [], "notes_overlap_max": 0.0, "max_body_units": 0,
             "notes_verbatim_from_source": []}

    slides = outline.get("slides", [])
    stats["slides"] = len(slides)
    limit = outline.get("slide_limit")
    if isinstance(limit, int) and len(slides) > limit:
        errors.append("E7 slide count %d > slide_limit %d" % (len(slides), limit))

    ml = outline.get("mainline", {})
    for k in ("question", "method", "key_result", "limitation"):
        if not str(ml.get(k, "")).strip():
            errors.append("E7 mainline.%s missing" % k)

    for s in slides:
        sid = s.get("id", "?")
        stype = s.get("type", "")
        title = s.get("title", "")
        claim = s.get("claim", "")
        bullets = s.get("bullets", []) or []
        notes = s.get("notes", "")
        evidence = s.get("evidence", []) or []

        if units(title) > budget["max_title_units"]:
            warnings.append("slide %s title too long (%d units)" % (sid, units(title)))
        if stype not in NO_EVIDENCE_TYPES:
            if not claim.strip():
                errors.append("E4 slide %s missing claim" % sid)
            if not evidence:
                errors.append("E4 slide %s has no evidence anchor" % sid)
            else:
                stats["slides_with_evidence"] += 1

        # E1 引文逐字核验
        for ev in evidence:
            stats["quotes"] += 1
            pg = ev.get("page")
            q = norm(ev.get("quote", ""))
            src = str(ev.get("source", "") or "").lower()
            use_pages = pages
            use_label = "paper"
            if src == "paper" and paper_pages:
                use_pages = paper_pages
                use_label = "paper"
                stats["paper_quotes"] += 1
            elif src == "paper":
                warnings.append("slide %s evidence source=paper but no --paper-ground; using deck ground"
                                % sid)
            if not isinstance(pg, int) or pg not in use_pages:
                errors.append("E1 slide %s evidence page %r out of range (%s ground)"
                              % (sid, pg, use_label))
                continue
            if len(q) < 12:
                errors.append("E1 slide %s quote too short (<12 chars)" % sid)
                continue
            if q in use_pages[pg]:
                stats["quotes_verified"] += 1
                if src == "paper" and paper_pages:
                    stats["paper_quotes_verified"] += 1
            else:
                errors.append("E1 slide %s quote NOT FOUND verbatim on p%d (%s): %r"
                              % (sid, pg, use_label,
                                 ev.get("quote", "")[:80]))

        # E2 数字可追溯（只看页面可见文字：title/claim/bullets）
        visible = " ".join([title, claim] + list(bullets))
        for tok in NUM.findall(visible):
            stats["numbers_checked"] += 1
            t = tok.rstrip("%")
            if t in full_text or tok in full_text:
                stats["numbers_traceable"] += 1
            else:
                stats["untraceable"].append({"slide": sid, "token": tok})
                errors.append("E2 slide %s number %r not found in paper" % (sid, tok))

        # E3 图表编号存在
        for m in FIGREF.finditer(visible):
            ref = next(g for g in m.groups() if g)
            if ref.lower() not in caption_refs:
                stats["missing_refs"].append({"slide": sid, "ref": m.group(0)})
                errors.append("E3 slide %s references %r but no such caption" % (sid, m.group(0)))

        # E5 notes 存在且不复述
        if not norm(notes):
            errors.append("E5 slide %s missing notes" % sid)
        else:
            ov = 0.0
            ng = grams(notes)
            if ng:
                overlap = ng & grams(" ".join([title, claim] + list(bullets)))
                ov = len(overlap) / max(1, len(ng))
            stats["notes_overlap_max"] = max(stats["notes_overlap_max"], ov)
            if ov > budget["notes_overlap_max"]:
                origin = (s.get("source") or {}).get("notes_origin")
                if origin == "source":
                    stats["notes_verbatim_from_source"].append(sid)
                    warnings.append("slide %s keeps verbatim source notes (overlap %.2f > %.2f); "
                                    "allowed because the notes come from the starting deck"
                                    % (sid, ov, budget["notes_overlap_max"]))
                else:
                    errors.append("E5 slide %s notes repeat slide text (overlap %.2f > %.2f)"
                                  % (sid, ov, budget["notes_overlap_max"]))

        # E6 密度
        if len(bullets) > budget["max_bullets"]:
            errors.append("E6 slide %s has %d bullets (> %d)" % (sid, len(bullets), budget["max_bullets"]))
        body_u = 0
        for b in bullets:
            u = units(b)
            body_u += u
            if u > budget["max_bullet_units"]:
                errors.append("E6 slide %s bullet too long (%d units > %d): %s"
                              % (sid, u, budget["max_bullet_units"], b[:40]))
        body_u += units(claim)
        stats["max_body_units"] = max(stats["max_body_units"], body_u)
        if body_u > budget["max_body_units"]:
            errors.append("E6 slide %s body too dense (%d units > %d)"
                          % (sid, body_u, budget["max_body_units"]))

    report = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings,
              "stats": stats, "budget": budget}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("outline_lint: %s | slides=%d evidence_covered=%d quotes=%d/%d numbers=%d/%d"
          % ("PASS" if report["ok"] else "FAIL", stats["slides"], stats["slides_with_evidence"],
             stats["quotes_verified"], stats["quotes"], stats["numbers_traceable"], stats["numbers_checked"]))
    for e in errors[:30]:
        print("  -", e)
    sys.exit(0 if report["ok"] else 4)


if __name__ == "__main__":
    main()
