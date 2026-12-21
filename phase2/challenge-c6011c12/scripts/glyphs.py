#!/usr/bin/env python3
"""glyphs.py — 系列图对象画法库（同一对象在任何图里都调同一个 glyph，保证"画法统一"）。

约定:
  * 每个 glyph 在本地坐标 (0,0) 为中心、半边长 s 的方框内作图（只用 circle/ellipse/rect/line/polyline/polygon）
  * 只用语义角色取色：C = {"primary","secondary","accent","neutral","highlight","line","text"}（来自 style.json）
  * 输出 <g data-object="…" data-glyph="名字@s@角色摘要" transform="translate(cx,cy)">…</g>
    → check_series.py 用 data-object / data-glyph 复核"跨图同一对象画法是否一致"
"""
import re

from serieslib import esc

SYNONYMS = {
    "cell": ["cell", "细胞", "t细胞", "t cell", "癌细胞", "肿瘤细胞", "免疫细胞", "干细胞"],
    "neuron": ["neuron", "神经元", "神经细胞", "nerve", "轴突", "axon"],
    "nanoparticle": ["nanoparticle", "纳米粒", "纳米颗粒", "纳米球", "纳米载体", "nanocarrier", "np", "纳米"],
    "liposome": ["liposome", "脂质体", "囊泡", "vesicle", "外泌体", "exosome", "胶束", "micelle", "纳米胶束"],
    "molecule": ["molecule", "分子", "化合物", "compound", "化学结构", "小分子化合物"],
    "drug": ["drug", "药物", "胶囊", "capsule", "药片", "pill", "小分子药物"],
    "dna": ["dna", "核酸", "基因", "gene", "rna", "质粒", "plasmid", "核酸链"],
    "protein": ["protein", "蛋白", "蛋白质", "酶", "enzyme", "多肽", "peptide"],
    "antibody": ["antibody", "抗体", "igg", "免疫球蛋白", "fab"],
    "membrane": ["membrane", "膜", "细胞膜", "脂质双层", "lipid bilayer", "双层膜"],
    "receptor": ["receptor", "受体", "抗原", "antigen", "配体", "ligand", "通道", "channel"],
    "bacteria": ["bacteria", "细菌", "菌", "大肠杆菌", "e. coli", "microbe", "微生物"],
    "virus": ["virus", "病毒", "噬菌体", "phage", "腺病毒", "aav", "慢病毒"],
    "mouse": ["mouse", "小鼠", "鼠", "mice", "动物", "animal", "体内", "in vivo"],
    "flask": ["flask", "锥形瓶", "烧瓶", "反应瓶", "反应", "reaction", "瓶"],
    "syringe": ["syringe", "注射器", "注射", "injection", "针", "给药", "dose"],
    "plate": ["plate", "孔板", "培养板", "96孔板", "well plate", "培养皿", "dish"],
}


def canonical_object(name):
    """把对象名（中英混写、带修饰词）归到标准 glyph 名；找不到 → 'unknown'。"""
    if name is None:
        return "unknown"
    s = str(name).strip().lower()
    if s in SYNONYMS:
        return s
    for canon, alts in SYNONYMS.items():
        for a in alts:
            if a.lower() in s:
                return canon
    return "unknown"


def _el(tag, **kw):
    parts = []
    for k, v in kw.items():
        if v is None:
            continue
        parts.append('%s="%s"' % (k.replace("_", "-"), v))
    return "<%s %s/>" % (tag, " ".join(parts))


def _pts(points):
    return " ".join("%.2f,%.2f" % (x, y) for x, y in points)


def _poly(pts, fill, stroke, sw, closed=True):
    t = "polygon" if closed else "polyline"
    return _el(t, points=_pts(pts), fill=fill, stroke=stroke, stroke_width=sw, stroke_linejoin="round")


def g_cell(s, C, sw):
    return [_el("ellipse", cx=0, cy=0, rx="%.2f" % s, ry="%.2f" % (s * 0.86),
                fill=C["primary"], stroke=C["line"], stroke_width=sw),
            _el("circle", cx="%.2f" % (s * 0.12), cy="%.2f" % (-s * 0.05), r="%.2f" % (s * 0.33),
                fill=C["secondary"], stroke=C["line"], stroke_width=sw * 0.8)]


