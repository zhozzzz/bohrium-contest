#!/usr/bin/env python3
"""run_g04.py — G04 文字修正与中英双语排版：一条命令产出

  1) label_plan.json   每个目标标签的：原文字、语言版本、目标文字、换行/字号/位置参数
  2) label_check.json  标签核对结果（逐项：目标标签 / 实际文字 / 是否正确 / 语言版本 / 位置与重叠）
  3) updated.svg / updated.png / overlay.svg + prompt_for_image_model.md（按源图类型与可用工具自动选）
  4) edit_spec.json、report.md、result.json（开头先写 partial 骨架，结束时按实际完成度覆盖）

硬规则：目标文字只取自 case 的替换文本或已确认对照表——不翻译术语、不删科学限定语、不改语言版本。
异常也写 partial 产物并 exit 0。
"""
import argparse
import json
import os
import re
import shutil
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import layout_kit as K  # noqa: E402

IMAGE_EXT = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".pdf")
LANG_KEYS = ("language", "output_language", "target_language", "lang", "output_lang", "output_version", "version",
             "语言", "输出语言", "目标语言", "语言版本", "输出语言版本")
LABEL_KEYS = ("labels", "label_edits", "edits", "replacements", "label_targets", "targets", "text_edits", "label_fixes",
              "text_fixes", "annotations", "items", "modifications", "changes", "labels_to_fix", "label_list",
              "文字修正", "标签", "标签列表", "修改项")
GLOSS_KEYS = ("glossary", "terms", "translation_table", "bilingual_pairs", "bilingual_table", "term_map", "name_map",
              "对照表", "中英对照表", "术语表", "中英对照")
FONT_KEYS = ("fonts", "font_requirements", "font_requirement", "font", "font_family", "font_name", "font_type",
             "typeface", "typography", "fonts_required", "字体", "字体要求", "字体族")
IMAGE_KEYS = ("image", "input_image", "figure", "source_image", "image_path", "figure_path", "file", "base_image",
              "original_image", "input_figure", "图片", "原图", "图稿")


def _first(case, keys):
    for k in keys:
        if k in case and case[k] not in (None, "", [], {}):
            return case[k]
    return None


def _as_path(v, indir):
    if isinstance(v, dict):
        for k in ("path", "file", "src", "name", "filename"):
            if isinstance(v.get(k), str):
                v = v[k]
                break
    if not isinstance(v, str):
        return None
    for c in (v, os.path.join(indir, v), os.path.join(indir, os.path.basename(v))):
        if os.path.exists(c):
            return c
    return None


def find_image(case, indir):
    v = _first(case, IMAGE_KEYS)
    vals = v if isinstance(v, list) else [v]
    for it in vals:
        p = _as_path(it, indir)
        if p and p.lower().endswith(IMAGE_EXT):
            return p
    hits = []
    for fn in sorted(os.listdir(indir)) if os.path.isdir(indir) else []:
        if fn.lower().endswith(IMAGE_EXT):
            hits.append(os.path.join(indir, fn))
    return hits[0] if hits else None


def parse_glossary(case):
    """对照表 → {key: {zh, en}}；key 为中文或英文都可查。"""
    g = {}
    raw = _first(case, GLOSS_KEYS)
    items = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict):
                items.append((v.get("zh") or k, v.get("en") or v.get("english") or ""))
            elif isinstance(v, (list, tuple)) and len(v) >= 2:
                a, b = str(v[0]), str(v[1])
                items.append((a, b) if K.has_cjk(a) else (b, a))
            elif isinstance(v, str):
                (z, e) = K.split_bilingual(k + " | " + v) if (K.has_cjk(k) or K.has_cjk(v)) else (k, v)
                items.append((z, e))
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict):
                z = it.get("zh") or it.get("cn") or it.get("chinese") or it.get("中文")
                e = it.get("en") or it.get("english") or it.get("英文")
                if z or e:
                    items.append((z or "", e or ""))
            elif isinstance(it, (list, tuple)) and len(it) >= 2:
                a, b = str(it[0]), str(it[1])
                items.append((a, b) if K.has_cjk(a) else (b, a))
    for z, e in items:
        z, e = str(z or "").strip(), str(e or "").strip()
        if z or e:
            g[z] = {"zh": z, "en": e}
            if e:
                g[e] = {"zh": z, "en": e}
    return g


def parse_labels(case, lang, canvas, bbox_mode):
    raw = _first(case, LABEL_KEYS)
    if isinstance(raw, dict):
        raw = [dict(v, _key=k) if isinstance(v, dict) else {"_key": k, "replacement": v} for k, v in raw.items()]
    if not isinstance(raw, list):
        raw = []
    out = []
    for i, it in enumerate(raw):
        if not isinstance(it, dict):
            it = {"replacement": it}
        d = {str(k).lower(): v for k, v in it.items()}
        def pick(*keys):
            for k in keys:
                if k in d and d[k] not in (None, "", [], {}):
                    return d[k]
            return None
        lid = pick("id", "label_id", "name", "label", "target", "target_id", "obj", "object", "key", "_key", "标签", "编号")
        orig = pick("original", "from", "old", "bad", "before", "wrong", "current", "source_text", "original_text", "错字", "原文", "原文字")
        bbox = None
        for bk in ("bbox", "box", "rect", "region", "position", "location", "area", "label_bbox", "target_bbox", "coords", "bounding_box", "位置", "区域", "坐标"):
            if bk in d:
                bbox = K.norm_bbox(d[bk], canvas, bbox_mode)
                if bbox:
                    break
        dd = {"id": str(lid) if lid is not None else "L%02d" % (i + 1), "original": str(orig).strip() if orig is not None else "",
              "bbox": bbox, "raw": it}
        for k in ("text_zh", "zh", "chinese", "cn", "zh_text", "中文", "text_en", "en", "english", "en_text", "英文",
                  "replacement", "to", "new", "after", "correct", "good", "fixed", "replace", "updated", "target_text",
                  "replace_with", "new_text", "replacement_text", "text_new", "text", "正确文字", "替换文字", "bilingual",
                  "bilingual_text", "zh_en", "both", "双语"):
            if k in d and isinstance(d[k], str):
                dd[k] = d[k]
        for k in ("font", "font_family", "family", "font_path", "font_name", "typeface", "字体"):
            if k in d:
                dd["font"] = _font_name_of(d[k]) or d[k]
        for k in ("font_size", "size", "fontsize", "字号"):
            if k in d and isinstance(d[k], (int, float, str)):
                try:
                    dd["size"] = float(d[k])
                except Exception:  # noqa: BLE001
                    pass
        for k in ("align", "anchor", "text_anchor", "对齐"):
            if k in d:
                dd["anchor"] = str(d[k])
        out.append(dd)
    return out


