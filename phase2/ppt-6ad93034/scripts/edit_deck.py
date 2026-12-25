#!/usr/bin/env python3
"""edit_deck.py — 在"不改证据、不破密度"的前提下，按指令改一版 deck（内容编辑 + 迭代）。

设计要点：编辑指令是**受约束的**。每条指令都要过不变量检查，不合规的指令被拒绝并留痕（不静默丢、不破坏页面）。

用法:
  python scripts/edit_deck.py --deck out/slides.pptx --ground work/ground/ground.json \
      --edits work/edits.json --out out/slides_v2.pptx --log out/edit_log.json

edits.json 结构:
  {"edits": [
     {"slide": 3, "op": "compress", "max_units": 120},           # 从尾部删要点直到正文 <= max_units
     {"slide": 5, "op": "set_claim",  "text": "..."},            # 换页级主张
     {"slide": 5, "op": "set_title",  "text": "..."},
     {"slide": 7, "op": "set_notes",  "text": "..."},            # 只改讲稿
     {"slide": 8, "op": "replace_bullet", "index": 1, "text": "..."},
     {"slide": 8, "op": "add_bullet", "text": "..."},
     {"slide": 8, "op": "remove_bullet", "index": 2},
     {"op": "drop_slide", "slide": 10},                           # 删页（0-based，按删前顺序）
     {"op": "move_slide", "from": 4, "to": 2}
  ],
  "allowed_numbers": ["2023"]      # 可选：允许出现但论文里搜不到的数字（如汇报时长）
  }

不变量（每条拒绝都会写进 log.rejected，原页面保持不动）:
  I1 页面数字仍可追溯（论文全文 或 allowed_numbers）；
  I2 密度预算：bullets <= max_bullets、单条 <= max_bullet_units、正文 <= max_body_units；
  I3 notes 非空；
  I4 证据锚（EVIDENCE_FOOTER）保留；删页会同时从证据映射中移除该页。

退出码: 0 成功（即使有被拒的指令，看 log）；3 缺输入；4 打不开 deck。
"""
import argparse
import csv
import datetime
import hashlib
import json
import os
import re
import sys

try:
    from pptx.util import Pt  # type: ignore
except Exception:  # noqa: BLE001
    Pt = None

CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
NUM = re.compile(r"\d+(?:[.,]\d+)*%?")
DEFAULT_BUDGET = {"max_bullets": 5, "max_bullet_units": 110, "max_body_units": 380, "max_title_units": 46}


def units(s):
    return sum(2 if CJK.match(ch) else 1 for ch in (s or ""))


def norm(s):
    s = (s or "").replace("\u00ad", "").replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"-\s*\n\s*", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def ph_kind(ph):
    name = str(ph.placeholder_format.type).upper()
    if "CENTER_TITLE" in name or ("TITLE" in name and "SUB" not in name):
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


def parts(slide):
    """返回 (title_shape, body_shape, caption_shape, footer_shape)。"""
    title = body = cap = foot = None
    for sh in slide.shapes:
        if sh.name == "EVIDENCE_FOOTER":
            foot = sh
        elif sh.name == "FIG_CAPTION":
            cap = sh
    title = slide.shapes.title
    for ph in slide.placeholders:
        if ph_kind(ph) == "body" and body is None:
            body = ph
    if body is None:
        for sh in slide.shapes:
            if sh.name == "BODY_FALLBACK":
                body = sh
    return title, body, cap, foot


def get_body(body):
    if body is None:
        return "", []
    paras = body.text_frame.paragraphs
    claim = paras[0].text if paras else ""
    bullets = [p.text for p in paras[1:] if p.text.strip()]
    return claim, bullets


def _first_run_style(p):
    try:
        for r in p.runs:
            st = {}
            if r.font.size is not None:
                st["size"] = r.font.size.pt
            if r.font.bold is not None:
                st["bold"] = bool(r.font.bold)
            try:
                rgb = r.font.color.rgb
                if rgb is not None:
                    st["color"] = rgb
            except Exception:  # noqa: BLE001
                pass
            if st:
                return st
    except Exception:  # noqa: BLE001
        pass
    return {}


def capture_body_style(body):
    st = {"claim": {}, "bullet": {}}
    if body is None:
        return st
    try:
        paras = body.text_frame.paragraphs
        if paras:
            st["claim"] = _first_run_style(paras[0])
        for p in paras[1:]:
            f = _first_run_style(p)
            if f:
                st["bullet"] = f
                break
    except Exception:  # noqa: BLE001
        pass
    return st


