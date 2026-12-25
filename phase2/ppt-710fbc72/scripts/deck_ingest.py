#!/usr/bin/env python3
"""deck_ingest.py — 把给定的起始演示稿（starting deck）读成可追溯的页级大纲 + ground。

适用：输入里已经有"起始稿/已有 deck"，任务要求把它迁移/适配到目标模板，或在不换母版的前提下修版式。
它只做"读 + 结构化"：标题、正文、备注、图片、表格、来源页号全部保留；不做科学判断、不补造内容。

用法:
  python scripts/deck_ingest.py --deck /input/start.pptx \
      --out /app/work/outline.json --ground /app/work/ground_deck/ground.json \
      --asset-dir /app/work/assets --map /app/work/migration_map.json \
      [--notes-out /app/work/source_notes.json] [--case /input/case.json] \
      [--slide-limit N] [--template /input/target.pptx]

输出:
  outline.json  与 outline_lint / build_deck 同一契约；每页带 source（起始稿页号/原版式）
  ground.json   以"起始稿页"为 page 的 ground（引文逐字核验、数字可追溯都以它为准）
  图片原样写到 asset-dir，outline 里用相对于 outline.json 的路径引用
  表格写进 outline[].table（超行/超列截断并记录）
  超出密度预算的文字移入 notes，不删除；原备注在 notes-out 里另存

退出码: 0 成功（哪怕有页面降级，也会把降级写进 uncertainty）；3 输入不可读。
"""
import argparse
import hashlib
import json
import os
import re
import sys

CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
FIGREF = re.compile(r"(?:Fig(?:ure)?s?\.?\s*(\d+)|Table\s*(\d+)|图\s*(\d+)|表\s*(\d+))", re.I)
PLACEHOLDER_HINTS = ("click to add", "click icon", "单击此处", "click to edit master")
SKIP_NAME = re.compile(r"(footer|slide number|date placeholder|EVIDENCE_FOOTER|FIG_CAPTION|页脚|页码|日期)", re.I)
MAX_TABLE_ROWS, MAX_TABLE_COLS = 12, 8


def norm_ws(s):
    return re.sub(r"\s+", " ", (s or "").replace("\u00ad", "")).strip()


def norm_compare(s):
    s = (s or "").replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def units(s):
    return sum(2 if CJK.match(ch) else 1 for ch in (s or ""))


def grams(s, n=3):
    t = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", norm_compare(s)).strip()
    if not t:
        return set()
    return {t[i:i + n] for i in range(max(0, len(t) - n + 1))}


def overlap(a, b):
    ga = grams(a)
    if not ga:
        return 0.0
    return len(ga & grams(b)) / max(1, len(ga))


def clip_units(s, max_units):
    """按 lint 的 units 口径截断；尽量在英文单词边界断开。返回 (保留, 移出)。"""
    s = norm_ws(s)
    if units(s) <= max_units:
        return s, ""
    total, cut = 0, len(s)
    for i, ch in enumerate(s):
        u = 2 if CJK.match(ch) else 1
        if total + u > max_units:
            cut = i
            break
        total += u
    if 0 < cut < len(s) and s[cut - 1].isalnum() and s[cut].isalnum():
        # 切点落在英文单词中间：退到该词开头，避免把单词切成两半
        j = s.rfind(" ", 0, cut)
        if j > 0:
            cut = j
    head, tail = s[:cut].rstrip(" ,;:，；："), s[cut:].strip()
    if head and tail and head[-1].isalnum() and tail[0].isalnum() and len(head) > 40:
        j = head.rfind(" ")
        if j > max(8, len(head) * 0.75):
            tail = head[j:] + " " + tail
            head = head[:j].rstrip()
    return head, tail


def sha256_bytes(blob):
    return hashlib.sha256(blob).hexdigest()


def ph_type(sh):
    try:
        if sh.is_placeholder:
            return str(sh.placeholder_format.type).upper()
    except Exception:  # noqa: BLE001
        pass
    return ""