def _font_name_of(v):
    """从字符串 / dict / list 里取字体族名。"""
    if isinstance(v, str):
        return v.strip() or None
    if isinstance(v, (list, tuple)):
        for it in v:
            n = _font_name_of(it)
            if n:
                return n
        return None
    if isinstance(v, dict):
        for k in ("family", "name", "font", "font_family", "font_name", "value", "face"):
            if isinstance(v.get(k), str) and v[k].strip():
                return v[k].strip()
    return None


def case_fonts(case, args):
    """读 case 的字体要求（支持 fonts / font_requirements / font / font_family / font_name / typeface / 字体 等；字符串/dict/列表）。"""
    v = _first(case, FONT_KEYS)
    zh = en = None
    if isinstance(v, dict):
        zh = _font_name_of(v.get("zh") or v.get("cn") or v.get("chinese") or v.get("中文") or v.get("cjk"))
        en = _font_name_of(v.get("en") or v.get("english") or v.get("latin") or v.get("英文") or v.get("western"))
        if not (zh or en):
            zh = en = _font_name_of(v)
    elif isinstance(v, (list, tuple)):
        en = _font_name_of(v)
    elif isinstance(v, str):
        en = v.strip() or None
    return (args.font_zh or zh or "Noto Sans CJK SC", args.font_en or en or "Arial")


def build_plan(case, indir, args, canvas_hint, glossary, fonts, log, un):
    lang_raw = _first(case, LANG_KEYS)
    lang = args.lang or K.norm_lang(lang_raw)
    labels = parse_labels(case, lang, canvas_hint, args.bbox_mode)
    if lang is None:
        both = any((l.get("text_zh") or l.get("zh") or (l.get("bilingual") or "")) and (l.get("text_en") or l.get("en")) for l in labels)
        any_zh = any(K.has_cjk(str(l.get("replacement") or l.get("to") or l.get("correct") or l.get("text") or l.get("original") or "")) for l in labels)
        lang = "bilingual" if both else ("zh" if any_zh else "en")
        un.append("case.json 未找到明确的语言要求字段；按标签文字推断为 %s（如与题面不符请用 --lang zh|en|bilingual 重跑）" % lang)
    log.append("语言要求：%s（%s）" % (lang, "case 字段：%r" % (lang_raw,) if lang_raw else "推断"))
    return lang, labels


def _canvas_from_image(path):
    if not path:
        return None
    try:
        if path.lower().endswith(".svg"):
            return K.svg_canvas(open(path, encoding="utf-8", errors="replace").read())
        try:
            from PIL import Image  # type: ignore
            return tuple(Image.open(path).size)
        except Exception:  # noqa: BLE001
            return None
    except Exception:  # noqa: BLE001
        return None


def expand_bbox(bbox, need_w, need_h, canvas, obstacles):
    """安全外扩框：在画布内、避让障碍框（其它标签框/估计文字框，重叠 >2% 视为碰撞）的前提下对称外扩，尽量接近 need_w × need_h。"""
    x, y, w, h = bbox
    W, H = canvas
    dx = min(max(0.0, (need_w - w) / 2.0), max(0.0, x), max(0.0, W - (x + w)))
    dy = min(max(0.0, (need_h - h) / 2.0), max(0.0, y), max(0.0, H - (y + h)))

    def collides(ddx, ddy):
        nb = (x - ddx, y - ddy, w + 2 * ddx, h + 2 * ddy)
        for ob in obstacles or []:
            if ob and K.overlap(nb, ob)[1] > 0.02:
                return True
        return False

    while (dx > 0.5 or dy > 0.5) and collides(dx, dy):
        dx *= 0.85
        dy *= 0.85
    if collides(dx, dy):
        dx = dy = 0.0
    return (x - dx, y - dy, w + 2 * dx, h + 2 * dy)


