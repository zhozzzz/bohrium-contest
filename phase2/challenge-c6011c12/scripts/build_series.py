#!/usr/bin/env python3
"""build_series.py — 按 figures_spec.json + style.json 生成/改造整套系列图（SVG 可编辑 + PNG 预览）。

用法:
  python scripts/build_series.py --spec work/figures_spec.json --style out/style.json --out out \
      [--brief work/case_brief.json] [--no-png]

两种模式（每张图在 spec 里用 mode 指定；缺省：有 input_svg → restyle，否则 author）:
  restyle  已有 SVG 图稿 → 统一风格：字体换 style.font_family、字号吸附 type_scale、线宽吸附 stroke_ladder、
           颜色经持久 color_map（原色 → 调色板 token，跨图同色同映射）改色；文本内容一字不动（可编辑、不转曲）
  author   新增/替换图稿 → 用 glyphs.py 的对象画法库作图：同一对象同一 glyph（data-object / data-glyph），
           统一配色角色、统一字号/线宽、统一布局（left-to-right / right-to-left / top-to-bottom / bottom-to-top / ring）

输出:
  out/figures/<id>.svg   可编辑矢量（<text> 保留文本；无 <image> 栅格）
  out/figures/<id>.png   预览（Pillow 子集栅格化；失败时 png_ok=false 并写 note，不中断）
  out/series_build.json  每张图的模式、节点数、标签、改动计数、png 状态
  out/asset_map.json     素材→对象→glyph→出现在哪些图（可复用的素材对应关系）
"""
import argparse
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glyphs  # noqa: E402
import serieslib as sl  # noqa: E402
import svg_preview  # noqa: E402

ET.register_namespace("", sl.SVG_NS)
SNAP_FS = [10, 12, 16, 22]
EDGE_TYPES = {"arrow": "arrow", "激活": "arrow", "activation": "arrow", "促进": "arrow", "inhibit": "inhibit",
              "inhibition": "inhibit", "抑制": "inhibit", "block": "inhibit", "dashed": "dashed", "虚线": "dashed"}


# ---------------- restyle ----------------
def restyle_svg(src_path, fig_id, style, color_map):
    tree = ET.parse(src_path)
    root = tree.getroot()
    palette = style["palette"]
    font_family = style["font_family"]
    ladder = style["stroke_ladder"]
    counts = {"colors_mapped": 0, "font_fixed": 0, "font_size_snapped": 0, "stroke_snapped": 0}
    used = set(palette)

    roles = style["roles"]

    def token_for(c):
        if c in used:
            return c
        lum = sl.rel_luminance(c)
        r, g, b = sl.hex_to_rgb(c)
        sat = max(r, g, b) - min(r, g, b)
        if lum > 0.92:
            return roles.get("bg", "#FFFFFF")
        if lum < 0.05:
            return roles.get("text", "#1A1A1A")
        if sat < 20:  # 无彩色 → 中性角色色（不占彩色槽位）
            return roles["line"] if lum < 0.3 else roles["neutral"]
        if c in color_map:
            return color_map[c]
        used_tokens = set(color_map.values())
        cands = [p for p in palette if p not in used_tokens] or palette
        tok = min(cands, key=lambda p: sl.color_distance(c, p))
        color_map[c] = tok
        return tok

    for el in root.iter():
        tag = sl.svg_local(el.tag)
        for attr in ("fill", "stroke", "color", "stop-color", "flood-color"):
            v = el.get(attr)
            if v is None:
                continue
            c = sl.parse_color(v)
            if c is None:
                continue
            tok = token_for(c)
            if tok != v:
                el.set(attr, tok)
                counts["colors_mapped"] += 1
        sw = el.get("stroke-width")
        if sw is not None:
            try:
                val = float(str(sw).replace("px", ""))
                snapped = min(ladder, key=lambda x: abs(x - val))
                if abs(snapped - val) > 1e-9:
                    el.set("stroke-width", ("%g" % snapped))
                    counts["stroke_snapped"] += 1
            except ValueError:
                pass
        if tag in ("text", "tspan"):
            fam = el.get("font-family")
            el.set("font-family", font_family)
            if fam and fam != font_family:
                counts["font_fixed"] += 1
            fs = el.get("font-size")
            if fs is not None:
                try:
                    val = float(str(fs).replace("px", ""))
                    snapped = min(SNAP_FS, key=lambda x: abs(x - val))
                    if abs(snapped - val) > 1e-9:
                        el.set("font-size", "%g" % snapped)
                        counts["font_size_snapped"] += 1
                except ValueError:
                    pass
        if tag == "image":
            counts["raster_images"] = counts.get("raster_images", 0) + 1
    root.set("data-figure", fig_id)
    root.set("data-style", style.get("name", "series-style-v1"))
    root.set("font-family", font_family)
    text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    labels = [("".join(t.itertext()) or "").strip() for t in root.iter()
              if sl.svg_local(t.tag) in ("text", "tspan") and ("".join(t.itertext()) or "").strip()]
    return text, counts, labels