def is_title_shape(sh, slide):
    try:
        title = slide.shapes.title
        return title is not None and sh._element is title._element
    except Exception:  # noqa: BLE001
        return False


def is_picture(sh):
    try:
        st = str(sh.shape_type).upper() if sh.shape_type is not None else ""
    except Exception:  # noqa: BLE001
        st = ""
    if "PICTURE" in st:
        return True
    try:
        return not getattr(sh, "has_chart", False) and hasattr(sh, "image") and sh.image is not None
    except Exception:  # noqa: BLE001
        return False


def iter_shapes(shapes):
    for sh in shapes:
        try:
            st = str(sh.shape_type).upper() if sh.shape_type is not None else ""
        except Exception:  # noqa: BLE001
            st = ""
        if "GROUP" in st:
            yield from iter_shapes(sh.shapes)
        else:
            yield sh


def skip_text_shape(sh):
    if SKIP_NAME.search(getattr(sh, "name", "") or ""):
        return True
    ptype = ph_type(sh)
    return "FOOTER" in ptype or "DATE" in ptype or "SLIDE_NUMBER" in ptype


def text_items(sh):
    if not getattr(sh, "has_text_frame", False):
        return []
    out = []
    try:
        for p in sh.text_frame.paragraphs:
            raw = norm_ws(p.text)
            if not raw:
                continue
            low = raw.lower()
            if any(h in low for h in PLACEHOLDER_HINTS):
                continue
            for part in re.split(r"[\n\v]+", raw):
                part = norm_ws(part)
                if part:
                    out.append({"text": part, "level": int(p.level or 0)})
    except Exception:  # noqa: BLE001
        pass
    return out


def slide_notes(slide):
    try:
        if slide.has_notes_slide:
            return norm_ws(slide.notes_slide.notes_text_frame.text)
    except Exception:  # noqa: BLE001
        pass
    return ""


def chart_rows(chart):
    """从 python-pptx chart 读 categories/series，转成可编辑表格行；读不到返回 None。"""
    try:
        plots = list(getattr(chart, "plots", []) or [])
        plot = plots[0] if plots else None
        if plot is None:
            return None
        cats = [norm_ws(str(c)) for c in list(getattr(plot, "categories", []) or [])]
        series = list(getattr(plot, "series", []) or [])
        if not series:
            series = list(getattr(chart, "series", []) or [])
        if not series:
            return None
        header = ["类别"] + [norm_ws(str(getattr(s, "name", "") or ("Series %d" % (i + 1))))
                             for i, s in enumerate(series)]
        rows = [header[:MAX_TABLE_COLS]]
        n = min(len(cats), MAX_TABLE_ROWS - 1)
        for i in range(n):
            row = [cats[i]]
            for s in series[: max(0, MAX_TABLE_COLS - 1)]:
                try:
                    vals = list(s.values)
                    v = vals[i] if i < len(vals) else ""
                except Exception:  # noqa: BLE001
                    v = ""
                if v is None:
                    v = ""
                elif isinstance(v, (int, float)):
                    v = "%g" % v
                row.append(str(v))
            rows.append(row[:MAX_TABLE_COLS])
        if len(cats) > n:
            rows.append(["其余 %d 行未转出" % (len(cats) - n)] + [""] * (len(rows[0]) - 1))
        if len(series) > MAX_TABLE_COLS - 1:
            rows[0][-1] = rows[0][-1] + "…"
        return rows
    except Exception:  # noqa: BLE001
        return None