def g_neuron(s, C, sw):
    return [_el("line", x1=0, y1=0, x2="%.2f" % (-s), y2="%.2f" % (-s * 0.7), stroke=C["line"], stroke_width=sw),
            _el("line", x1=0, y1=0, x2="%.2f" % (-s), y2="%.2f" % (s * 0.6), stroke=C["line"], stroke_width=sw),
            _el("line", x1=0, y1=0, x2="%.2f" % (-s * 0.55), y2="%.2f" % s, stroke=C["line"], stroke_width=sw),
            _el("line", x1="%.2f" % (s * 0.25), y1=0, x2=s, y2=0, stroke=C["line"], stroke_width=sw),
            _el("circle", cx=0, cy=0, r="%.2f" % (s * 0.32), fill=C["primary"], stroke=C["line"], stroke_width=sw),
            _el("circle", cx="%.2f" % (s * 0.08), cy=0, r="%.2f" % (s * 0.12), fill=C["secondary"]),
            _el("circle", cx=s, cy=0, r="%.2f" % (s * 0.1), fill=C["accent"])]


def g_nanoparticle(s, C, sw):
    out = [_el("circle", cx=0, cy=0, r="%.2f" % (s * 0.88), fill=C["secondary"], stroke=C["line"], stroke_width=sw)]
    for (dx, dy) in ((0, 0), (0.38, 0.22), (-0.34, 0.26), (-0.05, -0.4), (0.3, -0.3)):
        out.append(_el("circle", cx="%.2f" % (dx * s), cy="%.2f" % (dy * s), r="%.2f" % (s * 0.16), fill=C["accent"]))
    return out


def g_liposome(s, C, sw):
    out = [_el("circle", cx=0, cy=0, r="%.2f" % (s * 0.9), fill="none", stroke=C["line"], stroke_width=sw * 1.6),
           _el("circle", cx=0, cy=0, r="%.2f" % (s * 0.36), fill=C["primary"], stroke=C["line"], stroke_width=sw * 0.8)]
    import math
    for i in range(10):
        a = 2 * math.pi * i / 10
        out.append(_el("circle", cx="%.2f" % (s * 0.68 * math.cos(a)), cy="%.2f" % (s * 0.68 * math.sin(a)),
                       r="%.2f" % (s * 0.1), fill=C["accent"]))
    return out


def g_molecule(s, C, sw):
    import math
    pts = [(s * 0.8 * math.cos(math.radians(60 * i)), s * 0.8 * math.sin(math.radians(60 * i))) for i in range(6)]
    out = [_poly(pts, "none", C["line"], sw * 1.3)]
    for i in (0, 2, 4):
        out.append(_el("circle", cx="%.2f" % pts[i][0], cy="%.2f" % pts[i][1], r="%.2f" % (s * 0.14), fill=C["accent"]))
    out.append(_el("line", x1="%.2f" % pts[1][0], y1="%.2f" % pts[1][1], x2="%.2f" % (s * 1.15), y2="%.2f" % (s * 0.35),
                   stroke=C["line"], stroke_width=sw))
    out.append(_el("circle", cx="%.2f" % (s * 0.98), cy="%.2f" % (s * 0.52), r="%.2f" % (s * 0.16), fill=C["primary"]))
    return out


def g_drug(s, C, sw):
    return [_el("rect", x="%.2f" % (-s * 0.85), y="%.2f" % (-s * 0.38), width="%.2f" % (s * 1.7), height="%.2f" % (s * 0.76),
                rx="%.2f" % (s * 0.38), ry="%.2f" % (s * 0.38), fill=C["primary"], stroke=C["line"], stroke_width=sw),
            _el("rect", x="%.2f" % (0), y="%.2f" % (-s * 0.38), width="%.2f" % (s * 0.85), height="%.2f" % (s * 0.76),
                rx="%.2f" % (s * 0.38), ry="%.2f" % (s * 0.38), fill=C["accent"], stroke=C["line"], stroke_width=sw),
            _el("line", x1=0, y1="%.2f" % (-s * 0.38), x2=0, y2="%.2f" % (s * 0.38), stroke=C["line"], stroke_width=sw)]


def g_dna(s, C, sw):
    out = []
    n = 7
    top, bot = [], []
    for i in range(n):
        x = -s + 2 * s * i / (n - 1)
        y = 0.42 * s * (1 if i % 2 else -1)
        top.append((x, y))
        bot.append((x, -y))
    out.append(_poly(top, "none", C["primary"], sw * 1.6, closed=False))
    out.append(_poly(bot, "none", C["accent"], sw * 1.6, closed=False))
    for i in range(n):
        out.append(_el("line", x1="%.2f" % top[i][0], y1="%.2f" % top[i][1], x2="%.2f" % bot[i][0], y2="%.2f" % bot[i][1],
                       stroke=C["line"], stroke_width=sw * 0.8))
    return out


def g_protein(s, C, sw):
    import math
    pts = []
    for i in range(9):
        a = 2 * math.pi * i / 9
        rr = s * (0.86 if i % 2 == 0 else 0.7)
        pts.append((rr * math.cos(a), rr * math.sin(a)))
    return [_poly(pts, C["primary"], C["line"], sw),
            _el("circle", cx="%.2f" % (s * 0.1), cy="%.2f" % (s * 0.05), r="%.2f" % (s * 0.26), fill=C["secondary"])]