# ---------------- author ----------------
def _layout(nodes, w, h, orientation, margin, s):
    n = len(nodes)
    x0, x1 = margin + 60, w - margin
    y0, y1 = 190, h - margin - 20
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    o = (orientation or "left-to-right").lower()
    pos = []
    if n == 0:
        return pos
    if o in ("ring", "circular", "circle", "环形"):
        rx, ry = (x1 - x0) / 2.0 * 0.8, (y1 - y0) / 2.0 * 0.8
        for i in range(n):
            a = -math.pi / 2 + 2 * math.pi * i / n
            pos.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    elif o in ("top-to-bottom", "ttb", "vertical", "从上到下", "纵向"):
        cols = 1 if n <= 5 else math.ceil(n / 5.0)
        rows = math.ceil(n / cols)
        for i in range(n):
            col = i // rows
            row = i % rows
            pos.append((x0 + (x1 - x0) * (col + 0.5) / cols, y0 + (y1 - y0) * (row + 0.5) / max(1, rows)))
    elif o in ("bottom-to-top", "btt", "从下到上"):
        cols = 1 if n <= 5 else math.ceil(n / 5.0)
        rows = math.ceil(n / cols)
        for i in range(n):
            col = i // rows
            row = i % rows
            pos.append((x0 + (x1 - x0) * (col + 0.5) / cols, y1 - (y1 - y0) * (row + 0.5) / max(1, rows)))
    else:
        rows = 1 if n <= 5 else math.ceil(n / 5.0)
        cols = math.ceil(n / rows)
        for i in range(n):
            row = i // cols
            col = i % cols
            x = x0 + (x1 - x0) * (col + 0.5) / cols
            if o in ("right-to-left", "rtl", "从右到左"):
                x = x1 - (x - x0)
            pos.append((x, y0 + (y1 - y0) * (row + 0.5) / max(1, rows)))
    return pos