def _apply_style(run, f, default_size=None, default_bold=None):
    if run is None:
        return
    if f:
        try:
            if f.get("size"):
                run.font.size = Pt(f["size"])
            if f.get("bold") is not None:
                run.font.bold = f["bold"]
            if f.get("color") is not None:
                run.font.color.rgb = f["color"]
            return
        except Exception:  # noqa: BLE001
            pass
    try:
        if default_size:
            run.font.size = Pt(default_size)
        if default_bold is not None:
            run.font.bold = default_bold
    except Exception:  # noqa: BLE001
        pass


def set_body(body, claim, bullets, style=None):
    if body is None:
        return False
    tf = body.text_frame
    tf.clear()
    first = tf.paragraphs[0]
    first.text = claim
    first.level = 0
    if first.runs:
        _apply_style(first.runs[0], (style or {}).get("claim", {}),
                     default_size=(20 if len(bullets) <= 3 else (18 if len(bullets) == 4 else 16)),
                     default_bold=True)
    body_size = 20 if len(bullets) <= 3 else (18 if len(bullets) == 4 else 16)
    for b in bullets:
        p = tf.add_paragraph()
        p.text = b
        p.level = 1
        if p.runs:
            _apply_style(p.runs[0], (style or {}).get("bullet", {}),
                         default_size=max(12, body_size - 4), default_bold=None)
    return True