def g_antibody(s, C, sw):
    return [_poly([(-s * 0.72, -s * 0.86), (0, -s * 0.1), (s * 0.72, -s * 0.86)], "none", C["primary"], sw * 2.6, closed=False),
            _el("line", x1=0, y1="%.2f" % (-s * 0.1), x2=0, y2=s, stroke=C["primary"], stroke_width=sw * 2.6)]


def g_membrane(s, C, sw):
    out = [_el("line", x1="%.2f" % (-s), y1="%.2f" % (-s * 0.16), x2=s, y2="%.2f" % (-s * 0.16), stroke=C["line"], stroke_width=sw),
           _el("line", x1="%.2f" % (-s), y1="%.2f" % (s * 0.16), x2=s, y2="%.2f" % (s * 0.16), stroke=C["line"], stroke_width=sw)]
    for i in range(6):
        x = -s * 0.85 + 1.7 * s * i / 5
        out.append(_el("circle", cx="%.2f" % x, cy="%.2f" % (-s * 0.16), r="%.2f" % (s * 0.09), fill=C["primary"]))
        out.append(_el("circle", cx="%.2f" % x, cy="%.2f" % (s * 0.16), r="%.2f" % (s * 0.09), fill=C["primary"]))
    return out


def g_receptor(s, C, sw):
    out = g_membrane(s, C, sw)
    out.append(_el("line", x1=0, y1="%.2f" % (-s * 0.16), x2=0, y2="%.2f" % (-s * 0.45), stroke=C["accent"], stroke_width=sw * 2.0))
    out.append(_poly([(-s * 0.28, -s * 0.86), (0, -s * 0.45), (s * 0.28, -s * 0.86)], "none", C["accent"], sw * 2.0, closed=False))
    return out


def g_bacteria(s, C, sw):
    return [_el("rect", x="%.2f" % (-s * 0.9), y="%.2f" % (-s * 0.4), width="%.2f" % (s * 1.8), height="%.2f" % (s * 0.8),
                rx="%.2f" % (s * 0.4), ry="%.2f" % (s * 0.4), fill=C["primary"], stroke=C["line"], stroke_width=sw),
            _el("polyline", points=_pts([(s * 0.9, 0), (s * 1.15, s * 0.3), (s * 1.35, 0)]), fill="none",
                stroke=C["line"], stroke_width=sw),
            _el("circle", cx="%.2f" % (-s * 0.35), cy="%.2f" % (-s * 0.05), r="%.2f" % (s * 0.14), fill=C["accent"]),
            _el("circle", cx="%.2f" % (s * 0.2), cy="%.2f" % (s * 0.08), r="%.2f" % (s * 0.12), fill=C["secondary"])]


def g_virus(s, C, sw):
    import math
    out = [_el("circle", cx=0, cy=0, r="%.2f" % (s * 0.6), fill=C["secondary"], stroke=C["line"], stroke_width=sw)]
    for i in range(8):
        a = 2 * math.pi * i / 8
        out.append(_el("line", x1="%.2f" % (s * 0.6 * math.cos(a)), y1="%.2f" % (s * 0.6 * math.sin(a)),
                       x2="%.2f" % (s * 0.92 * math.cos(a)), y2="%.2f" % (s * 0.92 * math.sin(a)),
                       stroke=C["line"], stroke_width=sw))
    out.append(_el("circle", cx="%.2f" % (-s * 0.2), cy="%.2f" % (s * 0.1), r="%.2f" % (s * 0.14), fill=C["accent"]))
    out.append(_el("circle", cx="%.2f" % (s * 0.18), cy="%.2f" % (-s * 0.15), r="%.2f" % (s * 0.12), fill=C["primary"]))
    return out


def g_mouse(s, C, sw):
    return [_el("polyline", points=_pts([(-s * 0.8, s * 0.2), (-s * 1.1, s * 0.45), (-s * 1.25, s * 0.2)]), fill="none",
                stroke=C["line"], stroke_width=sw * 1.4),
            _el("ellipse", cx="%.2f" % (-s * 0.15), cy="%.2f" % (s * 0.2), rx="%.2f" % (s * 0.72), ry="%.2f" % (s * 0.46),
                fill=C["primary"], stroke=C["line"], stroke_width=sw),
            _el("circle", cx="%.2f" % (s * 0.52), cy="%.2f" % (-s * 0.1), r="%.2f" % (s * 0.34), fill=C["primary"],
                stroke=C["line"], stroke_width=sw),
            _el("circle", cx="%.2f" % (s * 0.46), cy="%.2f" % (-s * 0.44), r="%.2f" % (s * 0.15), fill=C["secondary"],
                stroke=C["line"], stroke_width=sw),
            _el("circle", cx="%.2f" % (s * 0.68), cy="%.2f" % (-s * 0.14), r="%.2f" % (s * 0.06), fill=C["text"])]


