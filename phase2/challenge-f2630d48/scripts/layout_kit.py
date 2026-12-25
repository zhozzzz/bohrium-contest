"""layout_kit.py — 文字修正与中英双语排版的纯标准库工具箱。

只做“可复算”的事：字符串精确性 / 语言版本判定 / 换行与字号拟合（估算字宽，不依赖字体文件）/
标签核对 / SVG 文字层叠加 / 可选 PIL 位图合成（装了 Pillow 且有字体才用）。
不翻译术语、不改写科学限定语：所有目标文字都来自 case 输入（替换文本或已确认对照表）。
"""
import json
import math
import os
import re
import unicodedata

# ---------------------------------------------------------------- 语言判定
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def has_cjk(s):
    return bool(_CJK_RE.search(str(s or "")))


def has_latin(s):
    return bool(_LATIN_RE.search(str(s or "")))


def norm_lang(v):
    """把各种写法的语言要求归一为 'zh' / 'en' / 'bilingual' / None。"""
    if isinstance(v, dict):
        parts = " ".join(str(x) for x in v.values())
    else:
        parts = str(v or "")
    s = parts.lower()
    if any(w in s for w in ("bilingual", "双语", "中英", "中英双语", "both", "zh_en", "zh+en", "en_zh", "en+zh", "chinese and english", "chinese & english")):
        return "bilingual"
    if any(w in s for w in ("english only", "英文版", "英文", "english", "-en", " en", "en-", "en_")) or s.strip() == "en":
        if not any(w in s for w in ("中文", "chinese", "zh")):
            return "en"
    if any(w in s for w in ("中文", "chinese", "zh", "简体", "汉语")):
        if not any(w in s for w in ("english", "英文")):
            return "zh"
    return None


def split_bilingual(text):
    """把 “中文 | English” / “中文（English）” / “中文/English” 这类一行双语拆成 (zh, en)。"""
    t = str(text or "").strip()
    for sep in ("｜", "|", " / ", "／", "（", "("):
        if sep in t:
            a, b = t.split(sep, 1)
            b = b.rstrip("）) ")
            if has_cjk(a) and has_latin(b) and not has_cjk(b):
                return a.strip(), b.strip()
            if has_latin(a) and has_cjk(b) and not has_latin(a):
                return b.strip(), a.strip()
    if has_cjk(t) and has_latin(t):
        # 中文在前英文在后（或反之）按 CJK 段与拉丁段切开
        m = re.search(r"([\u3400-\u9fff\uf900-\ufaff\u3000-\u303f，。、；：！？（）]+.*)$", t)
        if m and m.start() > 0 and not has_cjk(t[:m.start()]):
            return t[m.start():].strip(), t[:m.start()].strip()
        m2 = re.search(r"[A-Za-z].*$", t)
        if m2 and m2.start() > 0 and has_cjk(t[:m2.start()]):
            return t[:m2.start()].strip(), t[m2.start():].strip()
    return (t, "") if has_cjk(t) else ("", t)


# ---------------------------------------------------------------- 字宽估算（em 分数；不依赖字体）
def _char_em(ch):
    if ch == "\t":
        return 0.5
    if ch == " ":
        return 0.28
    if ch == "\u3000":
        return 1.0
    o = ord(ch)
    if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0x3040 <= o <= 0x30FF or 0xFF00 <= o <= 0xFF60 or 0x3000 <= o <= 0x303F:
        return 1.0
    ea = unicodedata.east_asian_width(ch)
    if ea in ("W", "F"):
        return 1.0
    if ch.isdigit():
        return 0.56
    if ch.isupper():
        return 0.64
    if ch.islower():
        return 0.52
    if ch in "il.,:;'`|!":
        return 0.28
    if ch in "()[]{}-/":
        return 0.34
    if ch in "%°":
        return 0.62
    if o > 0x2000:      # 上下标/数学符号/希腊字母等
        return 0.6
    return 0.52


def text_width(text, size):
    return sum(_char_em(c) for c in str(text)) * float(size)


# ---------------------------------------------------------------- 不可拆分的“数值+单位 / 符号”组
_UNIT_RE = re.compile(
    r"^(%|‰|°C|℃|K|mg|g|kg|µg|μg|ng|mL|ml|L|µL|μL|nL|mM|µM|μM|nM|M|mol|mmol|kPa|MPa|GPa|Pa|eV|keV|MeV|Hz|kHz|MHz|GHz|nm|µm|μm|mm|cm|m|km|ms|µs|μs|ns|s|min|h|d|day|days|yr|years?|a\.u\.|AU|W|mW|kW|V|mV|A|mA|Ω|ohm|J|kJ|cal|kcal|rpm|×)$", re.I)


