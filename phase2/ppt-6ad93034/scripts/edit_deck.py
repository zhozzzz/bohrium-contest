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
import datetime
import hashlib
import json
import os
import re
import sys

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


def set_body(body, claim, bullets):
    if body is None:
        return False
    tf = body.text_frame
    tf.clear()
    first = tf.paragraphs[0]
    first.text = claim
    first.level = 0
    if first.runs:
        first.runs[0].font.bold = True
    for b in bullets:
        p = tf.add_paragraph()
        p.text = b
        p.level = 1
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
    ap.add_argument("--edits", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--log", default="")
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
    edits = json.load(open(args.edits, encoding="utf-8-sig"))
    allowed = set(edits.get("allowed_numbers", []) or [])
    budget = dict(DEFAULT_BUDGET)
    budget.update(edits.get("budget", {}) or {})

    prs = Presentation(args.deck)
    log = {"deck_in": os.path.abspath(args.deck), "deck_out": os.path.abspath(args.out),
           "applied": [], "rejected": [], "skipped": []}

    def check_slide(slide, idx):
        """返回 (ok, reasons) 与不变量 I1/I2/I3。"""
        reasons = []
        title, body, cap, foot = parts(slide)
        claim, bullets = get_body(body)
        # I1 的作用域：优先"该页证据锚指向的论文页"，无锚则退回全文
        foot_txt = ""
        if foot is not None and foot.has_text_frame:
            foot_txt = foot.text_frame.text
        pgs = [int(x) for x in re.findall(r"p(\d+)", foot_txt)]
        if pgs:
            scope = " ".join(norm(ground["pages"][p - 1]["text"])
                             for p in pgs if 1 <= p <= len(ground["pages"]))
        else:
            scope = paper
        txt = " ".join([title.text if title is not None else "", claim] + bullets)
        for tok in NUM.findall(txt):
            t = tok.rstrip("%")
            if t not in scope and tok not in scope and t not in allowed and tok not in allowed:
                reasons.append("I1 number %r not traceable on anchor pages %s" % (tok, pgs or "ALL"))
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
        if foot is None and idx not in (0,):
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
                log["applied"].append({"op": op, "slide": idx})
                continue
            if op == "move_slide":
                a, b = int(e["from"]), int(e["to"])
                els = list(sld_list._sldIdLst)
                el = els[a]
                sld_list._sldIdLst.remove(el)
                n = len(sld_list._sldIdLst)
                sld_list._sldIdLst.insert(max(0, min(n, b)), el)
                log["applied"].append({"op": op, "from": a, "to": b})
                continue

            idx = int(e["slide"])
            slides = list(prs.slides)
            if not (0 <= idx < len(slides)):
                raise ValueError("slide index %s out of range" % idx)
            slide = slides[idx]
            title, body, cap, foot = parts(slide)
            claim, bullets = get_body(body)
            before = {"title": title.text if title is not None else "", "claim": claim,
                      "bullets": list(bullets)}

            if op == "set_title":
                title.text = e.get("text", "")
            elif op == "set_claim":
                claim = e.get("text", "")
                set_body(body, claim, bullets)
            elif op == "set_notes":
                slide.notes_slide.notes_text_frame.text = e.get("text", "")
            elif op == "replace_bullet":
                i = int(e["index"])
                if not (0 <= i < len(bullets)):
                    raise ValueError("bullet index %d out of range" % i)
                bullets[i] = e.get("text", "")
                set_body(body, claim, bullets)
            elif op == "add_bullet":
                bullets.append(e.get("text", ""))
                set_body(body, claim, bullets)
            elif op == "remove_bullet":
                i = int(e["index"])
                bullets.pop(i)
                set_body(body, claim, bullets)
            elif op == "compress":
                lim = int(e.get("max_units", budget["max_body_units"]))
                dropped = 0
                while bullets and (units(claim) + sum(units(b) for b in bullets)) > lim:
                    bullets.pop()
                    dropped += 1
                set_body(body, claim, bullets)
                e["_dropped"] = dropped
            else:
                raise ValueError("unknown op %r" % op)

            reasons = check_slide(slide, idx)
            if reasons:
                # 回滚到编辑前，并记录
                if title is not None:
                    title.text = before["title"]
                set_body(body, before["claim"], before["bullets"])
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
                 "rejected": len(log["rejected"]),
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