def plan_labels(labels, lang, args, canvas, fonts, glossary, log, un, obstacles=None):
    fz, fe = fonts
    W, H = (canvas or (1000, 600))
    plan = []
    for it in labels:
        zh_lines, en_lines, src_note = K.build_label_texts(it, lang, glossary)
        lang_ok, lang_detail = K.check_language(zh_lines, en_lines, lang)
        bbox0 = it.get("bbox")
        if not bbox0:
            bw, bh = W * 0.42, H * 0.14
            bw, bh = min(bw, 480.0), min(bh, 90.0)
            bbox0 = (W * 0.06, H * (0.06 + 0.10 * (len(plan) % 4)), bw, bh)
            un.append("标签 %s 没有给出位置/框：按默认区域摆放（%s）；请在 label_plan.json 里核对或按题面微调" % (it["id"], it.get("raw", {}).get("position_hint") or "左上默认"))
        bbox = tuple(float(v) for v in bbox0)
        raw_txt = " ".join(zh_lines + en_lines).strip()
        base = it.get("size") or args.base_size or max(8.0, min(bbox[3] * 0.55, 16.0 if len(raw_txt) <= 24 else 13.0))
        base = float(min(base, bbox[3] * 0.9 if bbox[3] else base))
        fit = K.fit_block(zh_lines, en_lines, bbox[2], bbox[3], base, it.get("font") or fz, it.get("font") or fe)
        box_expanded = None
        if not fit["fits"]:
            obs = [o for o in (obstacles or []) if o and K.overlap(o, bbox)[1] <= 0.3]
            newb = expand_bbox(bbox, fit["block_w"] + 4.0, fit["block_h"] + 4.0, (W, H), obs)
            if newb[2] > bbox[2] + 0.5 or newb[3] > bbox[3] + 0.5:
                fit2 = K.fit_block(zh_lines, en_lines, newb[2], newb[3], base, it.get("font") or fz, it.get("font") or fe)
                if fit2["block_w"] <= newb[2] + 0.01 and fit2["block_h"] <= newb[3] + 0.01:
                    fit2["fits"] = True
                box_expanded = {"from": [round(v, 2) for v in bbox], "to": [round(v, 2) for v in newb],
                                "why": "可读字号下限仍放不下 → 在不压盖其它标签/文字框与画布边界内安全外扩"}
                un.append("标签 %s 在原框内按可读字号（≥0.75×base 且 ≥11pt）放不下：已安全外扩框 %s → %s（避让其它标签/文字框与画布边界；位图路线未能避让图形元素；如与图形冲突请改用生图局部修复或人工微调）"
                          % (it["id"], box_expanded["from"], box_expanded["to"]))
                bbox = tuple(newb)
                fit = fit2
        if not fit["fits"]:
            un.append("标签 %s 在给定框 %.0f×%.0f 内放不下（在可读字号下限 %s pt 仍溢出，已按可读下限输出，不再缩到 7pt）：可能需要扩大框/减行或人工微调位置"
                      % (it["id"], bbox[2], bbox[3], fit.get("font_size")))
        x = bbox[0] + bbox[2] / 2.0
        y_top = bbox[1] + max(0.0, (bbox[3] - fit["block_h"]) / 2.0)
        if not fit["fits"]:
            y_top = bbox[1]
        actual = K.join_rendered(fit["lines"])
        zh_full = " ".join(zh_lines).strip()
        en_full = " ".join(en_lines).strip()
        if lang == "zh":
            required = zh_full
        elif lang == "en":
            required = en_full
        else:
            required = " ".join([t for t in (zh_full, en_full) if t]).strip()
        ex = bool(required) and (K.normalize_text(actual) == K.normalize_text(required))
        ex_compact = bool(required) and (K.compact_text(actual) == K.compact_text(required))
        rec = {"id": it["id"], "original": it.get("original", ""), "language": lang,
               "required_text": {"zh": zh_full, "en": en_full},
               "lines": fit["lines"], "font_size": fit["font_size"], "n_lines": fit["n_lines"],
               "font_size_ratio": round(float(fit["font_size"]) / float(base), 3) if base else None,
               "min_readable_size": fit.get("min_readable_size"), "base_size": round(float(base), 2),
               "block_w": fit["block_w"], "block_h": fit["block_h"], "fits": fit["fits"],
               "bbox": [round(v, 2) for v in bbox], "box_original": [round(v, 2) for v in bbox0], "box_expanded": box_expanded,
               "x": round(x, 2), "y_top": round(y_top, 2), "anchor": it.get("anchor") or "middle",
               "text_source": src_note, "language_ok": bool(lang_ok), "language_detail": lang_detail,
               "actual_text": actual, "exact_match": ex, "exact_match_compact": ex_compact,
               "norm_rule": "NFC + 空白折叠 + 边界拼接（CJK–CJK、左括号后、右括号/标点前不加空格，其余加 1 空格；不删空格）",
               "notes": []}
        if box_expanded:
            rec["notes"].append("框已安全外扩（见 box_expanded）")
        if ex_compact and not ex:
            rec["notes"].append("仅空格/换行差异（exact_match=false, compact=true）：给定文字里的空格未被改写")
            un.append("标签 %s 与要求文字只差空格（实际=%r，要求=%r）：如实记 exact_match=false" % (it["id"], actual[:40], required[:40]))
        if not lang_ok:
            rec["notes"].append(lang_detail)
            un.append("标签 %s 语言版本检查未通过：%s（不自行翻译；请核对 case 给的语言字段/替换文本）" % (it["id"], lang_detail))
        plan.append(rec)
    # 重叠检查（标签框两两）
    for i in range(len(plan)):
        for j in range(i + 1, len(plan)):
            a, b = plan[i]["bbox"], plan[j]["bbox"]
            area, ratio = K.overlap(a, b)
            if ratio > 0.15:
                plan[i]["notes"].append("与 %s 的框重叠 %.0f%%" % (plan[j]["id"], ratio * 100))
                plan[j]["notes"].append("与 %s 的框重叠 %.0f%%" % (plan[i]["id"], ratio * 100))
                un.append("标签 %s 与 %s 的框重叠 %.0f%%：若原图确实相邻请缩小字号/错行/微移，避免文字互相遮挡" % (plan[i]["id"], plan[j]["id"], ratio * 100))
    # 画布越界检查
    for p in plan:
        x, y, w, h = p["bbox"]
        inside = (x >= -1 and y >= -1 and x + w <= W + 1 and y + h <= H + 1)
        p["inside_canvas"] = bool(inside)
        if not inside:
            p["notes"].append("标签框超出画布范围")
    return plan