def tokenize(text):
    """切成不可再拆的 token：拉丁词/数字、空白、单个其他字符；并把“数值 + 单位（含 °C、mg L⁻¹ 等）”粘在一起。"""
    raw = re.findall(r"[A-Za-z0-9][A-Za-z0-9.,%°µμ⁻⁺⁰¹²³₀₁₂₃₄₅₆₇₈₉·′'\-/×+]*|\s+|.", str(text))
    out = []
    i = 0
    while i < len(raw):
        tok = raw[i]
        if re.fullmatch(r"\d[\d.,]*", tok or ""):
            j = i + 1
            glue = tok
            while j < len(raw):
                nx = raw[j]
                if nx.isspace() and j + 1 < len(raw) and _UNIT_RE.match(raw[j + 1] or ""):
                    glue += nx + raw[j + 1]
                    j += 2
                    continue
                if not nx.isspace() and _UNIT_RE.match(nx):
                    glue += nx
                    j += 1
                    continue
                break
            out.append(glue)
            i = j
        else:
            out.append(tok)
            i += 1
    return out


def wrap_lines(text, size, max_w, max_lines=None):
    """按 token 贪心换行；单个 token 比 max_w 还宽时按字符硬切（并记 hyph）。"""
    toks = tokenize(text)
    lines, cur = [], ""
    for tok in toks:
        if not cur and tok.isspace():
            continue
        if text_width((cur + tok).rstrip(), size) <= max_w:
            cur += tok
            continue
        if cur.strip():
            lines.append(cur.rstrip())
            cur = ""
        tok2 = tok.lstrip()
        if text_width(tok2, size) <= max_w:
            cur = tok2
        else:
            piece = ""
            for ch in tok2:
                if text_width(piece + ch, size) <= max_w or not piece:
                    piece += ch
                else:
                    lines.append(piece)
                    piece = ch
            cur = piece
    if cur.strip():
        lines.append(cur.rstrip())
    if not lines:
        lines = [""]
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
    return lines


# ---------------------------------------------------------------- 标签文本合成（严格按输入，不翻译）
def build_label_texts(item, lang, glossary=None):
    """返回 (lines_zh, lines_en, source_note)。

    规则：优先用条目自带的分语言字段 → 一整句双语拆 zh/en → 用已确认对照表（glossary）映射；
    都没有时，把给定的替换文本原样用在该语言（不自行翻译），并标注 source。
    """
    def pick(*keys):
        for k in keys:
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return None

    zh = pick("text_zh", "zh", "chinese", "cn", "zh_text", "中文", "中文文字")
    en = pick("text_en", "en", "english", "en_text", "英文", "英文文字")
    rep = pick("replacement", "to", "new", "after", "correct", "good", "fixed", "replace", "updated",
               "target_text", "replace_with", "new_text", "replacement_text", "text_new", "text", "正确文字", "替换文字")
    bi = pick("bilingual", "bilingual_text", "zh_en", "both", "双语")
    note = []
    if bi:
        z2, e2 = split_bilingual(bi)
        zh = zh or z2
        en = en or e2
        note.append("bilingual_field")
    if rep and not zh and not en:
        z2, e2 = split_bilingual(rep)
        if has_cjk(rep) and has_latin(rep) and z2 and e2:
            zh, en = z2, e2
            note.append("replacement_split")
        elif has_cjk(rep):
            zh = rep
        else:
            en = rep
    # 对照表兜底：用原标签/替换文本去查 zh/en 互译（只查已确认表，绝不自动翻译）
    g = glossary or {}
    for d in (zh, en, item.get("original"), item.get("from"), item.get("old"), item.get("before"), item.get("bad"), item.get("wrong")):
        if not d:
            continue
        key = str(d).strip()
        if key in g:
            pair = g[key]
            zh = zh or pair.get("zh")
            en = en or pair.get("en")
            note.append("glossary:%s" % key)
            break
    if lang == "bilingual":
        if not zh and not en:
            zh = pick("original", "from", "old", "before", "bad", "wrong", "current") or ""
        if not zh:
            zh = en      # 只给了一种语言时，另一语言留空并标注（不自动翻译）
            note.append("zh_missing_not_translated")
        if not en:
            en = ""
            note.append("en_missing_not_translated")
        return ([zh] if zh else []), ([en] if en else []), ",".join(note) or "given"
    if lang == "en":
        if not en:
            en = rep or pick("original", "from", "old", "before", "bad", "wrong") or ""
            note.append("en_from_given_text_not_translated")
            if has_cjk(en):
                note.append("LANG_CONFLICT_en_required_but_text_has_CJK")
        return [], [en], ",".join(note) or "given"
    # zh
    if not zh:
        zh = rep or pick("original", "from", "old", "before", "bad", "wrong") or ""
        note.append("zh_from_given_text_not_translated")
        if not has_cjk(zh) and has_latin(zh):
            note.append("LANG_CONFLICT_zh_required_but_text_is_Latin")
    return [zh], [], ",".join(note) or "given"


