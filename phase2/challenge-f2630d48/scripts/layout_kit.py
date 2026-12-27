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


def is_cjk_char(ch):
    if not ch:
        return False
    o = ord(ch)
    return (0x3400 <= o <= 0x4DBF or 0x4E00 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or
            0x3000 <= o <= 0x303F or 0x3040 <= o <= 0x30FF or 0xFF00 <= o <= 0xFF60)


def normalize_text(s):
    """逐字比较用的规范化（不删真实空格）：Unicode NFC；NBSP/窄空格/全角空格→普通空格；连续空白折叠为 1 个；去首尾空白。"""
    s = unicodedata.normalize("NFC", str(s or ""))
    for ch in ("\u00a0", "\u202f", "\u2009", "\u2007", "\u2005", "\u3000"):
        s = s.replace(ch, " ")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def compact_text(s):
    """仅用于「排版换行/空格差异」的诊断对照：去掉全部空白后比较（不用于 exact_match 主判据）。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", str(s or "")))


_OPEN_PUNCT = "([{（【《〈「『“‘"
_CLOSE_PUNCT = ")]}）】》〉」』”’,.;:!?，。、；：！？"


def join_rendered(lines):
    """把排版行拼回整句：CJK–CJK、左括号/左引号之后、右括号/句末标点之前不加空格，其余边界加 1 个空格（忠实还原换行处真实文字）。"""
    out = ""
    for l in lines or []:
        t = str(l.get("text") if isinstance(l, dict) else l)
        if t == "":
            continue
        if not out:
            out = t
            continue
        a, b = out[-1], t[0]
        glue = (is_cjk_char(a) and is_cjk_char(b)) or (a in _OPEN_PUNCT) or (b in _CLOSE_PUNCT)
        out += ("" if glue else " ") + t
    return out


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
            if has_cjk(a) and has_latin(b) and not has_cjk(b) and latin_prose_words(b):
                return a.strip(), b.strip()   # 只有拉丁侧是“整句英文”才拆；"(MPa)"、" (°C/10 min)" 这类单位括号不拆
            if has_cjk(b) and not has_cjk(a) and latin_prose_words(a):
                return b.strip(), a.strip()
    if has_cjk(t) and has_latin(t):
        # 中文在前英文在后（或反之）按 CJK 段与拉丁段切开
        m = re.search(r"([\u3400-\u9fff\uf900-\ufaff\u3000-\u303f，。、；：！？（）]+.*)$", t)
        if m and m.start() > 0 and not has_cjk(t[:m.start()]):
            return t[m.start():].strip(), t[:m.start()].strip()
        m2 = re.search(r"[A-Za-z].*$", t)
        if m2 and m2.start() > 0 and has_cjk(t[:m2.start()]) and latin_prose_words(t[m2.start():]):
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
_UNIT_BASE = ("%|‰|°C|℃|°|K|mg|g|kg|µg|μg|ng|mL|ml|L|µL|μL|nL|mM|µM|μM|nM|M|mol|mmol|µmol|μmol|kPa|MPa|GPa|Pa|eV|keV|MeV|"
             "Hz|kHz|MHz|GHz|nm|µm|μm|pm|mm|cm|dm|m|km|ms|µs|μs|ns|ps|s|min|h|d|day|days|wk|yr|years?|a\\.u\\.|AU|W|mW|kW|"
             "V|mV|kV|A|mA|Ω|ohm|J|kJ|MJ|cal|kcal|rpm|×|/|·")
# 指数/下标后缀：⁻¹ ⁻² ⁻³ ⁺ ⁰ ¹ ² ³ ₀ ₁ ₂ ₃ 或 ^-1 / [-1] 写法
_EXP = r"(?:[\^]?[\-−]?[0-9]+|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉]+)?"
_UNIT_RE = re.compile(r"^(?:%s)%s(?:[·/]?(?:%s)%s)?$" % (_UNIT_BASE, _EXP, _UNIT_BASE, _EXP), re.I)


def tokenize(text):
    """切成不可再拆的 token：拉丁词/数字、空白、单个其他字符；并把“数值 + 单位（含 °C、mg L⁻¹ 等）”粘在一起。"""
    raw = re.findall(r"[A-Za-z0-9][A-Za-z0-9.,%°µμ⁻⁺⁰¹²³₀₁₂₃₄₅₆₇₈₉·′'\-/×+]*|\s+|.", str(text))
    out = []
    i = 0
    while i < len(raw):
        tok = raw[i]
        if re.fullmatch(r"\d[\d.,]*(?:[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉]+)?", tok or ""):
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
    # 行首/行尾禁则：左括号、左引号不留在行尾；右括号、句末标点不放行首（移动后不增删任何字符）
    for i in range(len(lines) - 1):
        moved = True
        guard = 0
        while moved and guard < 6:
            moved = False
            guard += 1
            if len(lines[i]) > 1 and lines[i][-1] in _OPEN_PUNCT:
                lines[i], lines[i + 1] = lines[i][:-1].rstrip(), lines[i][-1] + lines[i + 1].lstrip()
                moved = True
            if lines[i + 1] and lines[i + 1][0] in _CLOSE_PUNCT:
                lines[i], lines[i + 1] = lines[i] + lines[i + 1][0], lines[i + 1][1:].lstrip()
                moved = True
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
        if (not has_cjk(zh)) and latin_prose_words(zh):
            note.append("LANG_CONFLICT_zh_required_but_text_is_Latin")
    return [zh], [], ",".join(note) or "given"


_UNIT_LATIN_RE = re.compile(
    r"(?:°C|℃|°|MPa|kPa|GPa|Pa|mg|kg|µg|μg|ng|mL|ml|µL|μL|nL|mM|µM|μM|nM|mol|mmol|kHz|MHz|GHz|Hz|eV|keV|MeV|"
    r"nm|µm|μm|mm|cm|km|ms|µs|μs|ns|min|hr|rpm|a\.u\.|AU|OD\d*|pH|SD|SEM|CV|IC50|EC50|CO₂?|O₂?|N₂?|H₂O|R²|\bn\b)", re.I)


def latin_prose_words(s):
    """抽出“整句拉丁文”的单词：先去掉单位/符号/化学式（°C、MPa、CO₂、OD、SD…）与数字，剩下的 ≥2 字母词视为拉丁文内容。"""
    t = _UNIT_LATIN_RE.sub(" ", str(s or ""))
    return re.findall(r"[A-Za-z]{2,}", t)


def _lang_neutral(s):
    """语言中性标签：无中文、无整句拉丁文，只有数字/符号/单位（如 ±0.05、10⁻³ s⁻¹、37 °C）。"""
    t = str(s or "")
    if not t.strip() or has_cjk(t) or latin_prose_words(t):
        return False
    return bool(re.search(r"[0-9⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉±°%μµ]", t))


def zh_text_ok(s):
    s = str(s or "")
    if not s.strip():
        return False
    if has_cjk(s):
        return not latin_prose_words(s)
    return _lang_neutral(s)


def en_text_ok(s):
    s = str(s or "")
    if not s.strip() or has_cjk(s):
        return False
    return bool(has_latin(s)) or _lang_neutral(s)


def check_language(lines_zh, lines_en, lang):
    """语言版本是否严格符合要求（允许单位/符号/公式；只把缺中文或含整句拉丁文判为冲突）。返回 (ok, detail)。"""
    zt = " ".join(lines_zh or [])
    et = " ".join(lines_en or [])
    if lang == "zh":
        ok = zh_text_ok(zt)
        return ok, "要求中文：%s" % ("中文（允许 °C/MPa/CO₂ 等单位符号）" if ok else "不满足（%r）" % zt[:40])
    if lang == "en":
        ok = en_text_ok(et)
        return ok, "要求英文：%s" % ("英文/符号（允许 ±0.05、10⁻³ s⁻¹ 等）" if ok else "不满足（%r）" % et[:40])
    ok = zh_text_ok(zt) and en_text_ok(et) and has_cjk(zt)
    return ok, "要求中英双语（中文行 %s / 英文行 %s）" % ("有" if zt else "缺", "有" if et else "缺")


# ---------------------------------------------------------------- 字号阶梯 + 换行拟合
def fit_block(zh_lines, en_lines, box_w, box_h, base_size, font_zh, font_en, min_size_ratio=0.75,
              min_size=11.0, lead=1.22, en_ratio=0.9, max_lines_zh=2, max_lines_en=3,
              extra_lines=(3, 4), hard_min=7.0):
    """在 box_w × box_h 里拟合（中文块 + 英文块）。
    优先级：字号（不低于可读下限）> 行数（先 2/3 行，再 3/4 行合理折行）> 缩小字号。
    可读下限 = min(base, max(11pt, 0.75×base))；下限仍放不下时停在可读下限并标 fits=False（不再一路缩到 7pt），
    由调用方尝试「安全外扩框」（不压盖其它标签/文字与画布边界）后再拟合。hard_min 仅记录为绝对底线。"""
    base_size = float(base_size)
    lo_read = min(base_size, max(float(min_size), base_size * float(min_size_ratio)))

    def build(size, mzh, men):
        zl = []
        for z in zh_lines:
            zl += wrap_lines(z, size, box_w, mzh)
        esz = round(size * en_ratio, 2)
        el = []
        for e in en_lines:
            el += wrap_lines(e, esz, box_w, men)
        lines = []
        for t in zl:
            lines.append({"text": t, "size": round(size, 2), "font": font_zh, "lang": "zh", "w": round(text_width(t, size), 2)})
        for t in el:
            lines.append({"text": t, "size": esz, "font": font_en, "lang": "en", "w": round(text_width(t, esz), 2)})
        total_h = sum(l["size"] * lead for l in lines) if lines else 0.0
        widest = max([l["w"] for l in lines] or [0.0])
        ok = (widest <= box_w + 0.01) and (total_h <= box_h + 0.01) and bool(lines)
        return {"lines": lines, "font_size": round(size, 2), "block_h": round(total_h, 2), "block_w": round(widest, 2),
                "n_lines": len(lines), "fits": bool(ok)}

    caps = [(int(max_lines_zh), int(max_lines_en))]
    if tuple(extra_lines) != caps[0]:
        caps.append((int(extra_lines[0]), int(extra_lines[1])))
    size = round(base_size, 2)
    while size >= lo_read - 1e-9:
        for (mzh, men) in caps:
            cand = build(size, mzh, men)
            if cand["fits"]:
                cand["min_readable_size"] = round(lo_read, 2)
                cand["base_size"] = round(base_size, 2)
                return cand
        size = round(size - 0.5, 2)
    cand = build(lo_read, caps[-1][0], caps[-1][1])
    cand["fits"] = False
    cand["min_readable_size"] = round(lo_read, 2)
    cand["base_size"] = round(base_size, 2)
    cand["hard_min"] = float(hard_min)
    return cand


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
    """在源 SVG 里把匹配 old 的 <text> 元素替换成新文本。
    - 纯文字比较（去标签后按 normalize_text 比较），因此源里用 <tspan> 写上下标/分行的文字也能匹配；
    - 只动纯文字 == old 且出现次数为 1 的 <text>；其它元素逐字节不动；
    - 同步写入 font-size 与 font-family（字体要求；单行写 <text>，多行每行 <tspan>，双语行可各带字体）。
    返回 (new_svg, [被替换的 old], [未找到的 old])。"""
    done, missed = [], []
    s = svg_text
    pat = re.compile(r"(<text\b[^>]*>)(.*?)(</text>)", re.S)
    for rep in replacements:
        old, lines = rep["old"], rep["lines"]
        want = normalize_text(old)
        hits = []
        for m in pat.finditer(s):
            inner = m.group(2)
            p0 = normalize_text(re.sub(r"<[^>]+>", "", inner))   # tspan 紧邻拼接（10<tspan>⁻³</tspan> → 10⁻³）
            p1 = normalize_text(re.sub(r"<[^>]+>", " ", inner))  # tspan 分行/分段（按空格合并）
            if want in (p0, p1):
                hits.append(m)
        if len(hits) != 1:
            missed.append(old)
            continue
        m = hits[0]
        open_tag = m.group(1)
        fs0 = lines[0].get("size") if lines else None
        fams = []
        for l in lines:
            f = l.get("font")
            if f and f not in fams:
                fams.append(f)
        if fs0:
            if 'font-size="' in open_tag:
                open_tag = re.sub(r'font-size="[^"]*"', 'font-size="%.1f"' % float(fs0), open_tag)
            else:
                open_tag = open_tag[:-1] + ' font-size="%.1f">' % float(fs0)
        if len(fams) == 1:
            if 'font-family="' in open_tag:
                open_tag = re.sub(r'font-family="[^"]*"', 'font-family="%s"' % _esc(fams[0]), open_tag)
            else:
                open_tag = open_tag[:-1] + ' font-family="%s">' % _esc(fams[0])
        if len(lines) == 1:
            new_inner = _esc(lines[0]["text"])
        else:
            x_m = re.search(r'\bx="([^"]+)"', open_tag)
            x = x_m.group(1) if x_m else "0"
            parts = []
            for i, l in enumerate(lines):
                dy = "0" if i == 0 else "%.2fem" % 1.22
                fa = "" if len(fams) <= 1 else ' font-family="%s" font-size="%.1f"' % (_esc(l.get("font") or ""), float(l["size"]))
                parts.append('<tspan x="%s" dy="%s"%s>%s</tspan>' % (x, dy, fa, _esc(l["text"])))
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
    """列出源 SVG 里所有 <text> 的纯文字（含 <tspan> 嵌套写法，按空白合并；用于“非目标文字保持不变”自检）。"""
    out = []
    for m in re.finditer(r"<text\b[^>]*>(.*?)</text>", svg_text, re.S):
        plain = re.sub(r"<[^>]+>", " ", m.group(1))
        out.append(re.sub(r"\s+", " ", plain).strip())
    return out


def svg_text_boxes(svg_text):
    """粗估源 SVG 里每个 <text> 的占用框（按 font-size 与估算字宽；anchor=start/middle/end），用于“安全外扩框”避让。
    返回 [{"text":…, "bbox":(x,y,w,h)}]。只作避让参考，不修改 SVG。"""
    out = []
    for m in re.finditer(r"<text\b([^>]*)>(.*?)</text>", svg_text, re.S):
        attrs, inner = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
        txt = re.sub(r"\s+", " ", inner).strip()
        xm = re.search(r'\bx="([-\d.]+)"', attrs)
        ym = re.search(r'\by="([-\d.]+)"', attrs)
        fm = re.search(r'font-size="([\d.]+)', attrs)
        if not (xm and ym and fm) or not txt:
            continue
        size = float(fm.group(1))
        w = text_width(txt, size)
        h = size * 1.2
        xv, yv = float(xm.group(1)), float(ym.group(1))
        am = re.search(r'text-anchor="([a-z]+)"', attrs)
        anc = am.group(1) if am else "start"
        x0 = xv - w / 2.0 if anc == "middle" else (xv - w if anc == "end" else xv)
        out.append({"text": txt, "bbox": (x0, yv - size * 0.95, w, h)})
    return out


# ---------------------------------------------------------------- 可选：PIL 位图合成
_FONT_FAMILY_HINTS = [
    (("noto sans cjk", "notosanscjk", "思源黑体", "source han sans", "source han"),
     ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
      "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf"]),
    (("microsoft yahei", "微软雅黑", "yahei"), ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyh.ttf"]),
    (("simhei", "黑体"), ["C:/Windows/Fonts/simhei.ttf"]),
    (("simsun", "宋体", "songti", "nsimsun"), ["C:/Windows/Fonts/simsun.ttc", "C:/Windows/Fonts/nsimsun.ttf"]),
    (("kaiti", "楷体", "simkai"), ["C:/Windows/Fonts/simkai.ttf"]),
    (("fangsong", "仿宋"), ["C:/Windows/Fonts/simfang.ttf"]),
    (("pingfang", "苹方"), ["/System/Library/Fonts/PingFang.ttc"]),
    (("wqy", "wenquanyi", "文泉驿"), ["/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"]),
    (("arial",), ["C:/Windows/Fonts/arial.ttf", "/Library/Fonts/Arial.ttf",
                  "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]),
    (("helvetica",), ["/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arial.ttf",
                      "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]),
    (("times",), ["C:/Windows/Fonts/times.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
                  "/System/Library/Fonts/Times.ttc"]),
    (("calibri",), ["C:/Windows/Fonts/calibri.ttf"]),
    (("segoe",), ["C:/Windows/Fonts/segoeui.ttf"]),
    (("dejavu",), ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]),
]


def find_font_file(lang, hint=None):
    """按字体要求（族名或路径）定位字体文件：hint 可直接是字体文件路径或族名（如 'Times New Roman'、'SimHei'、'微软雅黑'）；
    找不到映射时退回环境变量 G04_FONT_ZH / G04_FONT_EN 与各平台常用字体列表。"""
    cands = []
    if hint and os.path.exists(str(hint)):
        return str(hint)
    if hint:
        hl = str(hint).lower()
        for keys, paths in _FONT_FAMILY_HINTS:
            if any(kk in hl for kk in keys):
                cands += paths
                break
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


def _gradient_fill(im, box):
    """背景非均匀时的确定性填补：框内每一行按左右两侧环带中位色线性插值（对垂直/水平渐变都较稳）。"""
    x, y, w, h = [int(round(v)) for v in box]
    W, H = im.size
    px = im.load()
    med_cache = {}

    def med(pts):
        good = [p for p in pts if 0 <= p[0] < W and 0 <= p[1] < H]
        if not good:
            return None
        cs = sorted((px[a, b] for a, b in good), key=lambda c: c[0] + c[1] + c[2])
        return cs[len(cs) // 2]

    for yy in range(max(0, y), min(H, y + h)):
        L = med([(x - 1 - k, yy) for k in range(3)] + [(x - 2, yy)])
        Rt = med([(x + w + k, yy) for k in range(3)] + [(x + w + 1, yy)])
        if L is None or Rt is None:
            L = Rt = med([(x + k, y - 1) for k in range(0, max(1, w), max(1, w // 6))] + [(x + k, y + h) for k in range(0, max(1, w), max(1, w // 6))]) or (255, 255, 255)
            Rt = L
        for xx in range(max(0, x), min(W, x + w)):
            t = 0.0 if w <= 1 else (xx - x) / float(max(1, w - 1))
            px[xx, yy] = tuple(int(round(L[j] * (1 - t) + Rt[j] * t)) for j in range(3))
    return


def pil_composite(src_image, placed, out_png, fills):
    """在源位图上把每个标签框内盖掉旧字、再画新字。fills[id] 可为 (r,g,b) 或 {"fill":…, "mode": "flat"|"gradient"}：
    flat → 平涂；gradient（框外环带背景非均匀）→ 行向渐变填补，降低色斑/补丁感。无 Pillow/字体返回 (False, 原因)。"""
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
            bg = fills.get(p["id"], (255, 255, 255))
            mode = bg.get("mode") if isinstance(bg, dict) else "flat"
            col = (bg.get("fill") if isinstance(bg, dict) else bg) or (255, 255, 255)
            if mode == "gradient":
                _gradient_fill(im, p["erase"])
                dr = ImageDraw.Draw(im)
            else:
                dr.rectangle([x, y, x + w, y + h], fill=col)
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