def author_svg(fig, style):
    w = float((fig.get("canvas") or [style["canvas"]["w"], style["canvas"]["h"]])[0])
    h = float((fig.get("canvas") or [style["canvas"]["w"], style["canvas"]["h"]])[1])
    roles = style["roles"]
    ts = style["type_scale"]
    lay = style["layout"]
    nodes = fig.get("nodes") or []
    edges = fig.get("edges") or []
    orientation = fig.get("orientation") or lay.get("default_orientation", "left-to-right")
    s = float(fig.get("node_size") or style["node_size"])

    # 节点坐标：给了 x/y 就用；否则按 orientation 自动布局
    pos = {}
    auto = [nd for nd in nodes if nd.get("x") is None or nd.get("y") is None]
    if auto or not nodes:
        laid = _layout(nodes, w, h, orientation, lay["margin"], s)
        for nd, (x, y) in zip(nodes, laid):
            pos[nd.get("id") or id(nd)] = (float(nd.get("x", x)), float(nd.get("y", y)))
    else:
        for nd in nodes:
            pos[nd.get("id") or id(nd)] = (float(nd["x"]), float(nd["y"]))
    # 间距过密时缩小节点尺寸
    pts = list(pos.values())
    if len(pts) >= 2:
        mind = min(math.hypot(a[0] - b[0], a[1] - b[1]) for i, a in enumerate(pts) for b in pts[i + 1:])
        s = max(14.0, min(s, mind / 3.2))

    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.0f %.0f" width="%.0f" height="%.0f" '
               'font-family="%s" data-figure="%s" data-style="%s" data-orientation="%s" data-node-count="%d">'
               % (w, h, w, h, sl.esc(style["font_family"]), sl.esc(fig.get("id", "F")),
                  sl.esc(style.get("name", "series-style-v1")), sl.esc(orientation), len(nodes)))
    out.append('<rect x="0" y="0" width="%.0f" height="%.0f" fill="%s"/>' % (w, h, roles["bg"]))
    panel = fig.get("panel") or fig.get("id") or "1"
    out.append('<text x="%d" y="%d" font-size="%d" font-weight="bold" fill="%s" text-anchor="start">%s</text>'
               % (lay["panel_x"], lay["panel_y"], ts["panel"], roles["text"], sl.esc(str(panel)[-2:])))
    if fig.get("title"):
        out.append('<text x="%.0f" y="%d" font-size="%d" fill="%s" text-anchor="middle">%s</text>'
                   % (w / 2.0, lay["title_y"], ts["title"], roles["text"], sl.esc(fig["title"])))

    # 边
    by_id = {nd.get("id"): nd for nd in nodes}
    for e in edges:
        a, b = pos.get(e.get("from")), pos.get(e.get("to"))
        if not a or not b:
            continue
        etype = EDGE_TYPES.get(str(e.get("type", "arrow")).lower(), "arrow")
        dx, dy = b[0] - a[0], b[1] - a[1]
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        sx, sy = a[0] + ux * s * 1.02, a[1] + uy * s * 1.02
        ex, ey = b[0] - ux * s * 1.02, b[1] - uy * s * 1.02
        dash = ' stroke-dasharray="7 5"' if etype == "dashed" else ""
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%g"%s/>'
                   % (sx, sy, ex, ey, roles["line"], style["stroke_default"], dash))
        if etype == "arrow":
            L, W = 16.0, 7.5
            out.append('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>'
                       % (ex, ey, ex - L * ux + W * uy, ey - L * uy - W * ux, ex - L * ux - W * uy, ey - L * uy + W * ux,
                          roles["line"]))
        elif etype == "inhibit":
            bx, by = ex - ux * 6, ey - uy * 6
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%g"/>'
                       % (bx - uy * 10, by + ux * 10, bx + uy * 10, by - ux * 10, roles["line"], style["stroke_default"] * 1.5))
        if e.get("label"):
            out.append('<text x="%.1f" y="%.1f" font-size="%d" fill="%s" text-anchor="middle">%s</text>'
                       % ((sx + ex) / 2.0, (sy + ey) / 2.0 - 8, ts["small"], roles["text"], sl.esc(e["label"])))

    # 节点 + 标签
    for nd in nodes:
        key = nd.get("id") or id(nd)
        cx, cy = pos[key]
        obj = nd.get("object") or nd.get("label") or "unknown"
        out.append(glyphs.glyph_markup(obj, cx, cy, s, roles, style["glyph_stroke"]))
        lbl = nd.get("label")
        if lbl:
            out.append('<text x="%.1f" y="%.1f" font-size="%d" fill="%s" text-anchor="middle">%s</text>'
                       % (cx, cy + s + lay["label_dy"], ts["label"], roles["text"], sl.esc(lbl)))
    out.append("</svg>")
    labels = [nd.get("label") for nd in nodes if nd.get("label")]
    return "\n".join(out) + "\n", len(nodes), labels