def check_language(lines_zh, lines_en, lang):
    """语言版本是否严格符合要求。返回 (ok, detail)。"""
    zt = " ".join(lines_zh or [])
    et = " ".join(lines_en or [])
    if lang == "zh":
        return (bool(zt) and has_cjk(zt) and not has_latin(zt)), "要求中文：%s" % ("中文且无拉丁字母" if (zt and has_cjk(zt) and not has_latin(zt)) else "不满足（%r）" % zt[:40])
    if lang == "en":
        return (bool(et) and has_latin(et) and not has_cjk(et)), "要求英文：%s" % ("英文且无中文" if (et and has_latin(et) and not has_cjk(et)) else "不满足（%r）" % et[:40])
    # bilingual
    ok = bool(zt) and bool(et) and has_cjk(zt) and has_latin(et) and not has_cjk(et)
    return ok, "要求中英双语（中文行 %s / 英文行 %s）" % ("有" if zt else "缺", "有" if et else "缺")


# ---------------------------------------------------------------- 字号阶梯 + 换行拟合
def fit_block(zh_lines, en_lines, box_w, box_h, base_size, font_zh, font_en, min_size_ratio=0.55,
              min_size=7.0, lead=1.22, en_ratio=0.9, max_lines_zh=2, max_lines_en=3):
    """在 box_w × box_h 里拟合（中文块 + 英文块）：从 base_size 往下试，直到行数/宽/总高都放下。"""
    size = float(base_size)
    lo = max(float(min_size), float(base_size) * float(min_size_ratio))
    best = None
    while size >= lo - 1e-9:
        zl = []
        for z in zh_lines:
            zl += wrap_lines(z, size, box_w, max_lines_zh)
        esz = round(size * en_ratio, 2)
        el = []
        for e in en_lines:
            el += wrap_lines(e, esz, box_w, max_lines_en)
        lines = []
        for t in zl:
            lines.append({"text": t, "size": round(size, 2), "font": font_zh, "lang": "zh", "w": round(text_width(t, size), 2)})
        for t in el:
            lines.append({"text": t, "size": esz, "font": font_en, "lang": "en", "w": round(text_width(t, esz), 2)})
        total_h = sum(l["size"] * lead for l in lines) if lines else 0.0
        widest = max([l["w"] for l in lines] or [0.0])
        ok = (widest <= box_w + 0.01) and (total_h <= box_h + 0.01) and lines
        need_shrink_more = not ok
        if ok:
            best = {"lines": lines, "font_size": round(size, 2), "block_h": round(total_h, 2), "block_w": round(widest, 2),
                    "n_lines": len(lines), "fits": True}
            break
        if not lines:
            break
        # 行数超限 / 放不下 → 缩一号
        size = round(size - 0.5, 2)
        if need_shrink_more and size < lo - 1e-9:
            break
    if best is None:
        # 最小字号仍放不下：仍给出结果，但标 fits=False，让核对器如实报告
        size = max(lo, float(min_size))
        zl = []
        for z in zh_lines:
            zl += wrap_lines(z, size, box_w)
        esz = round(size * en_ratio, 2)
        el = []
        for e in en_lines:
            el += wrap_lines(e, esz, box_w)
        lines = [{"text": t, "size": round(size, 2), "font": font_zh, "lang": "zh", "w": round(text_width(t, size), 2)} for t in zl] + \
                [{"text": t, "size": esz, "font": font_en, "lang": "en", "w": round(text_width(t, esz), 2)} for t in el]
        best = {"lines": lines, "font_size": round(size, 2), "block_h": round(sum(l["size"] * lead for l in lines), 2),
                "block_w": round(max([l["w"] for l in lines] or [0.0]), 2), "n_lines": len(lines), "fits": False}
    return best


