#!/usr/bin/env python3
"""svg_preview.py — 把本 Skill 生成的 SVG（子集）栅格化成 PNG 预览（Pillow，无 cairo 依赖）。

支持: rect(含 rx) / circle / ellipse / line / polyline / polygon / text；<g transform="translate(x,y)">；
      fill / stroke / stroke-width / font-size / text-anchor / fill-opacity(忽略)。
不支持: path 曲线、渐变、滤镜、clipPath、image —— 遇到时会跳过并记 warning（本 Skill 自产的 SVG 不用这些）。

用法: 作为模块 `render_svg_to_png(svg_path, png_path, width=None) -> (ok, note)`
     或命令行: python scripts/svg_preview.py --svg a.svg --png a.png [--width 1200]
"""
import argparse
import os
import re
import sys

import xml.etree.ElementTree as ET

from serieslib import parse_color, svg_local

_FONT_CACHE = {"path": None, "cjk": None}


def _candidates(cjk=False):
    if cjk:
        return [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf",
                r"C:\Windows\Fonts\simsun.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/System/Library/Fonts/PingFang.ttc"]
    return [r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\msyh.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/System/Library/Fonts/Helvetica.ttc"]


def _find_font(cjk=False):
    key = "cjk" if cjk else "path"
    if _FONT_CACHE.get(key):
        return _FONT_CACHE[key]
    for p in _candidates(cjk):
        if os.path.exists(p):
            _FONT_CACHE[key] = p
            return p
    return None


def _font(size, text=""):
    from PIL import ImageFont
    cjk = any(ord(ch) > 127 for ch in text)
    p = _find_font(cjk) or _find_font(False)
    if p:
        try:
            return ImageFont.truetype(p, int(round(size)))
        except Exception:  # noqa: BLE001
            pass
    return ImageFont.load_default()


def _num(v, default=0.0):
    try:
        return float(str(v).replace("px", "").strip())
    except Exception:  # noqa: BLE001
        return default


def _pts(s):
    out = []
    for tok in re.split(r"[\s,]+", (s or "").strip()):
        if tok:
            try:
                out.append(float(tok))
            except ValueError:
                pass
    return [(out[i], out[i + 1]) for i in range(0, len(out) - 1, 2)]


def render_svg_to_png(svg_path, png_path, width=None):
    """返回 (ok, note)。"""
    try:
        from PIL import Image, ImageDraw
    except Exception as e:  # noqa: BLE001
        return False, "PIL unavailable: %s" % e

    try:
        root = ET.parse(svg_path).getroot()
    except Exception as e:  # noqa: BLE001
        return False, "svg parse failed: %s" % e

    vb = root.get("viewBox")
    if vb:
        x0, y0, vw, vh = [float(t) for t in re.split(r"[\s,]+", vb.strip())]
    else:
        x0, y0 = 0.0, 0.0
        vw = _num(root.get("width"), 1200.0)
        vh = _num(root.get("height"), 800.0)
    if vw <= 0 or vh <= 0:
        return False, "bad viewBox"
    out_w = int(width or vw)
    k = out_w / vw
    out_h = int(round(vh * k))
    img = Image.new("RGB", (out_w, out_h), "white")
    draw = ImageDraw.Draw(img)
    notes = []

    def inher(el, key, default=None):
        v = el.get(key)
        return v if v is not None else default

    def walk(el, ox, oy, st):
        tag = svg_local(el.tag)
        cur = {"fill": inher(el, "fill", st.get("fill")), "stroke": inher(el, "stroke", st.get("stroke")),
               "stroke-width": inher(el, "stroke-width", st.get("stroke-width", "1")),
               "font-size": inher(el, "font-size", st.get("font-size", "12")),
               "text-anchor": inher(el, "text-anchor", st.get("text-anchor", "start"))}
        if tag == "g":
            tr = el.get("transform", "") or ""
            m = re.search(r"translate\(\s*([-\d.]+)[,\s]+([-\d.]+)\s*\)", tr)
            if m:
                ox += float(m.group(1))
                oy += float(m.group(2))
            for ch in list(el):
                walk(ch, ox, oy, cur)
            return
        if tag == "text":
            txt = "".join(el.itertext())
            if txt.strip():
                x, y = _num(el.get("x"), 0) + ox, _num(el.get("y"), 0) + oy
                fs = _num(cur["font-size"], 12) * k
                fnt = _font(max(6, fs), txt)
                anchor = {"start": "lm", "middle": "mm", "end": "rm"}.get(str(cur["text-anchor"]).strip(), "lm")
                fill = parse_color(cur["fill"]) or "#1A1A1A"
                draw.text((x * k, y * k), txt, fill=fill, font=fnt, anchor=anchor)
            return
        attrs = {a: el.get(a) for a in el.attrib}
        fill = parse_color(cur["fill"]) if cur["fill"] not in (None, "none") else None
        stroke = parse_color(cur["stroke"]) if cur["stroke"] not in (None, "none") else None
        try:
            sw = max(1, int(round(_num(cur["stroke-width"], 1.0) * k)))
        except Exception:  # noqa: BLE001
            sw = 1
        if tag == "rect":
            x = _num(attrs.get("x")) + ox
            y = _num(attrs.get("y")) + oy
            w, h = _num(attrs.get("width")), _num(attrs.get("height"))
            rx = _num(attrs.get("rx")) if attrs.get("rx") is not None else 0.0
            box = [x * k, y * k, (x + w) * k, (y + h) * k]
            if rx > 0:
                draw.rounded_rectangle(box, radius=rx * k, fill=fill, outline=stroke, width=sw if stroke else 0)
            else:
                draw.rectangle(box, fill=fill, outline=stroke, width=sw if stroke else 0)
        elif tag == "circle":
            cx, cy, r = _num(attrs.get("cx")) + ox, _num(attrs.get("cy")) + oy, _num(attrs.get("r"))
            draw.ellipse([(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k], fill=fill, outline=stroke,
                         width=sw if stroke else 0)
        elif tag == "ellipse":
            cx, cy = _num(attrs.get("cx")) + ox, _num(attrs.get("cy")) + oy
            rx, ry = _num(attrs.get("rx")), _num(attrs.get("ry"))
            draw.ellipse([(cx - rx) * k, (cy - ry) * k, (cx + rx) * k, (cy + ry) * k], fill=fill, outline=stroke,
                         width=sw if stroke else 0)
        elif tag == "line":
            x1, y1 = _num(attrs.get("x1")) + ox, _num(attrs.get("y1")) + oy
            x2, y2 = _num(attrs.get("x2")) + ox, _num(attrs.get("y2")) + oy
            if stroke:
                draw.line([x1 * k, y1 * k, x2 * k, y2 * k], fill=stroke, width=sw)
        elif tag in ("polyline", "polygon"):
            pts = [(px + ox, py + oy) for px, py in _pts(attrs.get("points"))]
            sp = [(px * k, py * k) for px, py in pts]
            if tag == "polygon" and fill and len(sp) >= 3:
                draw.polygon(sp, fill=fill, outline=stroke)
            elif stroke and len(sp) >= 2:
                draw.line(sp, fill=stroke, width=sw, joint="curve")
        elif tag == "path":
            notes.append("path skipped (rasterizer only supports basic shapes)")
        elif tag == "image":
            notes.append("embedded <image> skipped (not supported by preview rasterizer)")

    for ch in list(root):
        walk(ch, 0.0, 0.0, {})

    os.makedirs(os.path.dirname(os.path.abspath(png_path)) or ".", exist_ok=True)
    img.save(png_path, "PNG")
    return True, ("; ".join(sorted(set(notes)))[:300] or "ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--png", required=True)
    ap.add_argument("--width", type=int, default=0)
    args = ap.parse_args()
    ok, note = render_svg_to_png(args.svg, args.png, args.width or None)
    print("svg_preview:", "OK" if ok else "FAIL", note)
    sys.exit(0 if ok else 6)


if __name__ == "__main__":
    main()