def g_flask(s, C, sw):
    return [_el("rect", x="%.2f" % (-s * 0.18), y="%.2f" % (-s * 0.95), width="%.2f" % (s * 0.36), height="%.2f" % (s * 0.42),
                fill=C["neutral"], stroke=C["line"], stroke_width=sw),
            _poly([(-s * 0.18, -s * 0.55), (s * 0.18, -s * 0.55), (s * 0.8, s * 0.9), (-s * 0.8, s * 0.9)], C["primary"], C["line"], sw),
            _poly([(-s * 0.45, s * 0.25), (s * 0.45, s * 0.25), (s * 0.8, s * 0.9), (-s * 0.8, s * 0.9)], C["accent"], "none", 0)]


def g_syringe(s, C, sw):
    return [_el("rect", x="%.2f" % (-s * 0.8), y="%.2f" % (-s * 0.24), width="%.2f" % (s * 1.1), height="%.2f" % (s * 0.48),
                rx="%.2f" % (s * 0.06), fill=C["neutral"], stroke=C["line"], stroke_width=sw),
            _el("rect", x="%.2f" % (-s * 0.78), y="%.2f" % (-s * 0.2), width="%.2f" % (s * 0.5), height="%.2f" % (s * 0.4), fill=C["accent"]),
            _el("rect", x="%.2f" % (-s * 0.98), y="%.2f" % (-s * 0.36), width="%.2f" % (s * 0.16), height="%.2f" % (s * 0.72),
                fill=C["primary"], stroke=C["line"], stroke_width=sw),
            _el("line", x1="%.2f" % (s * 0.3), y1=0, x2="%.2f" % (s * 1.05), y2=0, stroke=C["line"], stroke_width=sw * 1.4)]


def g_plate(s, C, sw):
    out = [_el("rect", x="%.2f" % (-s * 0.92), y="%.2f" % (-s * 0.62), width="%.2f" % (s * 1.84), height="%.2f" % (s * 1.24),
               rx="%.2f" % (s * 0.12), ry="%.2f" % (s * 0.12), fill=C["neutral"], stroke=C["line"], stroke_width=sw)]
    cols = ["primary", "primary", "accent", "secondary", "neutral", "primary"]
    k = 0
    for row in range(2):
        for col in range(3):
            out.append(_el("circle", cx="%.2f" % (-s * 0.55 + col * s * 0.55), cy="%.2f" % (-s * 0.26 + row * s * 0.52),
                           r="%.2f" % (s * 0.18), fill=C[cols[k]], stroke=C["line"], stroke_width=sw * 0.7))
            k += 1
    return out


def g_unknown(s, C, sw):
    return [_el("rect", x="%.2f" % (-s * 0.8), y="%.2f" % (-s * 0.8), width="%.2f" % (s * 1.6), height="%.2f" % (s * 1.6),
                rx="%.2f" % (s * 0.2), ry="%.2f" % (s * 0.2), fill="none", stroke=C["line"], stroke_width=sw, stroke_dasharray="6 4"),
            _el("circle", cx=0, cy="%.2f" % (-s * 0.22), r="%.2f" % (s * 0.24), fill="none", stroke=C["line"], stroke_width=sw),
            _el("line", x1=0, y1="%.2f" % (s * 0.0), x2=0, y2="%.2f" % (s * 0.3), stroke=C["line"], stroke_width=sw),
            _el("circle", cx=0, cy="%.2f" % (s * 0.52), r="%.2f" % (s * 0.08), fill=C["line"])]


GLYPHS = {
    "cell": g_cell, "neuron": g_neuron, "nanoparticle": g_nanoparticle, "liposome": g_liposome,
    "molecule": g_molecule, "drug": g_drug, "dna": g_dna, "protein": g_protein,
    "antibody": g_antibody, "membrane": g_membrane, "receptor": g_receptor, "bacteria": g_bacteria,
    "virus": g_virus, "mouse": g_mouse, "flask": g_flask, "syringe": g_syringe,
    "plate": g_plate, "unknown": g_unknown,
}


def glyph_markup(obj, cx, cy, s, colors, sw):
    """返回一个 glyph 的 SVG <g>（含 data-object / data-glyph 供一致性检查）。"""
    canon = canonical_object(obj)
    fn = GLYPHS.get(canon, GLYPHS["unknown"])
    els = fn(s, colors, sw)
    sig = "%s@%d" % (canon, int(round(s)))
    return ('<g data-object="%s" data-glyph="%s" transform="translate(%.1f,%.1f)">%s</g>'
            % (canon, sig, cx, cy, "".join(els)))


def glyph_size_for_canvas(w, h):
    return max(18.0, min(64.0, min(w, h) / 14.0))