# ---------------------------------------------------------------- 几何与重叠
def norm_bbox(v, canvas=None, mode="auto"):
    """支持 {x,y,w,h} / {x0,y0,x1,y1} / {x1,y1,x2,y2} / [x,y,w,h] / [x0,y0,x1,y1]。返回 (x,y,w,h) 或 None。"""
    if v is None:
        return None
    if isinstance(v, dict):
        d = {str(k).lower(): v[k] for k in v}
        def g(*ks):
            for k in ks:
                if k in d and isinstance(d[k], (int, float)):
                    return float(d[k])
                if k in d and isinstance(d[k], str):
                    try:
                        return float(d[k])
                    except Exception:  # noqa: BLE001
                        pass
            return None
        x, y, w, h = g("x", "left", "xmin", "x_min"), g("y", "top", "ymin", "y_min"), g("w", "width"), g("h", "height")
        if x is not None and y is not None and w is not None and h is not None:
            return (x, y, w, h)
        x0, y0, x1, y1 = g("x0", "left", "xmin", "x1"), g("y0", "top", "ymin", "y1"), g("x1", "right", "xmax", "x2"), g("y1", "bottom", "ymax", "y2")
        if None not in (x0, y0, x1, y1):
            return (min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
        # 嵌套 {"bbox": [...]}
        for k in ("bbox", "box", "rect", "xywh", "xyxy"):
            if k in v:
                return norm_bbox(v[k], canvas, mode)
        return None
    if isinstance(v, (list, tuple)) and len(v) >= 4:
        a, b, c, d = [float(x) for x in v[:4]]
        m = mode
        if m == "auto":
            if canvas and canvas[0] and canvas[1]:
                m = "xywh" if (c <= canvas[0] * 1.2 and d <= canvas[1] * 1.2 and a + c <= canvas[0] * 1.5 and b + d <= canvas[1] * 1.5) else "xyxy"
            else:
                m = "xywh" if (c < a + c and d < b + d and c <= 4096 and d <= 4096 and c > 2 and d > 0.5) else "xyxy"
        if m == "xyxy":
            return (min(a, c), min(b, d), abs(c - a), abs(d - b))
        return (a, b, c, d)
    return None


def overlap(a, b):
    """返回 (重叠面积, 重叠面积 / 较小盒面积)。"""
    if not a or not b:
        return 0.0, 0.0
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    area = ix * iy
    small = max(1e-9, min(aw * ah, bw * bh))
    return area, area / small


# ---------------------------------------------------------------- SVG 叠加层 / 源 SVG 文字替换
def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _font_attr(f):
    return "'%s', 'Noto Sans CJK SC', 'Source Han Sans SC', 'Microsoft YaHei', 'PingFang SC', 'SimHei', Arial, sans-serif" % (f or "Arial")


def overlay_svg(canvas, placed, bg="#ffffff"):
    """纯文字层 SVG（与源图同尺寸；<text> 原生可编辑）。placed: [{lines:[{text,size,font,lang}], x, y_top, anchor}]"""
    W, H = int(canvas[0]), int(canvas[1])
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W, H, W, H)]
    for p in placed:
        y = p["y_top"]
        for l in p["lines"]:
            y += l["size"]
            out.append('<text x="%.2f" y="%.2f" font-family="%s" font-size="%.2f" fill="%s" text-anchor="%s">%s</text>'
                       % (p["x"], y, _font_attr(l.get("font")), l["size"], p.get("fill", "#111111"), p.get("anchor", "middle"), _esc(l["text"])))
            y += l["size"] * 0.22
    out.append("</svg>")
    return "\n".join(out) + "\n"