def read_slide(slide, idx, asset_dir, dedupe, image_out):
    """读一页：标题、正文段、图片、表格、图表、备注、原版式。只读源文件。"""
    rec = {"title": "", "paras": [], "images": [], "tables": [], "charts": [], "chart_tables": [],
           "table_origin": "", "notes": slide_notes(slide),
           "layout": slide.slide_layout.name, "type": "content", "texts_all": [], "ph_counts": {}}
    try:
        if slide.shapes.title is not None:
            rec["title"] = norm_ws(slide.shapes.title.text)
    except Exception:  # noqa: BLE001
        pass

    shapes = []
    try:
        shapes = sorted(iter_shapes(slide.shapes), key=lambda s: (s.top or 0, s.left or 0))
    except Exception:  # noqa: BLE001
        shapes = list(iter_shapes(slide.shapes))

    img_k = 0
    for sh in shapes:
        if is_title_shape(sh, slide) or skip_text_shape(sh):
            continue
        ptype = ph_type(sh)
        rec["ph_counts"][ptype] = rec["ph_counts"].get(ptype, 0) + 1
        try:
            if is_picture(sh):
                img = sh.image
                blob = img.blob
                ext = (getattr(img, "ext", "") or "png").lower().replace("jpeg", "jpg")
                digest = sha256_bytes(blob)
                if digest in dedupe:
                    path = dedupe[digest]
                else:
                    img_k += 1
                    path = os.path.join(asset_dir, "slide%02d_img%d.%s" % (idx, img_k, ext))
                    with open(path, "wb") as f:
                        f.write(blob)
                    dedupe[digest] = path
                size = None
                try:
                    size = list(img.size)
                except Exception:  # noqa: BLE001
                    pass
                rec["images"].append({"path": path, "sha256": digest, "size": size,
                                      "name": getattr(sh, "name", "")})
                image_out.setdefault(idx, []).append({"path": path, "sha256": digest})
                continue
            if getattr(sh, "has_table", False) and sh.has_table:
                rows = []
                for row in sh.table.rows:
                    rows.append([norm_ws(c.text) for c in row.cells])
                rec["tables"].append(rows)
                rec["texts_all"].extend(" ".join(r) for r in rows)
                continue
            if getattr(sh, "has_chart", False) and sh.has_chart:
                rec["charts"].append({"name": getattr(sh, "name", ""),
                                      "chart_type": str(getattr(sh.chart, "chart_type", ""))})
                rows = chart_rows(sh.chart)
                if rows:
                    rec["chart_tables"].append(rows)
                continue
            if getattr(sh, "has_text_frame", False):
                items = text_items(sh)
                rec["paras"].extend(items)
                rec["texts_all"].extend(x["text"] for x in items)
        except Exception:  # noqa: BLE001
            continue

    # 去重（同页完全相同的段只留一次，保持顺序）
    seen, paras = set(), []
    for p in rec["paras"]:
        key = norm_compare(p["text"])
        if not key or key in seen or key == norm_compare(rec["title"]):
            continue
        seen.add(key)
        paras.append(p)
    rec["paras"] = paras
    # 本页没有真实表格时，把 chart 数据转成原生可编辑表（避免迁移后图/数据消失）
    if not rec["tables"] and rec["chart_tables"]:
        rec["tables"].append(rec["chart_tables"][0])
        rec["table_origin"] = "chart"
        rec["texts_all"].extend(" ".join(r) for r in rec["chart_tables"][0])
    return rec


def classify(idx, rec):
    low = (rec["title"] + " " + rec["layout"]).lower()
    if idx == 1 and ("title" in rec["layout"].lower() or "标题" in rec["layout"] or not rec["paras"]):
        return "title"
    if rec["tables"]:
        return "table"
    if rec["images"]:
        return "figure"
    if not rec["paras"]:
        if re.search(r"(agenda|目录|outline|contents)", low):
            return "agenda"
        if re.search(r"(section|章节|过渡|divider)", low):
            return "section"
        return "section" if idx > 1 else "title"
    if re.search(r"(agenda|目录|outline|contents)", low) and len(rec["paras"]) <= 5:
        return "agenda"
    return "content"