def visible_text(slide):
    out = []
    for sh in slide.shapes:
        if sh.name == "EVIDENCE_FOOTER":
            continue
        try:
            if sh.has_text_frame:
                out.append(sh.text_frame.text)
        except Exception:  # noqa: BLE001
            pass
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--ground", required=True)
    ap.add_argument("--paper-ground", default="",
                    help="可选：论文 ground；evidence.source='paper' 的页按论文页做 I1 校验")
    ap.add_argument("--edits", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--log", default="")
    ap.add_argument("--evidence-map", default="", help="初始页级证据映射 JSON；编辑后按新页序更新")
    ap.add_argument("--evidence-map-out", default="", help="更新后的证据映射 JSON（缺省覆盖 --evidence-map）")
    ap.add_argument("--evidence-map-csv-out", default="", help="更新后的证据映射 CSV")
    args = ap.parse_args()

    for pth in (args.deck, args.ground, args.edits):
        if not os.path.exists(pth):
            print("INPUT_MISSING:", pth)
            sys.exit(3)
    try:
        from pptx import Presentation  # type: ignore
    except Exception as e:  # noqa: BLE001
        print("PPTX_UNAVAILABLE:", e)
        sys.exit(4)

    ground = json.load(open(args.ground, encoding="utf-8-sig"))
    paper = " ".join(norm(p["text"]) for p in ground["pages"])
    paper_ground = None
    paper_pages = []
    if args.paper_ground and os.path.exists(args.paper_ground):
        try:
            paper_ground = json.load(open(args.paper_ground, encoding="utf-8-sig"))
            paper_pages = paper_ground.get("pages", [])
        except Exception:  # noqa: BLE001
            paper_ground = None
    paper_full = " ".join(norm(p["text"]) for p in paper_pages)
    edits = json.load(open(args.edits, encoding="utf-8-sig"))
    allowed = set(edits.get("allowed_numbers", []) or [])
    budget = dict(DEFAULT_BUDGET)
    budget.update(edits.get("budget", {}) or {})

    prs = Presentation(args.deck)
    log = {"deck_in": os.path.abspath(args.deck), "deck_out": os.path.abspath(args.out),
           "applied": [], "rejected": [], "skipped": []}
    order = list(range(1, len(prs.slides) + 1))  # 当前页序 --> 初始页号（1-based）
    emap_entries = None
    if args.evidence_map and os.path.exists(args.evidence_map):
        try:
            emap_data = json.load(open(args.evidence_map, encoding="utf-8-sig"))
            emap_entries = emap_data if isinstance(emap_data, list) else emap_data.get("evidence", [])
        except Exception as ex:  # noqa: BLE001
            log["skipped"].append({"evidence_map": "unreadable: %s" % ex})

    def check_slide(slide, idx, require_footer=False):
        """返回 (ok, reasons) 与不变量 I1/I2/I3。"""
        reasons = []
        title, body, cap, foot = parts(slide)
        claim, bullets = get_body(body)
        # I1 的作用域：优先证据映射里该页的 evidence（区分 paper/deck ground），
        # 映射不可用时退回页脚页码，再无锚则搜 deck+paper 全文。
        orig = order[idx] if 0 <= idx < len(order) else None
        evs = []
        if orig is not None and emap_entries:
            for e in emap_entries:
                try:
                    if int(e.get("slide", 0)) == orig:
                        evs.append(e)
                except Exception:  # noqa: BLE001
                    pass
        scope_parts, used_pages = [], []
        for e in evs:
            try:
                pg = int(e.get("page"))
            except Exception:  # noqa: BLE001
                continue
            if str(e.get("source", "") or "").lower() == "paper" and 1 <= pg <= len(paper_pages):
                scope_parts.append(norm(paper_pages[pg - 1]["text"]))
                used_pages.append("paper:p%d" % pg)
            elif 1 <= pg <= len(ground["pages"]):
                scope_parts.append(norm(ground["pages"][pg - 1]["text"]))
                used_pages.append("deck:p%d" % pg)
        foot_txt = ""
        if foot is not None and foot.has_text_frame:
            foot_txt = foot.text_frame.text
        pgs = [int(x) for x in re.findall(r"p(\d+)", foot_txt)]
        if not scope_parts:
            for p in pgs:
                if 1 <= p <= len(ground["pages"]):
                    scope_parts.append(norm(ground["pages"][p - 1]["text"]))
                    used_pages.append("deck:p%d" % p)
        scope = " ".join(scope_parts) if scope_parts else (paper + " " + paper_full)
        txt = " ".join([title.text if title is not None else "", claim] + bullets)
        for tok in NUM.findall(txt):
            t = tok.rstrip("%")
            if t not in scope and tok not in scope and t not in allowed and tok not in allowed:
                reasons.append("I1 number %r not traceable on anchor pages %s"
                               % (tok, used_pages or pgs or "ALL"))
        if len(bullets) > budget["max_bullets"]:
            reasons.append("I2 bullets=%d > %d" % (len(bullets), budget["max_bullets"]))
        for b in bullets:
            if units(b) > budget["max_bullet_units"]:
                reasons.append("I2 bullet too long (%d units)" % units(b))
        body_u = units(claim) + sum(units(b) for b in bullets)
        if body_u > budget["max_body_units"]:
            reasons.append("I2 body too dense (%d units > %d)" % (body_u, budget["max_body_units"]))
        try:
            notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        except Exception:  # noqa: BLE001
            notes = ""
        if not norm(notes):
            reasons.append("I3 notes empty")
        # I4 是"不要把原来的证据页脚改丢"；原本就没有页脚的页（标题/章节/路线页）不要求。
        if require_footer and foot is None:
            reasons.append("I4 evidence footer missing")
        return reasons

    for e in edits.get("edits", []):
        op = e.get("op", "")
        sld_list = prs.slides
        try:
            if op == "drop_slide":
                idx = int(e["slide"])
                n = len(sld_list._sldIdLst)
                if not (0 <= idx < n):
                    raise ValueError("slide index %s out of range 0..%d" % (idx, n - 1))
                rId = sld_list._sldIdLst[idx].get(
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                prs.part.drop_rel(rId)
                sld_list._sldIdLst.remove(sld_list._sldIdLst[idx])
                orig = order.pop(idx)
                log["applied"].append({"op": op, "slide": idx, "source_slide": orig})
                continue
            if op == "move_slide":
                a, b = int(e["from"]), int(e["to"])
                els = list(sld_list._sldIdLst)
                el = els[a]
                sld_list._sldIdLst.remove(el)
                n = len(sld_list._sldIdLst)
                sld_list._sldIdLst.insert(max(0, min(n, b)), el)
                orig = order.pop(a)
                order.insert(max(0, min(len(order), b)), orig)
                log["applied"].append({"op": op, "from": a, "to": b, "source_slide": orig})
                continue

            idx = int(e["slide"])
            slides = list(prs.slides)
            if not (0 <= idx < len(slides)):
                raise ValueError("slide index %s out of range" % idx)
            slide = slides[idx]
            title, body, cap, foot = parts(slide)
            had_footer = foot is not None
            claim, bullets = get_body(body)
            style = capture_body_style(body)
            before = {"title": title.text if title is not None else "", "claim": claim,
                      "bullets": list(bullets)}

            if op == "set_title":
                title.text = e.get("text", "")
            elif op == "set_claim":
                claim = e.get("text", "")
                set_body(body, claim, bullets, style)
            elif op == "set_notes":
                slide.notes_slide.notes_text_frame.text = e.get("text", "")
            elif op == "replace_bullet":
                i = int(e["index"])
                if not (0 <= i < len(bullets)):
                    raise ValueError("bullet index %d out of range" % i)
                bullets[i] = e.get("text", "")
                set_body(body, claim, bullets, style)
            elif op == "add_bullet":
                bullets.append(e.get("text", ""))
                set_body(body, claim, bullets, style)
            elif op == "remove_bullet":
                i = int(e["index"])
                bullets.pop(i)
                set_body(body, claim, bullets, style)
            elif op == "compress":
                lim = int(e.get("max_units", budget["max_body_units"]))
                dropped = 0
                while bullets and (units(claim) + sum(units(b) for b in bullets)) > lim:
                    bullets.pop()
                    dropped += 1
                set_body(body, claim, bullets, style)
                e["_dropped"] = dropped
            else:
                raise ValueError("unknown op %r" % op)

            reasons = check_slide(slide, idx, require_footer=had_footer)
            if reasons:
                # 回滚到编辑前，并记录
                if title is not None:
                    title.text = before["title"]
                set_body(body, before["claim"], before["bullets"], style)
                log["rejected"].append({"op": op, "slide": idx, "reasons": reasons,
                                        "edit": {k: v for k, v in e.items() if k != "_dropped"}})
            else:
                rec = {"op": op, "slide": idx}
                if "_dropped" in e:
                    rec["dropped_bullets"] = e["_dropped"]
                log["applied"].append(rec)
        except Exception as ex:  # noqa: BLE001
            log["rejected"].append({"op": op, "edit": e, "reasons": ["exception: %s" % ex]})

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    prs.save(args.out)
    sha = hashlib.sha256(open(args.out, "rb").read()).hexdigest()
    log["deck_out_sha256"] = sha
    log["slides_after"] = len(prs.slides)

    # 证据映射跟随页序：move/drop 后 slide 号与 slide_title 同步更新；被删页的证据单列
    if emap_entries is not None:
        mapping = {orig: new for new, orig in enumerate(order, 1)}
        updated, dropped_evidence = [], []
        for e in emap_entries:
            try:
                orig = int(e.get("slide", 0))
            except Exception:  # noqa: BLE001
                orig = 0
            if orig not in mapping:
                dropped_evidence.append(e)
                continue
            ne = dict(e)
            ne["slide"] = mapping[orig]
            try:
                sl = list(prs.slides)[ne["slide"] - 1]
                if sl.shapes.title is not None:
                    ne["slide_title"] = sl.shapes.title.text
            except Exception:  # noqa: BLE001
                pass
            updated.append(ne)
        updated.sort(key=lambda x: (x.get("slide", 0), x.get("page", 0)))
        out_map = args.evidence_map_out or args.evidence_map
        os.makedirs(os.path.dirname(os.path.abspath(out_map)) or ".", exist_ok=True)
        json.dump(updated, open(out_map, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if args.evidence_map_csv_out:
            os.makedirs(os.path.dirname(os.path.abspath(args.evidence_map_csv_out)) or ".", exist_ok=True)
            fields = ["slide", "slide_title", "page", "kind", "ref", "quote", "source"]
            with open(args.evidence_map_csv_out, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                for r in updated:
                    w.writerow({k: r.get(k, "") for k in fields})
        log["evidence_map"] = {"in": os.path.abspath(args.evidence_map),
                               "out": os.path.abspath(out_map),
                               "kept": len(updated), "dropped_evidence": len(dropped_evidence),
                               "csv": os.path.abspath(args.evidence_map_csv_out)
                               if args.evidence_map_csv_out else None}

    # 版本账：versions.json 追加一条
    vpath = os.path.join(os.path.dirname(os.path.abspath(args.out)), "versions.json")
    vers = []
    if os.path.exists(vpath):
        try:
            vers = json.load(open(vpath, encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            vers = []
    vers.append({"version": len(vers) + 1, "file": os.path.basename(args.out), "sha256": sha,
                 "slides": len(prs.slides), "applied": len(log["applied"]),
                 "rejected": len(log["rejected"]), "stage": "edited",
                 "time": datetime.datetime.now().isoformat(timespec="seconds")})
    json.dump(vers, open(vpath, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log["versions"] = vpath

    if args.log:
        os.makedirs(os.path.dirname(os.path.abspath(args.log)) or ".", exist_ok=True)
        json.dump(log, open(args.log, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("edit_deck: applied=%d rejected=%d slides=%d -> %s"
          % (len(log["applied"]), len(log["rejected"]), len(prs.slides), args.out))
    for r in log["rejected"][:10]:
        print("  - REJECT", r.get("op"), r.get("slide"), r.get("reasons", [])[:2])
    sys.exit(0)


if __name__ == "__main__":
    main()