def svg_replace_text(svg_text, replacements):
    """在源 SVG 里把匹配 old 的 <text> 内容替换成新文本（单行 → 原样替换；多行 → <tspan> 多行）。
    只动内容完全等于 old（trim 后）且出现次数为 1 的 <text> 元素；返回 (new_svg, [被替换的 old], [未找到的 old])。"""
    done, missed = [], []
    s = svg_text
    for rep in replacements:
        old, lines = rep["old"], rep["lines"]
        pat = re.compile(r"(<text\b[^>]*>)([^<]*)(</text>)", re.S)
        hits = [m for m in pat.finditer(s) if m.group(2).strip() == str(old).strip()]
        if len(hits) != 1:
            missed.append(old)
            continue
        m = hits[0]
        open_tag = m.group(1)
        fs = lines[0].get("size") if lines else None
        if fs:
            if 'font-size="' in open_tag:
                open_tag = re.sub(r'font-size="[^"]*"', 'font-size="%.1f"' % float(fs), open_tag)
            else:
                open_tag = open_tag[:-1] + ' font-size="%.1f">' % float(fs)
        if len(lines) == 1:
            new_inner = _esc(lines[0]["text"])
        else:
            # 在 <text> 上加 dy 逐行 tspan（不依赖原图是否有 tspan）
            x_m = re.search(r'\bx="([^"]+)"', open_tag)
            x = x_m.group(1) if x_m else "0"
            parts = []
            for i, l in enumerate(lines):
                dy = "0" if i == 0 else "%.2fem" % 1.22
                parts.append('<tspan x="%s" dy="%s">%s</tspan>' % (x, dy, _esc(l["text"])))
            new_inner = "".join(parts)
        s = s[:m.start()] + open_tag + new_inner + m.group(3) + s[m.end():]
        done.append(old)
    return s, done, missed


def svg_canvas(svg_text):
    m = re.search(r'<svg\b[^>]*\bwidth="([\d.]+)', svg_text)
    n = re.search(r'<svg\b[^>]*\bheight="([\d.]+)', svg_text)
    if m and n:
        return (float(m.group(1)), float(n.group(1)))
    vb = re.search(r'viewBox="[\d.\-]+\s+[\d.\-]+\s+([\d.]+)\s+([\d.]+)"', svg_text)
    if vb:
        return (float(vb.group(1)), float(vb.group(2)))
    return None


def svg_text_items(svg_text):
    """列出源 SVG 里所有 <text> 的文字（用于“非目标文字保持不变”自检）。"""
    return [re.sub(r"\s+", " ", m.group(1)).strip() for m in re.finditer(r"<text\b[^>]*>(.*?)</text>", svg_text, re.S) if "<tspan" not in m.group(1)]


# ---------------------------------------------------------------- 可选：PIL 位图合成
def find_font_file(lang, hint=None):
    cands = []
    if hint:
        cands.append(hint)
    env = os.environ.get("G04_FONT_ZH" if lang == "zh" else "G04_FONT_EN")
    if env:
        cands.append(env)
    if lang == "zh":
        cands += ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
                  "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf",
                  "C:/Windows/Fonts/simsun.ttc", "/System/Library/Fonts/PingFang.ttc"]
    else:
        cands += ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                  "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf", "/System/Library/Fonts/Helvetica.ttc"]
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


def pil_composite(src_image, placed, out_png, fills):
    """在源位图上把每个标签框内用背景色盖掉旧字、再画新字。fill 由调用方采样给出。无 Pillow/字体返回 (False, 原因)。"""
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore
    except Exception as e:  # noqa: BLE001
        return False, "Pillow 不可用：%s" % e
    try:
        im = Image.open(src_image).convert("RGB")
    except Exception as e:  # noqa: BLE001
        return False, "打不开源图：%s" % e
    dr = ImageDraw.Draw(im)
    fonts = {}
    for p in placed:
        if p.get("erase"):
            x, y, w, h = p["erase"]
            dr.rectangle([x, y, x + w, y + h], fill=fills.get(p["id"], (255, 255, 255)))
        yy = p["y_top"]
        for l in p["lines"]:
            fkey = (l.get("font") or "Arial", round(l["size"], 2), l["lang"])
            if fkey not in fonts:
                fp = find_font_file(l["lang"], l.get("font"))
                if not fp:
                    return False, "找不到 %s 字体文件（可用环境变量 G04_FONT_ZH / G04_FONT_EN 指定）" % l["lang"]
                try:
                    fonts[fkey] = ImageFont.truetype(fp, max(6, int(round(l["size"]))))
                except Exception as e:  # noqa: BLE001
                    return False, "字体加载失败 %s：%s" % (fp, e)
            yy += l["size"]
            tw = dr.textlength(l["text"], font=fonts[fkey])
            tx = p["x"] - tw / 2.0 if p.get("anchor", "middle") == "middle" else (p["x"] if p.get("anchor") == "start" else p["x"] - tw)
            dr.text((tx, yy - l["size"]), l["text"], fill=(17, 17, 17), font=fonts[fkey])
            yy += l["size"] * 0.22
    try:
        im.save(out_png)
    except Exception as e:  # noqa: BLE001
        return False, "保存失败：%s" % e
    return True, "PIL 合成 %dx%d" % im.size