CUE = {
    "title": "开场一句话点题：这稿要讲什么、给谁听；提示后面每页都能回查起始稿页号。",
    "agenda": "用十秒带过路线，不展开细节；让大家知道后面按这条线走。",
    "section": "过渡页停半拍，提示进入下一部分；不要在这页补新结论。",
    "figure": "先指图说明它来自起始稿哪一页，再讲图中最关键的一处；不把整段题注念完。",
    "table": "先读表头和最关键的对比行，再解释口径；被问到再翻起始稿原页。",
    "content": "先念本页第一句主张，再按要点展开；问到细节时翻回起始稿对应页。",
}


def make_title(idx, rec):
    title = rec["title"]
    if not title:
        if rec["paras"]:
            title = rec["paras"][0]["text"]
        elif rec["images"]:
            title = "图：起始稿第 %d 页" % idx
        else:
            title = "第 %d 页" % idx
    source_title = title
    clipped, tail = clip_units(title, 46)
    if tail:
        title = (clipped + "…") if clipped else title[:46]
    return title, source_title, (("原标题续：" + tail) if tail else "")


def make_evidence(stype, title, claim, bullets, notes, page_text, idx, rec):
    if stype in ("title", "section", "agenda"):
        return []
    cands = []
    for c in [claim] + list(bullets) + [title, notes]:
        c = norm_ws(c)
        # outline_lint 的 E1 按字符数要求 >=12；中文 9 个字虽然 units 够，但仍会被拒。
        if len(c) >= 12 and units(c) >= 12 and norm_compare(c) in norm_compare(page_text):
            cands.append(c)
    if not cands:
        if len(page_text) >= 12 and units(page_text) >= 12:
            cands = [norm_ws(page_text)]
        else:
            return []
    kind = "figure" if stype == "figure" else ("table" if stype == "table" else "text")
    quote = cands[0]
    if units(quote) > 420:
        quote, _ = clip_units(quote, 420)
    return [{"page": idx, "kind": kind, "ref": "起始稿", "quote": quote}]


def pick_mainline(slides):
    def find(pattern, fallback_idx=0):
        rx = re.compile(pattern, re.I)
        for s in slides:
            if s["type"] in ("title",):
                continue
            text = (s.get("title", "") + " " + s.get("claim", "") + " " + " ".join(s.get("bullets", [])))
            if rx.search(text):
                return s.get("claim") or s.get("title")
        if fallback_idx < len(slides):
            s = slides[fallback_idx]
            return s.get("claim") or s.get("title") or ""
        return ""

    content = [s for s in slides if s["type"] not in ("title", "agenda", "section")]
    first = content[0] if content else (slides[0] if slides else {})
    question = find(r"(问题|背景|引言|动机|目标|challenge|problem|background|introduction|motivation|question)",
                    0 if not content else slides.index(first)) or (first.get("claim") or first.get("title") or "")
    method = find(r"(方法|模型|框架|架构|算法|设计|流程|method|approach|model|framework|architecture|pipeline|design)")
    result = find(r"(结果|实验|性能|评估|效果|result|experiment|evaluation|performance|benchmark)")
    limitation = find(r"(局限|不足|讨论|未来|结论|limitation|discussion|conclusion|future)")
    if not method:
        method = content[1].get("claim") or content[1].get("title") if len(content) > 1 else (question or "见起始稿")
    if not result:
        result = content[-1].get("claim") or content[-1].get("title") if content else (question or "见起始稿")
    if not limitation:
        limitation = "起始稿未单列局限；如需补充，请在 outline.json 的 limitation 页写明原文依据"
    return {"question": question or "见起始稿前部", "method": method or "见起始稿方法页",
            "key_result": result or "见起始稿结果页", "limitation": limitation}


