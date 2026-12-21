#!/usr/bin/env python3
"""svg_out.py — 把恢复出来的数据重绘成完全可编辑的 SVG（纯字符串生成，无 matplotlib 依赖）。

* 文字一律 <text>（可编辑），不含 <image> / base64
* 数据对象：折线 <polyline>、竖棒 <rect>，带 data-series 属性
* 坐标轴范围/刻度/轴名/颜色/图例来自 meta_norm.json（归一后的 meta）
"""
import math


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def fmt_tick(v):
    a = abs(v)
    if a != 0 and (a >= 1e5 or a < 1e-3):
        return ("%.3g" % v).replace("e-0", "e-").replace("e+0", "e+")
    s = ("%.6f" % v).rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def _tx(v, scale):
    return math.log10(v) if scale == "log" else v


def draw(meta, data, path, width=760, height=500, note=""):
    """meta: 归一后的 meta；data: {series_name: [(x, y), ...]}"""
    ML, MR, MT, MB = 82, 30, 34, 80
    xsc = meta["x"].get("scale", "linear")
    ysc = meta["y"].get("scale", "linear")
    xt = sorted(meta["x"].get("ticks") or [])
    yt = sorted(meta["y"].get("ticks") or [])
    if len(xt) < 2 or len(yt) < 2:
        return None
    xmin, xmax = xt[0], xt[-1]
    ymin, ymax = yt[0], yt[-1]
    pw, ph = width - ML - MR, height - MT - MB

    def X(v):
        return ML + (_tx(v, xsc) - _tx(xmin, xsc)) / (_tx(xmax, xsc) - _tx(xmin, xsc)) * pw

    def Y(v):
        return MT + (1 - (_tx(v, ysc) - _tx(ymin, ysc)) / (_tx(ymax, ysc) - _tx(ymin, ysc))) * ph

    o = []
    o.append('<?xml version="1.0" encoding="UTF-8"?>')
    o.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
             'font-family="Arial, Helvetica, \'Microsoft YaHei\', \'Noto Sans CJK SC\', sans-serif">' % (width, height, width, height))
    if meta.get("title"):
        o.append('  <text x="%.1f" y="22" font-size="15" text-anchor="middle" fill="#1a1a1a">%s</text>'
                 % (ML + pw / 2, esc(meta["title"])))
    o.append('  <rect x="%d" y="%d" width="%d" height="%d" fill="#ffffff" stroke="none"/>' % (ML, MT, pw, ph))
    # 坐标轴
    o.append('  <line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333333" stroke-width="1"/>' % (ML, MT + ph, ML + pw, MT + ph))
    o.append('  <line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333333" stroke-width="1"/>' % (ML, MT, ML, MT + ph))
    # x 刻度
    o.append('  <g id="xticks" data-axis="x">')
    for t in xt:
        px = X(t)
        o.append('    <line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>'
                 % (px, MT + ph, px, MT + ph + 5))
        o.append('    <text x="%.1f" y="%.1f" font-size="11" text-anchor="middle" fill="#1a1a1a">%s</text>'
                 % (px, MT + ph + 19, esc(fmt_tick(t))))
    o.append('  </g>')
    # y 刻度
    o.append('  <g id="yticks" data-axis="y">')
    for t in yt:
        py = Y(t)
        o.append('    <line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>'
                 % (ML - 5, py, ML, py))
        o.append('    <text x="%.1f" y="%.1f" font-size="11" text-anchor="end" fill="#1a1a1a">%s</text>'
                 % (ML - 9, py + 4, esc(fmt_tick(t))))
    o.append('  </g>')
    # 轴名
    if meta["x"].get("label"):
        o.append('  <text x="%.1f" y="%d" font-size="13" text-anchor="middle" fill="#1a1a1a">%s</text>'
                 % (ML + pw / 2, height - 22, esc(meta["x"]["label"])))
    if meta["y"].get("label"):
        o.append('  <text x="18" y="%.1f" font-size="13" text-anchor="middle" fill="#1a1a1a" '
                 'transform="rotate(-90 18 %.1f)">%s</text>' % (MT + ph / 2, MT + ph / 2, esc(meta["y"]["label"])))

    # 数据对象
    colors = {s["name"]: (s.get("color") or "#1f77b4") for s in meta["series"]}
    types = {s["name"]: (s.get("type") or "line") for s in meta["series"]}
    order = [s["name"] for s in meta["series"] if s["name"] in data] + [n for n in data if n not in colors]

    def clip_pts(pts):
        out = []
        for xv, yv in pts:
            if xsc == "log" and xv <= 0:
                continue
            if ysc == "log" and yv <= 0:
                continue
            out.append((min(max(X(xv), ML), ML + pw), min(max(Y(yv), MT), MT + ph)))
        return out

    bar_names = [n for n in order if types.get(n) == "bar"]
    if bar_names:
        all_x = sorted({p[0] for n in bar_names for p in data[n]})
        if len(all_x) >= 2:
            step = min(b - a for a, b in zip(all_x, all_x[1:]))
        elif len(all_x) == 1:
            step = 1.0
        else:
            step = 1.0
        k = max(1, len(bar_names))
        bw = 0.72 * abs(X(step) - X(0)) / k if xsc != "log" else 0.6 * pw / max(1, len(all_x)) / k
        bw = max(2.0, min(bw, 60.0))
        base = Y(ymin)
        for i, n in enumerate(bar_names):
            o.append('  <g data-series="%s" data-kind="bar" fill="%s">' % (esc(n), esc(colors.get(n, "#1f77b4"))))
            for xv, yv in data[n]:
                cx = X(xv) - (k - 1) * bw / 2 + i * bw
                top = Y(yv)
                o.append('    <rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="%s" stroke="none"/>'
                         % (cx, top, bw, max(0.5, base - top), esc(colors.get(n, "#1f77b4"))))
            o.append('  </g>')
    for n in order:
        if types.get(n) == "bar":
            continue
        pts = clip_pts(data[n])
        if len(pts) < 2:
            continue
        d = " ".join("%.1f,%.1f" % p for p in pts)
        o.append('  <g data-series="%s" data-kind="line">' % esc(n))
        o.append('    <polyline points="%s" fill="none" stroke="%s" stroke-width="2" '
                 'stroke-linejoin="round" stroke-linecap="round"/>' % (d, esc(colors.get(n, "#1f77b4"))))
        o.append('  </g>')
    # 图例
    lx, ly = ML + pw - 150, MT + 8
    lh = 18 * len(order) + 10
    o.append('  <g id="legend">')
    o.append('    <rect x="%d" y="%d" width="142" height="%d" fill="#ffffff" fill-opacity="0.85" stroke="#bbbbbb" stroke-width="1"/>'
             % (lx, ly, lh))
    for i, n in enumerate(order):
        yy = ly + 16 + i * 18
        if types.get(n) == "bar":
            o.append('    <rect x="%d" y="%d" width="14" height="9" fill="%s"/>' % (lx + 8, yy - 8, esc(colors.get(n, "#1f77b4"))))
        else:
            o.append('    <line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="2.5"/>'
                     % (lx + 8, yy - 4, lx + 24, yy - 4, esc(colors.get(n, "#1f77b4"))))
        o.append('    <text x="%d" y="%d" font-size="11" fill="#1a1a1a">%s</text>' % (lx + 30, yy, esc(n)))
    o.append('  </g>')
    if note:
        o.append('  <text x="%d" y="%d" font-size="9" fill="#6b6b6b">%s</text>' % (ML, height - 6, esc(note)))
    o.append('</svg>')
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(o) + "\n")
    return path
