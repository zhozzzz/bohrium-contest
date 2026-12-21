#!/usr/bin/env python3
"""serieslib.py — 系列图风格统一 Skill 的公共工具（纯标准库）。

内容:
  * JSON 读写（utf-8-sig 容忍 BOM）
  * XML/SVG 转义、颜色解析（hex / rgb() / 常见命名色）与最近色映射
  * 样式 token 的默认值（palette / fonts / stroke ladder / type scale / roles）
  * 读 case.json 的通用小工具（按字段名找，找不到再递归找）
"""
import json
import math
import os
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"

# 语义角色配色（默认；来自 Okabe–Ito 色盲安全色 + 中性灰）
DEFAULT_ROLES = {
    "primary": "#0072B2",
    "secondary": "#E69F00",
    "accent": "#009E73",
    "neutral": "#999999",
    "highlight": "#D55E00",
    "line": "#333333",
    "text": "#1A1A1A",
    "muted": "#6B6B6B",
    "bg": "#FFFFFF",
}
DEFAULT_PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#999999", "#333333"]
DEFAULT_FONTS = ["Arial", "Helvetica", "DejaVu Sans", "sans-serif"]
STROKE_LADDER = [0.75, 1.0, 1.5, 2.25, 3.0]
TYPE_SCALE = {"panel": 22, "title": 16, "label": 12, "small": 10, "legend": 10}

NAMED_COLORS = {
    "black": "#000000", "white": "#FFFFFF", "red": "#E02020", "green": "#009E73", "blue": "#0072B2",
    "orange": "#E69F00", "yellow": "#F0E442", "purple": "#CC79A7", "gray": "#999999", "grey": "#999999",
    "brown": "#8C564B", "pink": "#FF69B4", "cyan": "#56B4E9", "magenta": "#D81B60",
    "红": "#E02020", "红色": "#E02020", "绿": "#009E73", "绿色": "#009E73", "蓝": "#0072B2", "蓝色": "#0072B2",
    "橙": "#E69F00", "橙色": "#E69F00", "黄": "#F0E442", "黄色": "#F0E442", "紫": "#CC79A7", "紫色": "#CC79A7",
    "灰": "#999999", "灰色": "#999999", "黑": "#333333", "黑色": "#333333", "白": "#FFFFFF", "白色": "#FFFFFF",
}


def read_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def parse_color(c):
    """'#abc' / '#aabbcc' / 'rgb(1,2,3)' / 'red' → '#RRGGBB'；无法解析 → None。"""
    if c is None:
        return None
    s = str(c).strip().lower()
    if s in ("none", "transparent", "url(#none)"):
        return None
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    m = re.match(r"^#([0-9a-f]{3})$", s)
    if m:
        h = m.group(1)
        return "#" + "".join(ch * 2 for ch in h).upper()
    m = re.match(r"^#([0-9a-f]{6})$", s)
    if m:
        return "#" + m.group(1).upper()
    m = re.match(r"^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)", s)
    if m:
        r, g, b = (int(float(x)) for x in m.groups())
        return "#%02X%02X%02X" % (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))
    return None


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rel_luminance(h):
    r, g, b = (v / 255.0 for v in hex_to_rgb(h))

    def lin(u):
        return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def color_distance(a, b):
    ra, ga, ba = hex_to_rgb(a)
    rb, gb, bb = hex_to_rgb(b)
    return math.sqrt((ra - rb) ** 2 + (ga - gb) ** 2 + (ba - bb) ** 2)


def nearest_color(c, palette):
    if c is None or not palette:
        return None
    return min(palette, key=lambda p: color_distance(c, p))


def svg_local(tag):
    return tag.split("}", 1)[-1] if "}" in tag else tag


def iter_svg(path):
    """解析 SVG，返回 (root, 元素列表)。"""
    tree = ET.parse(path)
    root = tree.getroot()
    return root, list(root.iter())


def find_key(obj, names, default=None):
    """在 dict 里按候选键名（不区分大小写）找值。"""
    if not isinstance(obj, dict):
        return default
    low = {str(k).lower(): v for k, v in obj.items()}
    for n in names:
        if n.lower() in low:
            return low[n.lower()]
    return default


def deep_find(obj, keys_any, max_depth=8):
    """递归收集：所有 dict 中命中 keys_any（任一键名）的值。"""
    out = []

    def walk(x, d):
        if d > max_depth:
            return
        if isinstance(x, dict):
            for k, v in x.items():
                if str(k).lower() in keys_any:
                    out.append(v)
                walk(v, d + 1)
        elif isinstance(x, list):
            for v in x:
                walk(v, d + 1)

    walk(obj, 0)
    return out


def rel_or_abs(base, p):
    """把相对路径按 base 目录解析成绝对路径。"""
    if not p:
        return p
    if os.path.isabs(p):
        return p
    return os.path.normpath(os.path.join(base, p))