def find_case_id(case):
    if not isinstance(case, dict):
        return None
    for k in ("case_id", "caseId", "caseID", "id"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    inner = case.get("case")
    if isinstance(inner, dict):
        return find_case_id(inner)
    return None


def case_slide_limit(case):
    exact = {"slide_limit", "max_slides", "max_slide_count", "target_slide_count", "target_slides",
             "slides_max", "max_pages", "page_limit", "slide_count", "页数", "页数上限",
             "目标页数", "最多页数"}
    exclude = re.compile(r"(source|original|input|start|起始|原稿|源)", re.I)
    hits = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                nk = str(k).strip().lower().replace("-", "_").replace(" ", "_")
                if nk in exact and not exclude.search(nk):
                    try:
                        iv = int(v)
                        if 0 < iv < 200:
                            hits.append(iv)
                    except Exception:  # noqa: BLE001
                        pass
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(case)
    return min(hits) if hits else None


def enforce_limit(slides, mapinfo, limit):
    if not limit or len(slides) <= limit:
        return slides
    keep = [True] * len(slides)
    order = sorted(range(1, len(slides) - 1),
                   key=lambda i: (0 if slides[i]["type"] in ("section", "agenda") else 1, -i))
    for i in order:
        if sum(keep) <= limit:
            break
        keep[i] = False
    out = []
    for i, s in enumerate(slides):
        if keep[i]:
            out.append(s)
        else:
            mapinfo["dropped"].append({"source_slide": i + 1, "title": s.get("title", ""),
                                       "type": s.get("type", ""),
                                       "reason": "超出 slide_limit=%d，按 section/agenda→尾部内容 的顺序删除" % limit})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ground", required=True)
    ap.add_argument("--asset-dir", default="")
    ap.add_argument("--map", default="")
    ap.add_argument("--notes-out", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--slide-limit", type=int, default=0)
    ap.add_argument("--template", default="")
    args = ap.parse_args()

    if not os.path.exists(args.deck):
        print("INPUT_MISSING:", args.deck)
        sys.exit(3)
    try:
        from pptx import Presentation  # type: ignore
    except Exception as e:  # noqa: BLE001
        print("PPTX_UNAVAILABLE:", e)
        sys.exit(3)

    try:
        prs = Presentation(args.deck)
    except Exception as e:  # noqa: BLE001
        print("DECK_UNREADABLE:", e)
        sys.exit(3)

    case = None
    if args.case and os.path.exists(args.case):
        try:
            case = json.load(open(args.case, encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            case = None
    limit = args.slide_limit or case_slide_limit(case)
    outline_dir = os.path.dirname(os.path.abspath(args.out))
    asset_dir = args.asset_dir or os.path.join(outline_dir, "assets")
    os.makedirs(asset_dir, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.ground)), exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)

    dedupe, image_out, source_notes = {}, {}, {}
    slides, ground_pages, captions, sections, mapinfo = [], [], [], [], {
        "source": os.path.abspath(args.deck), "target_template": os.path.abspath(args.template) if args.template else None,
        "slides": [], "dropped": []}
    uncertainties = []

    for idx, slide in enumerate(prs.slides, 1):
        rec = read_slide(slide, idx, asset_dir, dedupe, image_out)
        stype = classify(idx, rec)
        title, source_title, title_tail = make_title(idx, rec)
        paras = rec["paras"]
        if stype == "title":
            claim = paras[0]["text"] if paras else ""
            rest_paras = paras[1:]
        else:
            claim = paras[0]["text"] if paras else ""
            rest_paras = paras[1:]
        if stype not in ("title", "section", "agenda") and not claim:
            claim = title if stype != "title" else ""
        claim, claim_tail = clip_units(claim, 120)
        overflow = []
        if title_tail:
            overflow.append(title_tail)
        if claim_tail:
            overflow.append("主张续：" + claim_tail)
        bullets, total = [], units(claim)
        for p in rest_paras:
            txt = p["text"]
            if units(txt) > 110:
                head, tail = clip_units(txt, 110)
                if tail:
                    overflow.append("要点续：" + tail)
                txt = head
            if not txt:
                continue
            if len(bullets) >= 5:
                overflow.append("超出 5 条：" + txt)
                continue
            if total + units(txt) > 380:
                overflow.append("超出密度预算：" + txt)
                continue
            bullets.append(txt)
            total += units(txt)

        # 图片路径改为相对 outline.json 的路径
        images_rel = []
        for im in rec["images"]:
            images_rel.append(os.path.relpath(im["path"], outline_dir).replace("\\", "/"))
        table = None
        if rec["tables"]:
            rows = rec["tables"][0]
            if len(rows) > MAX_TABLE_ROWS:
                overflow.append("表格其余 %d 行未上页（原稿共 %d 行）" % (len(rows) - MAX_TABLE_ROWS, len(rows)))
                rows = rows[:MAX_TABLE_ROWS]
            if rows and len(rows[0]) > MAX_TABLE_COLS:
                overflow.append("表格其余 %d 列未上页" % (len(rows[0]) - MAX_TABLE_COLS))
                rows = [r[:MAX_TABLE_COLS] for r in rows]
            if rows:
                table = {"columns": rows[0], "rows": rows[1:]}

        source_line = "来源：起始稿第 %d 页，原版式「%s」。" % (idx, rec["layout"])
        orig_notes = rec["notes"]
        if orig_notes:
            source_notes[str(idx)] = {"deck": os.path.abspath(args.deck), "slide": idx,
                                      "layout": rec["layout"], "notes": orig_notes}
        notes_origin = "source" if orig_notes else "generated"
        candidate = " ".join(x for x in [orig_notes, source_line] + overflow if x)
        visible_for_notes = " ".join([title, claim] + bullets)
        if not candidate.strip():
            candidate = CUE.get(stype, CUE["content"])
        # 迁移页的备注来自起始稿，必须保留；即使与页面文字重合也不删（只记为 source notes）。
        # 自动生成的备注仍要求不复述页面。
        if notes_origin != "source" and overlap(candidate, visible_for_notes) > 0.35:
            candidate = " ".join(x for x in [CUE.get(stype, CUE["content"]), source_line] + overflow if x)
        if notes_origin != "source" and overlap(candidate, visible_for_notes) > 0.35:
            candidate = "见起始稿第 %d 页。" % idx
        notes = norm_ws(candidate)
        if len(notes) > 1800:
            notes = notes[:1800].rstrip() + "…（原备注全文见 source_notes.json）"

        all_orig = " ".join([source_title] + rec["texts_all"])
        page_text = " ".join([all_orig, notes, orig_notes])
        slide_out = {"id": idx, "type": stype, "title": title, "claim": claim, "bullets": bullets,
                     "evidence": [], "notes": notes}
        if images_rel:
            slide_out["image"] = images_rel[0]
            if len(images_rel) > 1:
                slide_out["images"] = images_rel
                slide_out["extra_images_note"] = "原稿本页共 %d 张图，全部保留在 assets/" % len(images_rel)
        if table:
            slide_out["table"] = table
        if rec["charts"]:
            slide_out["charts"] = rec["charts"]
            if rec.get("table_origin") == "chart":
                slide_out["table_origin"] = "chart"
                overflow.append("原稿本页含图表对象 %d 个；已把 chart 数据转成原生可编辑表" % len(rec["charts"]))
                if table and any(str(r[0]).startswith("其余 ") for r in table.get("rows", [])):
                    uncertainties.append({"category": "cannot_judge",
                                          "detail": "起始稿第 %d 页 chart 行数过多，表格已截断（见 notes）" % idx})
            else:
                overflow.append("原稿本页含图表对象 %d 个，已保留来源记录；图表数据需人工复核" % len(rec["charts"]))
        if stype == "figure" and not images_rel:
            uncertainties.append({"category": "cannot_judge",
                                  "detail": "起始稿第 %d 页为图页但未读到可导出的图片对象" % idx})
        slide_out["source"] = {"deck": os.path.abspath(args.deck), "slide": idx, "layout": rec["layout"],
                               "source_title": source_title, "type": stype,
                               "has_table": bool(table), "images": images_rel,
                               "table_origin": rec.get("table_origin", ""),
                               "notes_origin": notes_origin}
        if rec["notes"] and orig_notes and orig_notes not in notes:
            slide_out["source_notes"] = orig_notes
        slide_out["evidence"] = make_evidence(stype, title, claim, bullets, notes, page_text, idx, rec)
        slides.append(slide_out)

        ground_pages.append({"page": idx, "chars": len(page_text), "text": page_text, "source_slide": idx})
        for m in FIGREF.finditer(" ".join([source_title, claim] + bullets + [orig_notes])):
            ref = next(g for g in m.groups() if g)
            captions.append({"kind": "figure" if "fig" in m.group(0).lower() or "图" in m.group(0) else "table",
                             "num": ref, "page": idx, "text": source_title or title,
                             "source": "starting_deck_reference"})
        if stype == "section":
            sections.append({"page": idx, "num": "", "title": title})

    pre_limit = len(slides)
    slides = enforce_limit(slides, mapinfo, limit)
    for i, s in enumerate(slides, 1):
        s["id"] = i
    mapinfo["slides"] = [{"source_slide": s["source"]["slide"], "new_slide": s["id"],
                          "type": s["type"], "layout": s["source"]["layout"], "title": s["title"],
                          "images": s.get("source", {}).get("images", []),
                          "has_table": s.get("source", {}).get("has_table", False)}
                         for s in slides]
    if pre_limit != len(slides):
        uncertainties.append({"category": "cannot_judge",
                              "detail": "起始稿共 %d 页，按 slide_limit=%d 删除了 %d 页；删除清单见 migration_map.json"
                                        % (pre_limit, limit, pre_limit - len(slides))})
    mainline = pick_mainline(slides)
    outline = {"case_id": find_case_id(case) or os.path.splitext(os.path.basename(args.deck))[0],
               "language": (case or {}).get("language", "zh") if isinstance(case, dict) else "zh",
               "audience": (case or {}).get("audience", "") if isinstance(case, dict) else "",
               "slide_limit": limit if limit else len(slides),
               "mainline": mainline, "slides": slides,
               "draft": False, "migration": True,
               "source": {"kind": "starting_deck", "deck": os.path.abspath(args.deck),
                          "template": os.path.abspath(args.template) if args.template else None,
                          "total_source_slides": pre_limit, "kept_slides": len(slides)},
               "uncertainty": uncertainties}
    ground = {"pdf": os.path.abspath(args.deck), "deck": os.path.abspath(args.deck),
              "page_count": len(ground_pages), "extractor": "python-pptx",
              "source": "starting_deck", "pages": ground_pages, "captions": captions, "sections": sections}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(outline, f, ensure_ascii=False, indent=1)
    with open(args.ground, "w", encoding="utf-8") as f:
        json.dump(ground, f, ensure_ascii=False, indent=1)
    if args.map:
        os.makedirs(os.path.dirname(os.path.abspath(args.map)) or ".", exist_ok=True)
        json.dump(mapinfo, open(args.map, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if args.notes_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.notes_out)) or ".", exist_ok=True)
        json.dump(source_notes, open(args.notes_out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    n_img = sum(len(s.get("images", [])) if s.get("images") else (1 if s.get("image") else 0) for s in slides)
    n_tab = sum(1 for s in slides if s.get("table"))
    print("deck_ingest: slides=%d (source=%d) images=%d tables=%d notes=%d -> %s"
          % (len(slides), pre_limit, n_img, n_tab, sum(1 for s in slides if s.get("notes")), args.out))
    for u in uncertainties:
        print("  ! %s: %s" % (u["category"], u["detail"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