def sample_bg(src_image, bbox):
    """采样框外 4px 环带：返回 {fill, std, uniform, mode}。亮度标准差 ≤10 → 均匀（平涂）；>10 → 非均匀（行向渐变填补 + SKILL 指引生图局部修复与视觉核对）。"""
    try:
        from PIL import Image  # type: ignore
        im = Image.open(src_image).convert("RGB")
        W, H = im.size
        x, y, w, h = [int(round(v)) for v in bbox]
        x0, y0, x1, y1 = max(0, x - 4), max(0, y - 4), min(W, x + w + 4), min(H, y + h + 4)
        px = im.load()
        cols = []
        for xx in range(x0, x1):
            for yy in (y0, y1 - 1):
                if 0 <= yy < H and 0 <= xx < W:
                    cols.append(px[xx, yy])
        for yy in range(y0, y1):
            for xx in (x0, x1 - 1):
                if 0 <= xx < W and 0 <= yy < H:
                    cols.append(px[xx, yy])
        if not cols:
            return {"fill": (255, 255, 255), "std": 0.0, "uniform": True, "mode": "flat"}
        def L(c):
            return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]

        def med(pts):
            cs = [px[a0, b0] for (a0, b0) in pts if 0 <= a0 < W and 0 <= b0 < H]
            if not cs:
                return None
            cs = sorted(cs, key=L)
            return cs[len(cs) // 2]

        xs = list(range(x0, x1, max(1, (x1 - x0) // 12)))
        ys = list(range(y0, y1, max(1, (y1 - y0) // 8)))
        top = med([(xx, y0) for xx in xs] + [(xx, min(H - 1, y0 + 1)) for xx in xs])
        bot = med([(xx, y1 - 1) for xx in xs] + [(xx, max(0, y1 - 2)) for xx in xs])
        lef = med([(x0, yy) for yy in ys] + [(min(W - 1, x0 + 1), yy) for yy in ys])
        rig = med([(x1 - 1, yy) for yy in ys] + [(max(0, x1 - 2), yy) for yy in ys])
        grad = 0.0
        for p1, p2 in ((top, bot), (lef, rig)):
            if p1 is not None and p2 is not None:
                grad = max(grad, abs(L(p1) - L(p2)))
        lum = [L(c) for c in cols]
        mu = sum(lum) / len(lum)
        std = (sum((v - mu) ** 2 for v in lum) / len(lum)) ** 0.5
        srt = sorted(cols, key=L)
        fill = srt[len(srt) // 2]
        uniform = (std <= 10.0) and (grad <= 8.0)
        return {"fill": fill, "std": round(std, 2), "grad": round(grad, 2), "uniform": bool(uniform), "mode": "flat" if uniform else "gradient"}
    except Exception:  # noqa: BLE001
        return {"fill": (255, 255, 255), "std": 0.0, "uniform": True, "mode": "flat"}


def contract_value(key, info):
    k = str(key).lower()
    art = info["artifacts"]
    if k == "required_files":
        made = art.get("required_files") or {}
        outdir = os.path.dirname(art.get("report") or "")
        return [os.path.relpath(p, outdir).replace("\\", "/") for _, p in sorted(made.items()) if p and os.path.exists(p)]
    if any(w in k for w in ("label_check", "labelcheck", "label_check_result", "check", "核对", "verify", "labels_result", "label_report")):
        return art.get("label_check")
    if any(w in k for w in ("updated_image", "output_image", "image", "figure", "图片", "图稿", "updated_figure", "image_path")):
        return art.get("updated_image")
    if any(w in k for w in ("edit", "spec", "plan", "修改")):
        return art.get("edit_spec") or art.get("label_plan")
    if any(w in k for w in ("report", "markdown", "说明", "md")):
        return art.get("report")
    if any(w in k for w in ("prompt", "生图")):
        return art.get("prompt")
    if any(w in k for w in ("result", "json")):
        return art.get("result_json")
    if any(w in k for w in ("label", "标签")):
        return art.get("label_check")
    return None


def build_result(case, case_id, info, status):
    art = info["artifacts"]
    chk = info.get("label_check") or {}
    res = {"case_id": case_id, "status": status, "task": case.get("title") or case.get("name") or "",
           "language": info["language"], "artifacts": art,
           "summary": (chk.get("summary_text") or []), "n_targets": len(info["plan"]),
           "labels": [{"id": p["id"], "original": p["original"], "text": p["actual_text"], "exact": p["exact_match"], "language_ok": p["language_ok"]} for p in info["plan"]],
           "label_check": chk, "checks": chk.get("summary") or {}, "uncertainty": info["uncertainty"], "change_log": info["change_log"],
           "evidence": {"case": info.get("case_path"), "input_image": info.get("image_path"), "scripts": ["scripts/run_g04.py", "scripts/layout_kit.py"]}}
    oc = case.get("output_contract")
    notes = []
    if isinstance(oc, dict):
        for k, v in oc.items():
            if k not in res:
                res[k] = contract_value(k, info)
                notes.append(k)
                if res[k] is None:
                    info["uncertainty"].append("output_contract 字段 `%s` 未识别（无对应产物），result.json 中置 null，不编造" % k)
    elif isinstance(oc, list):
        for k in oc:
            kk = k if isinstance(k, str) else str(k)
            if kk not in res:
                res[kk] = contract_value(kk, info)
                notes.append(kk)
                if res[kk] is None:
                    info["uncertainty"].append("output_contract 字段 `%s` 未识别（无对应产物），result.json 中置 null，不编造" % kk)
    res["output_contract_notes"] = notes
    res["required_files"] = contract_value("required_files", info) if (isinstance(oc, dict) and ("required_files" in oc)) else res.get("required_files")
    return res


def report_md(case_id, info):
    L = ["# G04 文字修正与中英双语排版 处理报告：%s" % (case_id or "case"), ""]
    L.append("- 语言版本要求：**%s**" % info["language"])
    L.append("- 源图：`%s`" % (info.get("image_path") or "（未找到图片文件）"))
    L.append("")
    L.append("## 逐标签核对")
    L.append("")
    L.append("| 标签 | 原文字 | 修正/对照后文字 | 逐字一致 | 语言版本 | 字号 | 行数 | 框内放得下 | 备注 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for p in info["plan"]:
        L.append("| %s | %s | %s | %s | %s | %s | %d | %s | %s |" % (
            p["id"], str(p["original"])[:40], p["actual_text"][:60], "是" if p["exact_match"] else "否",
            "是" if p["language_ok"] else "否", p["font_size"], p["n_lines"], "是" if p["fits"] else "否", "；".join(p["notes"])[:60]))
    L.append("")
    L.append("- 逐字比较规则：%s；另记 `exact_match_compact`（去空白对照，仅用于诊断换行/空格差异）。" % (info["plan"][0].get("norm_rule") if info["plan"] else "NFC + 空白折叠 + 边界拼接"))
    L.append("- 字体要求：中文字体 `%s`，英文字体 `%s`（写入 SVG `font-family`/`tspan`、edit_spec、生图提示词）。" % ((info.get("fonts") or ["", ""])[0], (info.get("fonts") or ["", ""])[1]))
    if info.get("bg_checks"):
        for pid, bg in info["bg_checks"].items():
            L.append("- 标签 `%s` 背景环带：%s（亮度 std=%s）%s" % (pid, bg.get("mode"), bg.get("std"), "；非均匀 → 行向渐变填补 + 生图局部修复指引" if bg.get("mode") == "gradient" else ""))
    ex = [p["id"] for p in info["plan"] if p.get("box_expanded")]
    if ex:
        L.append("- 框外扩：%s（明细见 label_plan.json 的 box_expanded / box_original）" % ", ".join(ex))
    L.append("")
    L.append("## 输出文件")
    for k, v in info["artifacts"].items():
        if isinstance(v, str) and v:
            L.append("- `%s`：%s" % (k, os.path.basename(v)))
    L.append("")
    L.append("## 局限")
    for u in info["uncertainty"]:
        L.append("- " + u)
    L.append("")
    return "\n".join(L) + "\n"


def run(args):
    indir, outdir, workdir = os.path.abspath(args.input), os.path.abspath(args.out), os.path.abspath(args.work)
    for d in (outdir, workdir, os.path.join(outdir, "charts")):
        os.makedirs(d, exist_ok=True)
    log, un, chlog = [], [], []
    case, case_path = {}, None
    for c in (os.path.join(indir, "case.json"), "/input/case.json"):
        if os.path.exists(c):
            try:
                case = json.load(open(c, encoding="utf-8-sig"))
                case_path = c
                break
            except Exception as e:  # noqa: BLE001
                log.append("case.json 解析失败：%s" % e)
    case = case if isinstance(case, dict) else {}
    case_id = case.get("case_id") or case.get("id") or os.path.basename(indir.rstrip("/\\")) or "case"
    info = {"language": args.lang or "bilingual", "plan": [], "label_check": {}, "artifacts": {}, "uncertainty": un,
            "change_log": chlog, "case_path": case_path, "image_path": None}
    # 开头先写 partial 骨架（任务被截断也留有合法 result.json）
    try:
        skel = {"case_id": case_id, "status": "partial", "task": case.get("title") or "", "language": info["language"],
                "artifacts": {}, "label_check": None, "labels": [], "uncertainty": ["流程刚开始/未完成：这是 partial 骨架，正常结束后会被覆盖"], "change_log": []}
        json.dump(skel, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:  # noqa: BLE001
        pass
    status = "partial"
    try:
        img = find_image(case, indir)
        info["image_path"] = img
        canvas = _canvas_from_image(img)
        if not canvas and getattr(args, "_canvas", None):
            canvas = tuple(args._canvas)
        if not canvas:
            c = K.norm_bbox(case.get("canvas"), None, args.bbox_mode) if case.get("canvas") else None
            canvas = (c[2], c[3]) if c else (1000, 600)
            un.append("未能从图片文件读到画布尺寸，用 %s（如不符请用 case.canvas 或 --canvas 指定）" % (canvas,))
        info["canvas"] = [canvas[0], canvas[1]]
        glossary = parse_glossary(case)
        fonts = case_fonts(case, args)
        info["fonts"] = [fonts[0], fonts[1]]
        lang, labels = build_plan(case, indir, args, canvas, glossary, fonts, log, un)
        info["language"] = lang
        if not labels:
            status = "partial"
            un.append("未在 case.json 中解析到目标标签列表（labels/edits/replacements…）；请核对 case.json 结构与字段名")
        src_svg_pre = None
        if img and img.lower().endswith(".svg"):
            try:
                src_svg_pre = open(img, encoding="utf-8", errors="replace").read()
            except Exception:  # noqa: BLE001
                src_svg_pre = None
        obstacles = [lb.get("bbox") for lb in labels if lb.get("bbox")]
        if src_svg_pre:
            for tb in K.svg_text_boxes(src_svg_pre):
                obstacles.append(tb["bbox"])
        plan = plan_labels(labels, lang, args, canvas, fonts, glossary, log, un, obstacles=obstacles)
        info["plan"] = plan
        # 写 plan
        p_plan = os.path.join(outdir, "label_plan.json")
        json.dump({"case_id": case_id, "language": lang, "canvas": info["canvas"], "labels": plan,
                   "glossary_used": sorted({k for p in plan for k in str(p.get("text_source", "")).split(",") if k.startswith("glossary")}),
                   "fonts": {"zh": fonts[0], "en": fonts[1]}}, open(p_plan, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        info["artifacts"]["label_plan"] = p_plan
        chlog.append({"step": "plan", "what": "解析 %d 个目标标签，语言=%s，字体 zh=%s / en=%s" % (len(plan), lang, fonts[0], fonts[1])})

        # 文本层与图像
        placed = [{"id": p["id"], "lines": p["lines"], "x": p["x"], "y_top": p["y_top"], "anchor": p["anchor"],
                   "erase": p["bbox"], "fill": "#111111"} for p in plan]
        src_svg = None
        if img and img.lower().endswith(".svg"):
            src_svg = open(img, encoding="utf-8", errors="replace").read()
        updated_image, route, missed_all = None, "none", []
        if src_svg is not None:
            reps = []
            for p in plan:
                reps.append({"old": p["original"], "lines": p["lines"], "id": p["id"]})
            new_svg, done, missed = K.svg_replace_text(src_svg, [r for r in reps if r["old"]])
            miss2 = [r["id"] for r in reps if not r["old"] or r["old"] in missed]
            if done:
                p_upd = os.path.join(outdir, "updated.svg")
                open(p_upd, "w", encoding="utf-8").write(new_svg)
                info["artifacts"]["updated_svg"] = p_upd
                updated_image, route = p_upd, "svg_text_replace"
            if miss2:
                ov = K.overlay_svg(canvas, [q for q, p in zip(placed, plan) if p["id"] in miss2])
                p_ov = os.path.join(outdir, "overlay.svg")
                open(p_ov, "w", encoding="utf-8").write(ov)
                info["artifacts"]["overlay_svg"] = p_ov
                if updated_image is None:
                    updated_image, route = p_ov, "svg_overlay_only"
                un.append("源 SVG 里找不到（或有多个）原文字 %s：这些标签改用 overlay.svg 文字层叠加（或需生图模型局部重绘）" % ", ".join(miss2))
        else:
            # 位图（或无源图）：文字层 + 生图提示 + 可选 PIL 合成
            if img and os.path.exists(img):
                ov = K.overlay_svg(canvas, placed)
                p_ov = os.path.join(outdir, "overlay.svg")
                open(p_ov, "w", encoding="utf-8").write(ov)
                info["artifacts"]["overlay_svg"] = p_ov
                updated_image, route = p_ov, "raster_overlay_svg"
                if not args.no_raster:
                    fills = {p["id"]: sample_bg(img, p["bbox"]) for p in plan}
                    info["bg_checks"] = {pid: {"mode": v.get("mode"), "std": v.get("std"), "uniform": v.get("uniform")} for pid, v in fills.items()}
                    for p in plan:
                        bg = fills.get(p["id"]) or {}
                        if bg.get("mode") == "gradient":
                            p["notes"].append("框外环带背景非均匀（亮度 std=%s）→ 行向渐变填补" % bg.get("std"))
                            un.append("标签 %s 框外环带背景非均匀（亮度 std=%s）：Pillow 路线已改用行向渐变填补降低色斑；若合成后仍见色斑/擦坏图形，请按 SKILL 第 4 步用 Harness 改图/生图工具只修该框局部，并逐字符视觉核对（拼写/符号/上下标/位置/背景），错字或擦花就在预算内重试，最多 3 次；仍不行回退本地文字层" % (p["id"], bg.get("std")))
                    out_png = os.path.join(outdir, "updated.png")
                    ok, msg = K.pil_composite(img, placed, out_png, fills)
                    if ok:
                        info["artifacts"]["updated_png"] = out_png
                        updated_image, route = out_png, "pil_composite"
                    else:
                        un.append("未做位图合成（%s）；已给出同尺寸 overlay.svg 文字层与生图提示词，可用生图模型按图只改目标文字区域" % msg)
                else:
                    un.append("--no-raster：只输出 overlay.svg 文字层，不做位图合成")
            else:
                un.append("输入里没有找到图片文件（%s）：只能给出标签计划与核对，未生成修改后的图" % ", ".join(IMAGE_EXT))
        info["artifacts"]["updated_image"] = updated_image
        info["route"] = route

        # 生图提示词（无论走哪条线都给，便于 Harness 的生图模型做背景/局部修复）
        pl = ["# 给生图/改图模型的提示词（逐标签局部修改）", "",
              "任务：只修改以下标签文字，其余像素（图形、颜色、图例、坐标轴、指示线关系）保持不变。", ""]
        for p in plan:
            pl.append("- 位置框 x=%s y=%s w=%s h=%s：把「%s」改成「%s」（语言：%s；字号 %s，%s 行，左对齐/居中按原样式）。" % (
                p["bbox"][0], p["bbox"][1], p["bbox"][2], p["bbox"][3], p["original"], p["actual_text"], p["language"], p["font_size"], p["n_lines"]))
        pl += ["", "字体要求（来自 case）：中文字体 = %s；英文字体 = %s（写入 SVG font-family 与 Pillow 字体映射）。" % (fonts[0], fonts[1]),
               "", "硬约束：", "1) 逐字符等于上面引号里的文字（含大小写、数字、%、°C、±、上下标如 ₂ / ⁻¹、希腊字母如 μ、连字符），不要改写、不要翻译、不要省略限定语；",
               "2) 只在给定位置框内重绘文字，框外区域与非目标图形的颜色/结构/指示关系保持不变；",
               "3) 文字不得与图形或其他标签重叠；放不下时优先 2–3 行合理折行并保持可读字号（不低于 label_plan 的 font_size），不要删字；",
               "4) 输出语言版本只做「%s」。若你（生图模型）无法保证逐字符准确，请保留原图并让本地文字层（overlay.svg / updated.svg）负责文字。" % lang,
               "", "## 生图/改图工具使用纪律（强制，Harness 有图像编辑工具时照做）",
               "1) 生成后必须**逐标签视觉核对**：拼写、大小写、数字/单位/上下标（₂、⁻¹、±、°C、μ）、语言版本、位置与行数；同时检查目标框外背景/图形线条是否被擦花（背景非均匀处特别容易出色斑）。",
               "2) 发现错字、符号丢失、字号失衡、越界/遮挡或背景被擦坏：在剩余预算内重试，**最多 3 次**；每次只修目标框、其余像素保持原样。",
               "3) 3 次后仍不能保证逐字正确：**回退到本地文字层**（updated.svg / overlay.svg / updated.png），保留原图背景与图形，并在 result.json.uncertainty 写明「生图模型文字不可靠，已回退本地文字层」；不得把错字结果当成功交付。"]
        p_prompt = os.path.join(outdir, "prompt_for_image_model.md")
        open(p_prompt, "w", encoding="utf-8").write("\n".join(pl) + "\n")
        info["artifacts"]["prompt"] = p_prompt

        # 标签核对结果
        items = []
        for p in plan:
            items.append({"label_id": p["id"], "position_bbox": p["bbox"], "box_original": p.get("box_original"),
                          "box_expanded": p.get("box_expanded"), "original_text": p["original"],
                          "required_text": p["required_text"], "actual_rendered_text": p["actual_text"],
                          "exact_match": bool(p["exact_match"]), "exact_match_compact": bool(p.get("exact_match_compact")),
                          "norm_rule": p.get("norm_rule"), "language_required": lang, "language_ok": bool(p["language_ok"]),
                          "font": sorted({l.get("font") for l in p["lines"] if l.get("font")}) or [fonts[0]],
                          "font_required": {"zh": fonts[0], "en": fonts[1]},
                          "font_size": p["font_size"], "font_size_ratio": p.get("font_size_ratio"),
                          "min_readable_size": p.get("min_readable_size"), "n_lines": p["n_lines"],
                          "background": (info.get("bg_checks") or {}).get(p["id"]),
                          "fits_in_box": bool(p["fits"]), "inside_canvas": bool(p.get("inside_canvas", True)),
                          "overlaps": [n for n in p["notes"] if "重叠" in n], "notes": p["notes"]})
        n_ok = sum(1 for x in items if x["exact_match"])
        n_lang = sum(1 for x in items if x["language_ok"])
        n_fit = sum(1 for x in items if x["fits_in_box"] and x["inside_canvas"])
        chk = {"case_id": case_id, "language_required": lang, "n_targets": len(items), "n_exact": n_ok, "n_language_ok": n_lang,
               "n_fit_ok": n_fit, "all_exact": n_ok == len(items) and bool(items), "all_language_ok": n_lang == len(items) and bool(items),
               "all_fit": n_fit == len(items) and bool(items), "image_route": route, "updated_image": updated_image,
               "items": items,
               "summary": {"n_targets": len(items), "n_exact": n_ok, "n_language_ok": n_lang, "n_fit_ok": n_fit, "language": lang, "route": route},
               "summary_text": ["共 %d 个目标标签：逐字一致 %d，语言版本符合 %d，框内放得下 %d。" % (len(items), n_ok, n_lang, n_fit)]}
        p_chk = os.path.join(outdir, "label_check.json")
        json.dump(chk, open(p_chk, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        info["artifacts"]["label_check"] = p_chk
        info["label_check"] = chk
        chlog.append({"step": "check", "what": "labels %d；逐字一致 %d；语言 OK %d；放得下 %d；route=%s" % (len(items), n_ok, n_lang, n_fit, route)})

        # edit_spec（给生图/编辑工具的最小规格）
        p_spec = os.path.join(outdir, "edit_spec.json")
        json.dump({"case_id": case_id, "language": lang, "source_image": img, "canvas": info["canvas"],
                   "font_requirements": {"zh": fonts[0], "en": fonts[1]},
                   "font_source": "case.json 字体字段（fonts/font_requirements/font/font_family/font_name/字体…）或默认",
                   "edits": [{"id": p["id"], "bbox": p["bbox"], "box_original": p.get("box_original"), "box_expanded": p.get("box_expanded"),
                              "old_text": p["original"], "new_text": p["actual_text"],
                              "lines": p["lines"], "font_size": p["font_size"], "font_size_ratio": p.get("font_size_ratio"),
                              "fonts": sorted({l.get("font") for l in p["lines"] if l.get("font")}),
                              "font_zh": fonts[0], "font_en": fonts[1],
                              "background": (info.get("bg_checks") or {}).get(p["id"])} for p in plan],
                   "hard_constraints": ["只改目标文字", "不翻译/不删限定语", "语言版本严格=%s" % lang, "非目标图形不变",
                                        "字体按 font_requirements（zh=%s / en=%s）" % (fonts[0], fonts[1])]},
                  open(p_spec, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        info["artifacts"]["edit_spec"] = p_spec

        # 状态判定
        core_ok = bool(items) and chk["all_exact"] and chk["all_language_ok"] and (updated_image is not None)
        status = "success" if core_ok else "partial"
        if not core_ok:
            if not chk["all_exact"]:
                un.append("有标签逐字不一致（见 label_check.json）")
            if not chk["all_language_ok"]:
                un.append("有标签语言版本不符合要求（见 label_check.json）")
            if updated_image is None:
                un.append("未生成修改后的图片文件（无源图或工具不可用），只有计划/核对")
        un.append("字宽为估算值（em 系数），实际字体渲染宽度可能与估算有 ±5–10% 差异；位图合成仅在装了 Pillow 且找到字体时进行。")
        info["artifacts"]["report"] = os.path.join(outdir, "report.md")
        info["artifacts"]["result_json"] = os.path.join(outdir, "result.json")
        open(info["artifacts"]["report"], "w", encoding="utf-8").write(report_md(case_id, info))
        # 契约 required_files
        oc = case.get("output_contract")
        if isinstance(oc, dict) and oc.get("required_files"):
            req = oc["required_files"]
            req = [req] if isinstance(req, str) else req
            made, missing = {}, []
            srcmap = {"report": info["artifacts"]["report"], "image": updated_image, "label": p_chk, "check": p_chk,
                      "spec": p_spec, "plan": p_plan, "prompt": p_prompt}
            for name in req:
                nb = os.path.basename(str(name)).lower()
                src = None
                if any(w in nb for w in ("report", "报告", "md")):
                    src = srcmap["report"]
                elif any(w in nb for w in ("check", "核对", "label")):
                    src = srcmap["label"]
                elif any(w in nb for w in ("image", "figure", "图", ".png", ".svg")):
                    src = srcmap["image"]
                elif any(w in nb for w in ("spec", "edit")):
                    src = srcmap["spec"]
                if src and os.path.exists(src) and not src.endswith(".svg") or (src and src.endswith(".svg") and str(name).lower().endswith(".svg")):
                    dst = os.path.join(outdir, os.path.basename(str(name)))
                    try:
                        if os.path.abspath(src) != os.path.abspath(dst):
                            shutil.copyfile(src, dst)
                        made[str(name)] = dst
                        continue
                    except Exception as e:  # noqa: BLE001
                        log.append("复制 %s 失败：%s" % (name, e))
                missing.append(str(name))
            if made:
                info["artifacts"]["required_files"] = made
            if missing:
                un.append("output_contract 指定文件 %s 无法由现有产物复制（见 artifacts.required_files）" % ", ".join(missing))
        log.append("status=%s route=%s labels=%d" % (status, route, len(plan)))
        p_log = os.path.join(outdir, "run_log.txt")
        open(p_log, "w", encoding="utf-8").write("\n".join(log) + "\n")
        info["artifacts"]["run_log"] = p_log
        res = build_result(case, case_id, info, status)
        json.dump(res, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("run_g04: status=%s | lang=%s | labels=%d exact=%d lang_ok=%d fit=%d | route=%s | out=%s"
              % (status, lang, len(items), n_ok, n_lang, n_fit, route, outdir))
        return 0
    except Exception as e:  # noqa: BLE001
        tb = traceback.format_exc()
        log.append("ERROR %s: %s\n%s" % (type(e).__name__, e, tb[-1200:]))
        un.append("流程中断：%s: %s（已写出中断前产物，status=partial）" % (type(e).__name__, e))
        try:
            info["artifacts"].setdefault("report", os.path.join(outdir, "report.md"))
            open(info["artifacts"]["report"], "w", encoding="utf-8").write(report_md(case_id, info))
            json.dump(build_result(case, case_id, info, "partial"), open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e2:  # noqa: BLE001
            print("fallback 写入失败：%s" % e2)
        open(os.path.join(outdir, "run_log.txt"), "w", encoding="utf-8").write("\n".join(log) + "\n")
        print("run_g04: FAILED %s: %s -> partial 产物在 %s" % (type(e).__name__, e, outdir))
        return 0


def main():
    ap = argparse.ArgumentParser(description="G04 文字修正与中英双语排版（标签计划→排版拟合→文字层/合成→逐项核对→result.json）")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--lang", default="", choices=["", "zh", "en", "bilingual"], help="输出语言版本（默认读 case.json）")
    ap.add_argument("--bbox-mode", default="auto", choices=["auto", "xywh", "xyxy"], help="位置框写法（默认自动判断）")
    ap.add_argument("--font-zh", default="")
    ap.add_argument("--font-en", default="")
    ap.add_argument("--base-size", type=float, default=0.0)
    ap.add_argument("--canvas", default="", help="W,H（case 没给且读不到图片尺寸时用）")
    ap.add_argument("--no-raster", action="store_true")
    args = ap.parse_args()
    if args.canvas:
        try:
            w, h = [float(x) for x in args.canvas.split(",")[:2]]
            args._canvas = (w, h)
        except Exception:  # noqa: BLE001
            pass
    sys.exit(run(args))


if __name__ == "__main__":
    main()