# ---------------- 素材对应关系 ----------------
def build_asset_map(assets, fig_meta):
    objs = {}
    for fm in fig_meta:
        for u in fm.get("objects", []):
            objs.setdefault(u["object"], {"glyph": u["glyph"], "figures": [], "nodes": []})
            if fm["id"] not in objs[u["object"]]["figures"]:
                objs[u["object"]]["figures"].append(fm["id"])
            objs[u["object"]]["nodes"].append({"figure": fm["id"], "node": u.get("node"), "label": u.get("label")})
    out = {"objects": objs, "assets": [], "unmapped_assets": []}
    for a in assets or []:
        canon = glyphs.canonical_object(a.get("object") or a.get("name") or a.get("id"))
        used = objs.get(canon, {}).get("figures", [])
        rec = {"id": a.get("id"), "name": a.get("name"), "object": a.get("object"), "glyph": canon,
               "path": a.get("path"), "used_in_figures": used, "count": a.get("count"),
               "mapped": bool(used)}
        out["assets"].append(rec)
        if not used:
            out["unmapped_assets"].append(a.get("id"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--style", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--brief", default="")
    ap.add_argument("--no-png", action="store_true")
    args = ap.parse_args()

    spec = sl.read_json(args.spec)
    style = sl.read_json(args.style)
    brief = sl.read_json(args.brief) if args.brief and os.path.exists(args.brief) else {}
    color_map = style.get("color_map") or {}
    fig_dir = os.path.join(args.out, "figures")
    os.makedirs(fig_dir, exist_ok=True)
    meta_all = []

    for fig in spec.get("figures", []):
        fid = str(fig.get("id") or "F%d" % (len(meta_all) + 1))
        input_svg = fig.get("input_svg") or fig.get("svg")
        mode = fig.get("mode") or ("restyle" if input_svg and os.path.exists(input_svg) else "author")
        meta = {"id": fid, "mode": mode, "title": fig.get("title", ""), "png_ok": None, "png_note": ""}
        svg_path = os.path.join(fig_dir, "%s.svg" % fid)
        png_path = os.path.join(fig_dir, "%s.png" % fid)
        if mode == "restyle" and input_svg and os.path.exists(input_svg):
            svg_text, counts, labels = restyle_svg(input_svg, fid, style, color_map)
            open(svg_path, "w", encoding="utf-8").write(svg_text)
            meta["changes"] = counts
            meta["text_labels"] = labels
            meta["objects"] = []
            meta["n_nodes"] = fig.get("node_count")
            meta["input_svg"] = os.path.abspath(input_svg)
        else:
            svg_text, n_nodes, labels = author_svg(fig, style)
            open(svg_path, "w", encoding="utf-8").write(svg_text)
            meta["changes"] = {"authored": True}
            meta["text_labels"] = labels
            meta["n_nodes"] = n_nodes
            meta["objects"] = [{"node": nd.get("id"), "object": glyphs.canonical_object(nd.get("object") or nd.get("label")),
                                "glyph": "%s@%d" % (glyphs.canonical_object(nd.get("object") or nd.get("label")),
                                                    int(round(float(fig.get("node_size") or style["node_size"])))),
                                "label": nd.get("label")}
                               for nd in (fig.get("nodes") or [])]
        meta["orientation"] = fig.get("orientation") or (style["layout"].get("default_orientation") if mode == "author" else None)
        meta["required_labels"] = fig.get("required_labels") or []
        meta["node_count_spec"] = fig.get("node_count")
        meta["svg"] = os.path.abspath(svg_path)
        if not args.no_png:
            ok, note = svg_preview.render_svg_to_png(svg_path, png_path, width=int(fig.get("preview_width") or 0) or None)
            meta["png_ok"] = ok
            meta["png_note"] = note
            if ok:
                meta["png"] = os.path.abspath(png_path)
        meta_all.append(meta)

    style["color_map"] = color_map
    sl.write_json(args.style, style)
    sl.write_json(os.path.join(args.out, "series_build.json"), {"figures": meta_all, "style": os.path.abspath(args.style)})
    amap = build_asset_map(brief.get("assets", []), meta_all)
    sl.write_json(os.path.join(args.out, "asset_map.json"), amap)

    print("build_series: figures=%d modes=%s png_ok=%d/%d -> %s"
          % (len(meta_all), sorted({m["mode"] for m in meta_all}),
             sum(1 for m in meta_all if m.get("png_ok")), len(meta_all), fig_dir))
    for m in meta_all:
        print("  %-6s mode=%-8s nodes=%s labels=%d png=%s" % (m["id"], m["mode"], m.get("n_nodes"),
                                                              len(m.get("text_labels") or []), m.get("png_ok")))
    sys.exit(0)


if __name__ == "__main__":
    main()
