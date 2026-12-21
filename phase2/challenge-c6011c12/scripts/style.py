#!/usr/bin/env python3
"""style.py — 从 case_brief 生成全系列共用的 style.json（唯一风格来源）与 style.md。

用法:
  python scripts/style.py --brief work/case_brief.json --out out/style.json \
      [--palette "#0072B2,#E69F00,..."] [--fonts "Arial,Helvetica"] [--stroke 1.5] [--canvas 1200x800]

规则:
  * 调色板：优先用 --palette；否则用 brief 里识别到的颜色词（红/蓝/绿/橙/…）转 hex 排前面，其余补 Okabe–Ito 安全色
  * 角色色：primary/secondary/accent/highlight = 调色板前 4 个；neutral/line/text/muted/bg 用中性色
  * 字体：优先 --fonts；否则 brief 识别到的字体排前，补 Arial, Helvetica, DejaVu Sans, sans-serif
  * 线宽阶梯固定 [0.75, 1.0, 1.5, 2.25, 3.0]；字号阶梯 panel 22 / title 16 / label 12 / small 10
  * color_map：restyle 时"原色 → 调色板 token"的持久映射（跨图一致的关键；同色同映射）
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serieslib as sl  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--palette", default="")
    ap.add_argument("--fonts", default="")
    ap.add_argument("--stroke", type=float, default=1.5)
    ap.add_argument("--canvas", default="1200x800")
    args = ap.parse_args()

    brief = sl.read_json(args.brief) if args.brief and os.path.exists(args.brief) else {}
    sr = (brief or {}).get("style_requirements", {})

    if args.palette:
        palette = [c.strip().upper() for c in args.palette.split(",") if c.strip()]
    else:
        detected = []
        for w in sr.get("colors", []):
            c = sl.parse_color(w)
            if c and c not in detected and c not in ("#FFFFFF", "#000000"):
                detected.append(c)
        def _sat(c):
            r, g, b = sl.hex_to_rgb(c)
            return max(r, g, b) - min(r, g, b)
        chromatic = [c for c in detected if _sat(c) >= 30]
        neutral = [c for c in detected if _sat(c) < 30]
        palette = list(chromatic)
        for c in sl.DEFAULT_PALETTE:
            if c not in palette and c not in neutral:
                palette.append(c)
        for c in neutral:
            if c not in palette:
                palette.append(c)
    palette = palette[:8]

    if args.fonts:
        fonts = [f.strip() for f in args.fonts.split(",") if f.strip()]
    else:
        fonts = []
        for f in sr.get("fonts", []):
            if f not in fonts:
                fonts.append(f)
        for f in sl.DEFAULT_FONTS:
            if f not in fonts:
                fonts.append(f)

    w, h = 1200, 800
    m = str(args.canvas).lower().split("x")
    if len(m) == 2 and m[0].isdigit() and m[1].isdigit():
        w, h = int(m[0]), int(m[1])

    roles = dict(sl.DEFAULT_ROLES)
    for i, key in enumerate(("primary", "secondary", "accent", "highlight")):
        if i < len(palette):
            roles[key] = palette[i]

    stroke = args.stroke
    ladder = sl.STROKE_LADDER
    stroke = min(ladder, key=lambda x: abs(x - stroke))

    style = {
        "name": "series-style-v1",
        "palette": palette,
        "roles": roles,
        "fonts": fonts,
        "font_family": ", ".join("'%s'" % f if " " in f else f for f in fonts),
        "type_scale": dict(sl.TYPE_SCALE),
        "stroke_ladder": ladder,
        "stroke_default": stroke,
        "glyph_stroke": stroke,
        "node_size": max(18.0, min(64.0, min(w, h) / 14.0)),
        "canvas": {"w": w, "h": h},
        "layout": {"margin": 80, "title_y": 56, "panel_x": 28, "panel_y": 48, "label_dy": 30,
                   "edge_label_size": 10, "default_orientation": "left-to-right"},
        "rules": {
            "same_object_same_glyph": True,
            "same_role_same_color": True,
            "text_as_text": "labels kept as <text> (editable), never outlined",
            "no_raster": "no <image> raster inside SVG unless the case supplies it",
            "palette_only": "all fills/strokes must come from palette/roles",
        },
        "sources": {"colors": sr.get("colors", []), "fonts": sr.get("fonts", []), "raw": sr.get("raw", [])[:10]},
        "color_map": {},
    }
    sl.write_json(args.out, style)

    md = ["# 系列图样式规范（style.json 的可读版）", "",
          "- 画布：%d × %d（viewBox 0 0 %d %d）" % (w, h, w, h),
          "- 字体栈（全系列统一）：%s" % style["font_family"],
          "- 字号阶梯：panel %d / title %d / label %d / small %d" % (
              sl.TYPE_SCALE["panel"], sl.TYPE_SCALE["title"], sl.TYPE_SCALE["label"], sl.TYPE_SCALE["small"]),
          "- 线宽阶梯：%s（默认 %s）" % (ladder, stroke),
          "- 节点大小：s = %s（同一图内所有对象同尺寸）" % style["node_size"], "",
          "## 语义角色 → 颜色", "", "| 角色 | hex | 用途 |", "|---|---|---|",
          "| primary | %s | 主体对象（细胞/粒子/仪器） |" % roles["primary"],
          "| secondary | %s | 次级结构（细胞核/内腔） |" % roles["secondary"],
          "| accent | %s | 强调（载荷/活性/关键标记） |" % roles["accent"],
          "| highlight | %s | 警示/差异 |" % roles["highlight"],
          "| neutral | %s | 中性底（板、管体、膜带） |" % roles["neutral"],
          "| line | %s | 描边、连线 |" % roles["line"],
          "| text | %s | 文字 |" % roles["text"], "",
          "## 规则", ""]
    for k, v in style["rules"].items():
        md.append("- `%s`: %s" % (k, v))
    md += ["", "## 来源", "- 颜色词：%s" % style["sources"]["colors"], "- 字体提示：%s" % style["sources"]["fonts"]]
    open(os.path.splitext(args.out)[0] + ".md", "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("style: palette=%s fonts=%s stroke=%s canvas=%dx%d -> %s" % (palette[:4], fonts[:3], stroke, w, h, args.out))
    sys.exit(0)


if __name__ == "__main__":
    main()
