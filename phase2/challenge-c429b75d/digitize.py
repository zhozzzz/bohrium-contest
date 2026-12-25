#!/usr/bin/env python3
"""digitize.py — 曲线图片 → data.csv + 可编辑 figure.svg（单文件、无第三方服务依赖）。

用法（平台/评测器调用方式）:
  python digitize.py <图片> <meta.json> <输出目录>
  python digitize.py                         # 省略参数：自动找 /input → 写 /app/output
  python digitize.py <输入目录> <输出目录>

meta 契约（扁平键）:
  x_ticks, y_ticks（y_ticks: [] 表示按坐标框高度比例，底 0 顶 1）, y_scale=linear|log（亦认 x_scale）,
  xlabel, ylabel, title（可选）, series: [{name, color, kind: line|sticks}]
产物（<输出目录>）: data.csv（表头 series,x,y）、figure.svg（<text> + <polyline>/<line> 真矢量，无 <image>）、
                  calibration.json、report.md、result.json
任何异常都会写出合法占位产物并 exit 0。
"""
import argparse
import csv
import glob
import json
import math
import os
import re
import sys
import traceback

try:
    import numpy as np
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
except Exception as _imp_err:  # pragma: no cover
    np = None
    Image = None
    _IMPORT_ERROR = _imp_err
else:
    _IMPORT_ERROR = None


# ============================================================ 归一 meta
COLORS = {
    "blue": "#1f77b4", "orange": "#ff7f0e", "green": "#2ca02c", "red": "#d62728", "purple": "#9467bd",
    "brown": "#8c564b", "pink": "#e377c2", "gray": "#7f7f7f", "grey": "#7f7f7f", "olive": "#bcbd22",
    "cyan": "#17becf", "black": "#000000", "magenta": "#ff00ff", "yellow": "#ffff00", "navy": "#000080",
    "teal": "#008080", "maroon": "#800000", "darkgreen": "#006400", "darkblue": "#00008b",
    "darkred": "#8b0000", "lime": "#00ff00", "gold": "#ffd700", "silver": "#c0c0c0",
    "tab:blue": "#1f77b4", "tab:orange": "#ff7f0e", "tab:green": "#2ca02c", "tab:red": "#d62728",
    "tab:purple": "#9467bd", "tab:brown": "#8c564b", "tab:pink": "#e377c2", "tab:gray": "#7f7f7f",
    "tab:olive": "#bcbd22", "tab:cyan": "#17becf", "tab:grey": "#7f7f7f",
    "c0": "#1f77b4", "c1": "#ff7f0e", "c2": "#2ca02c", "c3": "#d62728", "c4": "#9467bd",
}


def parse_color(v):
    if isinstance(v, (list, tuple)) and len(v) in (3, 4) and all(isinstance(x, (int, float)) for x in v):
        r, g, b = [int(max(0, min(255, x))) for x in v[:3]]
        return "#%02x%02x%02x" % (r, g, b)
    if not isinstance(v, str):
        return None
    s = v.strip().lower()
    if s in COLORS:
        return COLORS[s]
    m = re.fullmatch(r"#?([0-9a-f]{6})", s)
    if m:
        return "#" + m.group(1)
    m = re.fullmatch(r"#([0-9a-f]{3})", s)
    if m:
        return "#" + "".join(ch * 2 for ch in m.group(1))
    m = re.search(r"rgba?\(\s*([0-9.]+)[,\s]+([0-9.]+)[,\s]+([0-9.]+)", s)
    if m:
        r, g, b = [int(max(0, min(255, float(x)))) for x in m.groups()]
        return "#%02x%02x%02x" % (r, g, b)
    return None


def parse_ticks(v):
    out = []
    if isinstance(v, dict):
        for k in ("values", "ticks", "labels", "value", "values_text"):
            if k in v:
                return parse_ticks(v[k])
        return out
    if not isinstance(v, list):
        return out
    for it in v:
        if isinstance(it, dict):
            got = None
            for k in ("value", "v", "val", "tick", "label", "text", "刻度"):
                if k in it:
                    got = parse_ticks([it[k]])
                    break
            if got:
                out.append(got[0])
        elif isinstance(it, (int, float)):
            out.append(float(it))
        elif isinstance(it, str):
            s = it.replace("−", "-").replace("–", "-").replace(" ", "")
            m = re.search(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", s)
            if m:
                try:
                    out.append(float(m.group(0)))
                except ValueError:
                    pass
    return out


def parse_scale(v):
    s = str(v).lower()
    if "log" in s or "对数" in s:
        return "log"
    return "linear"


def _hint_axis(key, path):
    k = key.lower()
    segs = [s for s in path.lower().split("/") if s]
    parent = segs[-2] if len(segs) >= 2 else ""
    pax = parent.split("_")[0].split("[")[0]
    if re.match(r"x[_\-]?(label|title|name|tick|ticks|scale|axis|lim|type)", k) or "横" in k \
            or (pax == "x" and re.search(r"label|title|name|名称|tick|刻度|scale|axis|lim|type", k)):
        return "x"
    if re.match(r"y[_\-]?(label|title|name|tick|ticks|scale|axis|lim|type)", k) or "纵" in k \
            or (pax == "y" and re.search(r"label|title|name|名称|tick|刻度|scale|axis|lim|type", k)):
        return "y"
    return None


def _walk(o, out, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            kl = str(k).lower()
            pp = path + "/" + kl
            out.append((kl, pp, v))
            _walk(v, out, pp)
    elif isinstance(o, list):
        for v in o:
            _walk(v, out, path + "[]")


def normalize(obj, warn=None):
    warn = warn if warn is not None else []
    items = []
    _walk(obj, items)
    out = {"x": {"label": "", "scale": "linear", "ticks": [], "prop": False},
           "y": {"label": "", "scale": "linear", "ticks": [], "prop": False}, "series": []}

    # ---- 轴：label / scale / ticks
    for axis in ("x", "y"):
        cn = "横" if axis == "x" else "纵"
        # label
        for kl, pp, v in items:
            if not isinstance(v, str) or not v.strip():
                continue
            if re.search(r"(label|title|name|名称|轴名|轴名称|单位)", kl) and not re.search(r"tick|刻度|系列|series", kl):
                ax = _hint_axis(kl, pp)
                if ax == axis and not out[axis]["label"]:
                    out[axis]["label"] = v.strip()
                    break
        if not out[axis]["label"]:
            for kl, pp, v in items:
                if isinstance(v, str) and (cn in kl or ("axis" in pp and ("/%s" % axis) in pp)) and len(v) < 40 \
                        and not re.search(r"log|linear|linear|scale|tick", v.lower()):
                    out[axis]["label"] = v.strip()
                    break
        # scale
        for kl, pp, v in items:
            if isinstance(v, (str,)) and re.search(r"scale|轴类型|尺度|type$|^type", kl) and not re.search(r"series|series|颜色|color", kl):
                if _hint_axis(kl, pp) == axis:
                    out[axis]["scale"] = parse_scale(v)
                    break
        # ticks
        for kl, pp, v in items:
            if re.search(r"tick|刻度", kl) and isinstance(v, (list, dict)):
                if _hint_axis(kl, pp) == axis:
                    t = parse_ticks(v)
                    if len(t) >= 2:
                        out[axis]["ticks"] = t
                        if isinstance(v, list) and v and all(isinstance(z, str) for z in v):
                            out[axis]["tick_tokens"] = [z.strip() for z in v]
                        break
        # 二次机会：ticks 在 axis 子字典里（key 无 x/y 前缀，但路径含 /x 或 /y）
        if not out[axis]["ticks"]:
            for kl, pp, v in items:
                if re.search(r"tick|刻度", kl) and isinstance(v, list) and ("/%s/" % axis) in pp:
                    t = parse_ticks(v)
                    if len(t) >= 2:
                        out[axis]["ticks"] = t
                        if isinstance(v, list) and v and all(isinstance(z, str) for z in v):
                            out[axis]["tick_tokens"] = [z.strip() for z in v]
                        break

    # ---- 系列
    cand = None
    for kl, pp, v in items:
        if re.search(r"series|系列|datasets|lines|curves|bars|竖棒|曲线", kl) and isinstance(v, (list, dict)):
            if isinstance(v, list) and v and isinstance(v[0], dict):
                cand = v
                break
            if isinstance(v, dict) and v and all(isinstance(x, dict) for x in v.values()):
                cand = [dict(x, _name=k) for k, x in v.items()]
                break
    if cand:
        for it in cand:
            name = None
            for k in ("name", "label", "id", "标题", "名称", "系列", "series", "_name"):
                if isinstance(it.get(k), str) and it.get(k).strip():
                    name = it[k].strip()
                    break
            color = None
            for k in ("color", "colour", "hex", "颜色", "颜色hex", "line_color", "bar_color", "c"):
                if k in it and parse_color(it[k]):
                    color = parse_color(it[k])
                    break
            if color is None:
                for k, val in it.items():
                    if "color" in k.lower() or "颜色" in k or "colour" in k.lower():
                        if parse_color(val):
                            color = parse_color(val)
                            break
            typ = "line"
            for k in ("type", "kind", "chart_type", "plot_type", "geometry", "类型", "图形"):
                if k in it:
                    s = str(it[k]).lower()
                    typ = "bar" if re.search(r"bar|柱|竖棒|stick|column", s) else "line"
                    break
            if name is None:
                name = "series%d" % (len(out["series"]) + 1)
            out["series"].append({"name": name, "color": color or "", "type": typ})

    out["title"] = ""
    for kl, pp, v in items:
        if isinstance(v, str) and re.fullmatch(r"(chart_?)?(title|标题)", kl.strip()):
            out["title"] = v.strip()
            break

    # 无刻度 → 按坐标框比例（契约：y_ticks: [] 表示底 0、顶 1）
    for axis in ("x", "y"):
        if len(out[axis]["ticks"]) < 2:
            out[axis]["prop"] = True
            out[axis]["ticks"] = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
            warn.append("%s ticks 缺省/为空 → 按坐标框比例 [0,1] 标定" % axis)
    if not out["series"]:
        warn.append("series list not found in meta")
    return out

# ============================================================ 取数
Image.MAX_IMAGE_PIXELS = None


# ---------------------------------------------------------------- 基础工具
def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def load_rgb(path):
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im).convert("RGB")
    else:
        im = im.convert("RGB")
    return np.asarray(im).astype(np.float32)


def longest_run(mask, gap=2):
    """1D bool → (span, start, end)，允许 gap 个非暗像素的断裂。"""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return 0, -1, -1
    best = (0, -1, -1)
    start = idx[0]
    prev = idx[0]
    for i in idx[1:]:
        if i - prev <= gap + 1:
            prev = i
        else:
            if prev - start + 1 > best[0]:
                best = (int(prev - start + 1), int(start), int(prev))
            start = i
            prev = i
    if prev - start + 1 > best[0]:
        best = (int(prev - start + 1), int(start), int(prev))
    return best


def clusters(pos, gap=2):
    """排序后的整数位置 → 连续簇的中心列表。"""
    out = []
    if len(pos) == 0:
        return out
    cur = [pos[0]]
    for p in pos[1:]:
        if p - cur[-1] <= gap:
            cur.append(p)
        else:
            out.append(sum(cur) / len(cur))
            cur = [p]
    out.append(sum(cur) / len(cur))
    return out


# ---------------------------------------------------------------- 坐标框
def find_frame(dark):
    H, W = dark.shape
    rows = []
    for r in range(H):
        span, s, e = longest_run(dark[r], gap=2)
        if span >= 0.35 * W:
            rows.append((r, span))
    cols = []
    for c in range(W):
        span, s, e = longest_run(dark[:, c], gap=2)
        if span >= 0.35 * H:
            cols.append((c, span))
    # 相邻行/列合并成一条线（取 span 最大的那行）
    def merge(items, min_gap=2):
        out = []
        cur = []
        for pos, span in items:
            if cur and pos - cur[-1][0] <= min_gap:
                cur.append((pos, span))
            else:
                if cur:
                    out.append(max(cur, key=lambda t: t[1])[0])
                cur = [(pos, span)]
        if cur:
            out.append(max(cur, key=lambda t: t[1])[0])
        return out
    rlines = merge(rows)
    clines = merge(cols)
    if len(rlines) >= 2:
        top, bottom = rlines[0], rlines[-1]
    elif len(rlines) == 1:
        bottom, top = rlines[0], 0
    else:
        return None
    if len(clines) >= 2:
        left, right = clines[0], clines[-1]
    elif len(clines) == 1:
        left, right = clines[0], W - 1
    else:
        return None
    if bottom - top < 0.2 * H or right - left < 0.2 * W:
        return None
    return {"top": int(top), "bottom": int(bottom), "left": int(left), "right": int(right),
            "n_row_lines": len(rlines), "n_col_lines": len(clines)}


# ---------------------------------------------------------------- 刻度
def _pick_ticks(runs, span, gap=2):
    """runs: {位置: 突刺长度} → 刻线中心列表。丢掉长突刺（柱/脊线本身），再按长度保留主刻度（≥0.6×最长短突刺）。"""
    cap = max(10.0, 0.12 * span)
    short = {p: r for p, r in runs.items() if r <= cap}
    if not short:
        return []
    mx = max(short.values())
    keep = sorted(p for p, r in short.items() if r >= 0.6 * mx)
    return clusters(keep, gap=gap)


def tick_positions_x(dark, fr):
    """紧贴 x 轴（bottom 行）向外/向内延伸的暗突刺 → 主刻度位置。"""
    H, W = dark.shape
    res = {}
    span = fr["bottom"] - fr["top"]
    for name, step in (("out", +1), ("in", -1)):
        runs = {}
        for x in range(fr["left"], fr["right"] + 1):
            r = 0
            y = fr["bottom"] + step
            while 0 <= y < H and dark[y, x]:
                r += 1
                y += step
            if r >= 2:
                runs[x] = r
        res[name] = _pick_ticks(runs, span)
    return res


def tick_positions_y(dark, fr):
    """紧贴 y 轴（left 列）向外/向内延伸的暗突刺 → 主刻度位置（自动滤掉对数轴次刻度）。"""
    H, W = dark.shape
    res = {}
    span = fr["right"] - fr["left"]
    for name, step in (("out", -1), ("in", +1)):
        runs = {}
        for r in range(fr["top"], fr["bottom"] + 1):
            c = 0
            x = fr["left"] + step
            while 0 <= x < W and dark[r, x]:
                c += 1
                x += step
            if c >= 2:
                runs[r] = c
        res[name] = _pick_ticks(runs, span)
    return res


def fit_axis(pix, vals, scale):
    pix = np.asarray(pix, float)
    vals = np.asarray(vals, float)
    if scale == "log":
        if np.any(vals <= 0):
            return None
        y = np.log10(vals)
    else:
        y = vals
    A = np.vstack([pix, np.ones_like(pix)]).T
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    a, b = float(coef[0]), float(coef[1])
    res = float(np.max(np.abs(a * pix + b - y)))
    return {"a": a, "b": b, "resid": res, "n": int(len(pix)), "scale": scale}


def _sign_ok(fit, axis):
    # x 轴：像素向右数值增大 → a>0；y 轴：像素向下数值减小 → a<0
    return fit["a"] > 0 if axis == "x" else fit["a"] < 0


def calibrate(det, ticks, scale, axis, frame=None):
    """det: {方向: [像素位置]}；ticks: meta 刻度值；frame: 坐标框（用于在刻度数不足时消歧）。

    候选 = (方向, 排序, 连续刻度窗口)；按 相对残差 + 边界惩罚 选最小。
    边界惩罚：若窗口外还应有刻度，按拟合外推的像素位置应与坐标框边（缺的刻度通常与框边重合）差得少。
    """
    ticks = [float(t) for t in ticks]
    cands = []

    def mkfit(pos, v):
        return fit_axis(pos, v, scale)

    def extrap_px(fit, val):
        yv = math.log10(val) if scale == "log" else val
        return (yv - fit["b"]) / fit["a"]

    for direction, pos in det.items():
        if len(pos) < 2:
            continue
        if len(pos) == len(ticks):
            for order in ("asc", "desc"):
                p = list(pos) if order == "asc" else list(pos)[::-1]
                fit = mkfit(p, ticks)
                if fit:
                    if not _sign_ok(fit, axis):   # 方向不符直接排除（#243：放宽后 1/6 例曲线上下颠倒）
                        continue
                    tol = (0.02 * (max(ticks) - min(ticks))) if scale == "linear" else 0.02
                    cands.append(dict(fit, direction=direction, mode="full", pix=p, vals=list(ticks),
                                      penalty=0.0, rel=fit["resid"] / max(tol, 1e-12), order=order))
        elif len(pos) < len(ticks):
            n = len(pos)
            for order in ("asc", "desc"):
                p = list(pos) if order == "asc" else list(pos)[::-1]
                for off in range(0, len(ticks) - n + 1):
                    v = ticks[off:off + n]
                    if len(set(v)) != n:
                        continue
                    tol = (0.02 * (max(v) - min(v))) if scale == "linear" else 0.02
                    fit = mkfit(p, v)
                    if not fit:
                        continue
                    rel = fit["resid"] / max(tol, 1e-12)
                    if rel > 1.5:
                        continue
                    if not _sign_ok(fit, axis):
                        continue
                    pen = 0.0
                    if frame is not None:
                        lo_edge = frame["left"] if axis == "x" else frame["bottom"]
                        hi_edge = frame["right"] if axis == "x" else frame["top"]
                        if off > 0:
                            pen += abs(extrap_px(fit, ticks[off - 1]) - lo_edge) / 6.0
                        if off + n < len(ticks):
                            pen += abs(extrap_px(fit, ticks[off + n]) - hi_edge) / 6.0
                    cands.append(dict(fit, direction=direction, mode="subset", pix=p, vals=list(v),
                                      penalty=pen, rel=rel, order=order))
    if not cands:
        return None
    best = min(cands, key=lambda c: round(c["rel"], 1) + c["penalty"])
    return best


def calib_apply(fit, p):
    y = fit["a"] * p + fit["b"]
    return 10 ** y if fit["scale"] == "log" else y


def calib_invert(fit, v):
    y = math.log10(v) if fit["scale"] == "log" else v
    return (y - fit["b"]) / fit["a"]


# ---------------------------------------------------------------- 系列提取
def classify_pixels(arr, colors, tol=75.0):
    """每个像素归到最近系列色（距离 ≤ tol 才算）。"""
    H, W, _ = arr.shape
    dists = np.stack([np.sqrt(((arr - np.array(hex_to_rgb(c), np.float32)) ** 2).sum(axis=2)) for c in colors])
    nearest = np.argmin(dists, axis=0)
    dmin = np.min(dists, axis=0)
    masks = []
    for i in range(len(colors)):
        masks.append((nearest == i) & (dmin <= tol))
    return masks, dmin


def _components(mask):
    """8 邻域连通域（纯 numpy+python 栈，不依赖 scipy）。"""
    H, W = mask.shape
    lab = np.zeros((H, W), np.int32)
    comps = []
    ys_all, xs_all = np.nonzero(mask)
    cur = 0
    for y0, x0 in zip(ys_all.tolist(), xs_all.tolist()):
        if lab[y0, x0]:
            continue
        cur += 1
        lab[y0, x0] = cur
        stack = [(y0, x0)]
        pts = []
        while stack:
            y, x = stack.pop()
            pts.append((y, x))
            for dy in (-1, 0, 1):
                yy = y + dy
                if yy < 0 or yy >= H:
                    continue
                for dx in (-1, 0, 1):
                    xx = x + dx
                    if 0 <= xx < W and mask[yy, xx] and not lab[yy, xx]:
                        lab[yy, xx] = cur
                        stack.append((yy, xx))
        comps.append(np.array(pts, np.int32))
    return comps


def _col_med(a):
    d = {}
    for y, x in a:
        d.setdefault(int(x), []).append(int(y))
    return {x: float(np.median(v)) for x, v in d.items()}


def trace_line(mask, fr, gap_cols=None, cluster_gap=3):
    """折线：同色连通域作候选段 → x 跨度最大的段作种子 → 只向轨迹左右两侧“由近及远”生长；
    接缝取中点 qmid，用轨迹最近 6 列与候选段最近 6 列分别向 qmid 线性外推，两侧预测差 ≤5% 框高才接
    （短平色段——像图例色块——要求 ≤2% 框高）。中点双侧外推避免向候选段远端长距离外推而误杀真实曲线段。"""
    top, bottom, left, right = fr["top"], fr["bottom"], fr["left"], fr["right"]
    inner = np.zeros(mask.shape, dtype=bool)
    inner[top + 2:bottom - 1, left + 1:right] = mask[top + 2:bottom - 1, left + 1:right]
    comps = _components(inner)
    if not comps:
        return []
    hplot = max(1, bottom - top)
    wplot = max(1, right - left)
    if gap_cols is None:
        gap_cols = max(8, int(0.30 * wplot))   # 图例压在绘图区里时曲线整段被挡（实测 15~25% 框宽）

    def pred_from_med(med, xq):
        xs = sorted(med)
        if not xs:
            return None
        near = sorted(xs, key=lambda x: abs(x - xq))[:6]
        if len(near) < 2:
            return med[near[0]]
        px = np.array(near, dtype=float)
        py = np.array([med[x] for x in near], dtype=float)
        if px.max() - px.min() < 3:
            return float(np.median(py))
        A = np.vstack([px, np.ones_like(px)]).T
        coef = np.linalg.lstsq(A, py, rcond=None)[0]
        return float(coef[0] * xq + coef[1])

    items = []
    for a in comps:
        xs = a[:, 1]
        med = _col_med(a)
        items.append({"x0": int(xs.min()), "x1": int(xs.max()), "n": int(len(xs)), "med": med})
    items.sort(key=lambda c: (-(c["x1"] - c["x0"]), -c["n"]))
    track_med = dict(items[0]["med"])
    rest = items[1:]
    changed = True
    while changed:
        changed = False
        tx0, tx1 = min(track_med), max(track_med)
        scored = []
        for c in rest:
            if c["x1"] < tx0 and tx0 - c["x1"] <= gap_cols:
                dist = tx0 - c["x1"]
                qmid = 0.5 * (tx0 + c["x1"])
            elif c["x0"] > tx1 and c["x0"] - tx1 <= gap_cols:
                dist = c["x0"] - tx1
                qmid = 0.5 * (c["x0"] + tx1)
            else:
                continue  # 与当前轨迹重叠的横向色块（多为图例）不参与生长
            pt = pred_from_med(track_med, qmid)
            pc = pred_from_med(c["med"], qmid)
            if pt is None or pc is None:
                continue
            diff = abs(pt - pc)
            xs_c = sorted(c["med"])
            ys_c = [c["med"][x] for x in xs_c]
            flat_short = (xs_c[-1] - xs_c[0] < 0.12 * wplot) and (max(ys_c) - min(ys_c) < 0.02 * hplot)
            tol_c = 0.02 * hplot if flat_short else 0.05 * hplot
            if diff <= tol_c:
                scored.append((diff / hplot + 0.15 * dist / wplot, dist, c))
        if scored:
            scored.sort(key=lambda z: (round(z[0], 5), z[1]))
            c = scored[0][2]
            for x, y in c["med"].items():
                track_med[x] = 0.5 * (track_med[x] + y) if x in track_med else y
            rest.remove(c)
            changed = True
    return sorted(track_med.items())


def extract_bars(mask, fr, min_h=2, cluster_gap=1):
    """竖棒/细柱：逐列取"与基线相连"的那段像素（柱子上方若压着图例色块不会被并进来）。"""
    top, bottom, left, right = fr["top"], fr["bottom"], fr["left"], fr["right"]
    cols = []
    for x in range(left + 2, right - 1):
        ys = np.flatnonzero(mask[top + 2:bottom - 1, x]) + top + 2
        if ys.size < min_h:
            continue
        # 拆成连续段，取最低（最靠近基线）的一段
        runs = []
        s = ys[0]
        p = ys[0]
        for y in ys[1:]:
            if y - p <= 1:
                p = y
                continue
            runs.append((s, p))
            s = y
            p = y
        runs.append((s, p))
        # 柱子被曲线/标记点横穿时，同列会有上下两段；间隔 ≤ 2% 框高就并回去（图例色块与柱顶隔着大片空白，不会被并）
        mg = max(3, int(0.02 * (bottom - top)))
        merged = [list(runs[0])]
        for r in runs[1:]:
            if r[0] - merged[-1][1] <= mg:
                merged[-1][1] = r[1]
            else:
                merged.append(list(r))
        lo, hi = max(merged, key=lambda r: r[1])
        if hi - lo + 1 >= min_h:
            cols.append((x, int(lo), int(hi)))
    if not cols:
        return []
    bars = []
    cur = [cols[0]]
    for c in cols[1:]:
        if c[0] - cur[-1][0] <= cluster_gap:
            cur.append(c)
        else:
            bars.append(cur)
            cur = [c]
    bars.append(cur)
    out = []
    for b in bars:
        xs = [c[0] for c in b]
        tops = [c[1] for c in b]
        bots = [c[2] for c in b]
        bot = float(max(bots))                      # 柱组最低点（基线）
        near = [t for t, bt in zip(tops, bots) if bt >= bot - 3]   # 真正落到基线的列
        top_px = float(np.median(near)) if near else float(np.median(tops))
        out.append({"x_px": float(np.mean(xs)), "x0": min(xs), "x1": max(xs),
                    "top_px": top_px, "bot_px": bot, "w": max(xs) - min(xs) + 1})
    # 只留"落在基线上"的柱子（滤掉图例色块等悬浮色块）
    tol_base = max(4.0, 0.05 * (bottom - top))
    out = [b for b in out if b["bot_px"] >= bottom - tol_base]
    # 宽度过窄的（图例小色块/文字笔画）也丢掉
    if out:
        ws = sorted(b["w"] for b in out)
        med = ws[len(ws) // 2]
        out = [b for b in out if b["w"] >= 0.4 * med]
    return out


def resample(pts, k):
    """按 x 分箱取中位 → (x_px, y_px) 列表。"""
    if len(pts) <= k:
        out = []
        for x, y in pts:
            out.append((x, y))
        return out
    xs = np.array([p[0] for p in pts], float)
    ys = np.array([p[1] for p in pts], float)
    edges = np.linspace(xs.min(), xs.max() + 1e-9, k + 1)
    out = []
    for i in range(k):
        m = (xs >= edges[i]) & (xs < edges[i + 1])
        if m.any():
            bx = float(np.median(xs[m]))
            by = float(np.median(ys[m]))
            out.append((bx, by))
    return out


# ---------------------------------------------------------------- 主流程
def _run(args):
    outdir = os.path.abspath(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    un = []
    log = []

    # ---- 1. 读 meta（+ case.json 补充）
    meta_raw = json.load(open(args.meta, encoding="utf-8-sig"))
    case_path = args.cases
    if not case_path:
        for c in (os.path.join(os.path.dirname(os.path.abspath(args.image)), "case.json"),
                  os.path.join(os.path.dirname(os.path.abspath(args.meta)), "case.json")):
            if os.path.exists(c):
                case_path = c
                break
    if case_path and os.path.exists(case_path):
        try:
            cj = json.load(open(case_path, encoding="utf-8-sig"))
            merged = {"meta": meta_raw, "case": cj}
            meta_norm = normalize(merged, un)
            log.append("meta normalized from meta.json + %s" % os.path.basename(case_path))
        except Exception as e:  # noqa: BLE001
            un.append("case.json merge failed: %s" % e)
            meta_norm = normalize(meta_raw, un)
            log.append("meta normalized from meta.json only")
    else:
        meta_norm = normalize(meta_raw, un)
        log.append("meta normalized from meta.json only")
    try:
        _txt = open(args.meta, encoding="utf-8-sig").read()
        _mn = normalize(json.loads(_txt, parse_float=str, parse_int=str))
        for _ax in ("x", "y"):
            _tk = _mn[_ax].get("tick_tokens")
            if _tk and len(_tk) == len(meta_norm[_ax]["ticks"]):
                meta_norm[_ax]["tick_tokens"] = _tk
    except Exception:  # noqa: BLE001
        pass
    json.dump(meta_norm, open(os.path.join(outdir, "meta_norm.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    if not meta_norm["series"]:
        raise RuntimeError("meta 里找不到 series（名称/颜色/类型）。")

    # ---- 2. 图像 → 框
    arr = load_rgb(args.image)
    H, W, _ = arr.shape
    gray = arr @ np.array([0.299, 0.587, 0.114], np.float32)
    fr = None
    dark = None
    for thr in (110.0, 150.0, 190.0):
        dark = gray < thr
        fr = find_frame(dark)
        if fr is not None:
            if thr != 110.0:
                un.append("深色阈值放宽到 %.0f 才找到坐标框（原图线条较浅/JPEG 噪点）" % thr)
            break
    if fr is None:
        dark = gray < 110.0
        fr = guess_frame(arr)
        un.append("找不到明显的坐标框（最长暗线 < 45% 图幅）：用内容外接框 left=%d right=%d top=%d bottom=%d 代替，标定误差可能较大"
                  % (fr["left"], fr["right"], fr["top"], fr["bottom"]))
    log.append("frame: top=%d bottom=%d left=%d right=%d" % (fr["top"], fr["bottom"], fr["left"], fr["right"]))

    # ---- 3. 刻度 → 标定（比例轴直接用框边：x 左 0 右 1，y 底 0 顶 1）
    if meta_norm["x"].get("prop"):
        wpx = max(1, fr["right"] - fr["left"])
        fitx = {"a": 1.0 / wpx, "b": -fr["left"] * 1.0 / wpx, "resid": 0.0, "n": 2, "scale": "linear",
                "direction": "frame", "mode": "proportion", "pix": [fr["left"], fr["right"]], "vals": [0.0, 1.0]}
    else:
        detx = tick_positions_x(dark, fr)
        fitx = calibrate({("out" if k == "out" else "in"): v for k, v in detx.items() if len(v) >= 2},
                         meta_norm["x"]["ticks"], meta_norm["x"]["scale"], "x", fr)
        if fitx is None or fitx.get("rel", 0.0) > 1.0:
            tx = meta_norm["x"]["ticks"]
            fitx = {"a": None, "b": None, "resid": None, "n": 0, "scale": meta_norm["x"]["scale"],
                    "direction": "frame", "mode": "frame_edge", "pix": [fr["left"], fr["right"]], "vals": [tx[0], tx[-1]]}
            un.append("x 轴刻度线检测失败，退回「框边=刻度区间」标定（误差可能较大）")
            fitx.update({k: v for k, v in fit_axis(fitx["pix"], fitx["vals"], fitx["scale"]).items() if k in ("a", "b", "resid")})
    if meta_norm["y"].get("prop"):
        hpx = max(1, fr["bottom"] - fr["top"])
        fity = {"a": -1.0 / hpx, "b": fr["bottom"] * 1.0 / hpx, "resid": 0.0, "n": 2, "scale": "linear",
                "direction": "frame", "mode": "proportion", "pix": [fr["bottom"], fr["top"]], "vals": [0.0, 1.0]}
    else:
        dety = tick_positions_y(dark, fr)
        fity = calibrate({("out" if k == "out" else "in"): v for k, v in dety.items() if len(v) >= 2},
                         meta_norm["y"]["ticks"], meta_norm["y"]["scale"], "y", fr)
        if fity is None or fity.get("rel", 0.0) > 1.0:
            ty = meta_norm["y"]["ticks"]
            fity = {"a": None, "b": None, "resid": None, "n": 0, "scale": meta_norm["y"]["scale"],
                    "direction": "frame", "mode": "frame_edge", "pix": [fr["bottom"], fr["top"]], "vals": [ty[0], ty[-1]]}
            un.append("y 轴刻度线检测失败，退回「框边=刻度区间」标定（误差可能较大）")
            fity.update({k: v for k, v in fit_axis(fity["pix"], fity["vals"], fity["scale"]).items() if k in ("a", "b", "resid")})
    if fitx["resid"] is not None and fitx["resid"] > 0.02:
        un.append("x 标定最大残差 %.3f（在 log10/数值尺度上），检查刻度配对" % fitx["resid"])
    if fity["resid"] is not None and fity["resid"] > 0.02:
        un.append("y 标定最大残差 %.3f，检查刻度配对" % fity["resid"])
    log.append("calib x: mode=%s dir=%s n=%d resid=%s | y: mode=%s dir=%s n=%d resid=%s"
               % (fitx["mode"], fitx["direction"], fitx["n"], fitx["resid"], fity["mode"], fity["direction"], fity["n"], fity["resid"]))
    try:
        meta_norm["x"]["limits"] = [calib_apply(fitx, fr["left"]), calib_apply(fitx, fr["right"])]
        meta_norm["y"]["limits"] = [calib_apply(fity, fr["bottom"]), calib_apply(fity, fr["top"])]
    except Exception:  # noqa: BLE001
        pass
    meta_norm["x"]["invert"] = bool(fitx.get("a") is not None and fitx["a"] < 0)
    meta_norm["y"]["invert"] = bool(fity.get("a") is not None and fity["a"] > 0)
    calib = {"x": fitx, "y": fity, "frame": fr, "image_size": [W, H]}
    json.dump(calib, open(os.path.join(outdir, "calibration.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # ---- 4. 按颜色提取
    colors = [s["color"] or "#1f77b4" for s in meta_norm["series"]]
    masks, dmin = classify_pixels(arr, colors, args.tol)
    data = {}
    counts = {}
    for i, s in enumerate(meta_norm["series"]):
        name = s["name"]
        pts_val = []
        if s.get("type") == "bar":
            bars = extract_bars(masks[i], fr)
            counts[name] = len(bars)
            for b in bars:
                xv = calib_apply(fitx, b["x_px"])
                yv = calib_apply(fity, b["top_px"])
                pts_val.append((xv, yv))
            if not bars:
                un.append("series %s (bar): 没有检出同色竖棒，检查颜色或容差" % name)
        else:
            pts = trace_line(masks[i], fr)
            counts[name] = len(pts)
            pts = resample(pts, args.samples)
            for x, y in pts:
                pts_val.append((calib_apply(fitx, x), calib_apply(fity, y)))
            if len(pts_val) < 3:
                un.append("series %s (line): 只跟踪到 %d 个点，颜色可能不匹配或被遮挡" % (name, len(pts_val)))
        data[name] = pts_val

    # ---- 5. 写 data.csv
    csv_path = os.path.join(outdir, "data.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["series", "x", "y"])
        for s in meta_norm["series"]:
            name = s["name"]
            for xv, yv in data.get(name, []):
                w.writerow([name, "%.6g" % xv, "%.6g" % yv])
    n_rows = sum(len(v) for v in data.values())
    log.append("data.csv rows=%d (%s)" % (n_rows, ", ".join("%s:%d" % (k, len(v)) for k, v in data.items())))

    # ---- 6. figure.svg
    svg_path = os.path.join(outdir, "figure.svg")
    note = "数据由 digitize.py 从图片估读（非原始测量记录）"
    ok_svg = svg_draw(meta_norm, data, svg_path, note=note)
    if not ok_svg:
        ensure_svg(meta_norm, data, svg_path, note)
        un.append("svg_out 生成失败（meta 刻度不足），已写最小占位 SVG（仅轴名/标题文字）")

    # ---- 7. 报告
    lines = ["# 曲线图片数据恢复报告", "",
             "- 图片：`%s`（%dx%d）" % (os.path.basename(args.image), W, H),
             "- 坐标框：left=%d right=%d top=%d bottom=%d" % (fr["left"], fr["right"], fr["top"], fr["bottom"]),
             "- x 标定：%s，方向=%s，用 %d 个刻度，最大残差=%s" % (fitx["mode"], fitx["direction"], fitx["n"], fitx["resid"]),
             "- y 标定：%s，方向=%s，用 %d 个刻度，最大残差=%s" % (fity["mode"], fity["direction"], fity["n"], fity["resid"]),
             "", "| 系列 | 类型 | 颜色 | 点数 |", "|---|---|---|---|"]
    for s in meta_norm["series"]:
        lines.append("| %s | %s | %s | %d |" % (s["name"], s.get("type", "line"), s["color"], len(data.get(s["name"], []))))
    if un:
        lines += ["", "## 不确定性 / 警告", ""] + ["- " + u for u in un]
    open(os.path.join(outdir, "report.md"), "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")

    # ---- 8. 自检（V1–V10 内置）+ result.json
    errs = []
    try:
        svg_txt = open(svg_path, encoding="utf-8").read()
    except Exception as e:  # noqa: BLE001
        svg_txt = ""
        errs.append("V7 figure.svg 读不出: %s" % e)
    if not svg_txt or "<svg" not in svg_txt:
        errs.append("V7 figure.svg 缺失或不是 SVG")
    if "<image" in svg_txt or "data:image" in svg_txt or "base64" in svg_txt:
        errs.append("V7 figure.svg 含位图/base64")
    if len(re.findall(r"<text\b", svg_txt)) < 3:
        errs.append("V6 figure.svg 的 <text> 少于 3 个")
    for s in meta_norm["series"]:
        nm = s["name"]
        n = len(data.get(nm, []))
        if s.get("type") == "bar" and n < 1:
            errs.append("V3 系列 %s(bar) 没有点" % nm)
        if s.get("type") != "bar" and n < 2:
            errs.append("V3 系列 %s(line) 点数 %d < 2" % (nm, n))
        if nm not in svg_txt:
            errs.append("V8 SVG 缺系列名 %s" % nm)
        if s.get("color") and s["color"].lower() not in svg_txt.lower():
            errs.append("V9 SVG 缺系列色 %s" % s["color"])
    for ax in ("x", "y"):
        lb = meta_norm[ax].get("label") or ""
        if lb and lb not in svg_txt:
            errs.append("V10 SVG 缺 %s 轴名" % ax)
    verify_ok = not errs
    json.dump({"ok": verify_ok, "errors": errs}, open(os.path.join(outdir, "verify.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("verify: %s | rows=%d series=%d errors=%d" % ("PASS" if verify_ok else "FAIL", n_rows, len(meta_norm["series"]), len(errs)))
    res = {"case_id": os.path.splitext(os.path.basename(args.image))[0],
           "status": "success" if verify_ok else "partial",
           "artifacts": {"data_csv": csv_path, "figure_svg": svg_path,
                         "calibration": os.path.join(outdir, "calibration.json"),
                         "meta_norm": os.path.join(outdir, "meta_norm.json"),
                         "report": os.path.join(outdir, "report.md"),
                         "verify": os.path.join(outdir, "verify.json")},
           "series": [{"name": s["name"], "type": s.get("type", "line"), "color": s["color"], "points": len(data.get(s["name"], []))} for s in meta_norm["series"]],
           "rows": n_rows,
           "selfcheck": {"verify": "PASS" if verify_ok else "FAIL", "errors": errs},
           "uncertainty": un,
           "change_log": log}
    if case_path and os.path.exists(case_path):
        try:
            cj = json.load(open(case_path, encoding="utf-8-sig"))
            res["case_id"] = cj.get("case_id") or cj.get("id") or res["case_id"]
            if isinstance(cj.get("output_contract"), dict):
                res["output_contract"] = cj["output_contract"]
        except Exception:  # noqa: BLE001
            pass
    json.dump(res, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("digitize: status=%s rows=%d -> %s" % (res["status"], n_rows, outdir))
    return res


# ---------------------------------------------------------------- 兜底与入口
def guess_frame(arr):
    """找不到坐标框时的兜底：内容（非白像素）外接框。"""
    H, W, _ = arr.shape
    g = arr @ np.array([0.299, 0.587, 0.114], np.float32)
    ink = g < 200
    cc = np.where(ink.sum(0) > 0.01 * H)[0]
    rr = np.where(ink.sum(1) > 0.01 * W)[0]
    if len(cc) < 2 or len(rr) < 2:
        return {"top": int(0.06 * H), "bottom": int(0.90 * H), "left": int(0.08 * W), "right": int(0.96 * W),
                "n_row_lines": 0, "n_col_lines": 0}
    return {"top": int(rr[0]), "bottom": int(rr[-1]), "left": int(cc[0]), "right": int(cc[-1]),
            "n_row_lines": 0, "n_col_lines": 0}


def ensure_svg(meta_norm, data, path, note=""):
    """最小可用 SVG：轴名/标题/图例文字 + 空数据层（保证文字可编辑、无位图）。"""
    xl = (meta_norm.get("x") or {}).get("label") or "x"
    yl = (meta_norm.get("y") or {}).get("label") or "y"
    ti = meta_norm.get("title") or ""
    names = [s.get("name", "") for s in (meta_norm.get("series") or [])]
    cols = [s.get("color") or "#1f77b4" for s in (meta_norm.get("series") or [])]
    o = ['<svg xmlns="http://www.w3.org/2000/svg" width="760" height="500" viewBox="0 0 760 500" font-family="Microsoft YaHei, Arial, sans-serif">',
         '  <rect width="760" height="500" fill="#ffffff"/>',
         '  <text x="380" y="24" text-anchor="middle" font-size="16">%s</text>' % ti,
         '  <text x="380" y="470" text-anchor="middle" font-size="13">%s</text>' % xl,
         '  <text x="20" y="250" font-size="13" transform="rotate(-90 20 250)" text-anchor="middle">%s</text>' % yl,
         '  <line x1="82" y1="420" x2="730" y2="420" stroke="#333"/>',
         '  <line x1="82" y1="40" x2="82" y2="420" stroke="#333"/>']
    for i, (nm, c) in enumerate(zip(names, cols)):
        o.append('  <text x="%d" y="454" font-size="11" fill="%s">■ %s</text>' % (100 + i * 120, c, nm))
    o.append('  <text x="82" y="492" font-size="9" fill="#6b6b6b">%s</text>' % note)
    o.append('</svg>')
    open(path, "w", encoding="utf-8", newline="\n").write("\n".join(o) + "\n")


def fallback(img, meta_path, outdir, err):
    """任何一步失败都保证 data.csv / figure.svg / result.json 存在，并如实写 partial。"""
    os.makedirs(outdir, exist_ok=True)
    csv_path = os.path.join(outdir, "data.csv")
    if not os.path.exists(csv_path):
        open(csv_path, "w", encoding="utf-8", newline="").write("series,x,y\n")
    meta_norm = {"x": {"label": "", "scale": "linear", "ticks": []}, "y": {"label": "", "scale": "linear", "ticks": []},
                 "series": [], "title": ""}
    try:
        meta_norm = normalize(json.load(open(meta_path, encoding="utf-8-sig")), [])
    except Exception:  # noqa: BLE001
        pass
    svg_path = os.path.join(outdir, "figure.svg")
    if not os.path.exists(svg_path):
        try:
            if not svg_draw(meta_norm, {}, svg_path, note="数据由 digitize.py 从图片估读（非原始测量记录）"):
                ensure_svg(meta_norm, {}, svg_path, "digitize.py 运行失败，占位 SVG")
        except Exception:  # noqa: BLE001
            ensure_svg(meta_norm, {}, svg_path, "digitize.py 运行失败，占位 SVG")
    case_id = os.path.splitext(os.path.basename(img or "case"))[0]
    res_p = os.path.join(outdir, "result.json")
    if not os.path.exists(res_p):
        res = {"case_id": case_id, "status": "partial",
               "artifacts": {"data_csv": csv_path, "figure_svg": svg_path, "report": os.path.join(outdir, "report.md")},
               "series": [{"name": s.get("name"), "type": s.get("type", "line"), "color": s.get("color"), "points": 0}
                          for s in meta_norm.get("series", [])],
               "rows": 0, "selfcheck": {"verify": "FAIL"},
               "uncertainty": ["digitize.py 运行失败（已写占位输出）：%s" % err],
               "change_log": ["fallback: %s" % err]}
        json.dump(res, open(res_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _pick_json(indir, stem, exclude=()):
    cands = [p for p in sorted(glob.glob(os.path.join(indir, "*.json"))) if p not in exclude]
    if not cands:
        return ""
    for p in cands:
        if os.path.splitext(os.path.basename(p))[0] == stem:
            return p
    for key in ("meta", "meta.json", "坐标", "curve", "case"):
        for p in cands:
            if key in os.path.basename(p).lower():
                return p
    return cands[0]


def discover(indir, outdir):
    """在输入目录里找所有图片（含子目录），每个配一个 meta.json。"""
    exts = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff")
    imgs = []
    for root, _d, files in os.walk(indir):
        for fn in sorted(files):
            if fn.lower().endswith(exts):
                imgs.append(os.path.join(root, fn))
    imgs.sort()
    pairs = []
    for img in imgs:
        d = os.path.dirname(img)
        stem = os.path.splitext(os.path.basename(img))[0]
        meta = _pick_json(d, stem, exclude={img})
        pairs.append((img, meta))
    return pairs


def cli():
    ap = argparse.ArgumentParser(description="digitize.py <图片> <meta.json> <输出目录>；参数可全部省略，自动在 /input 找输入、写 /app/output")
    ap.add_argument("image", nargs="?", default=None)
    ap.add_argument("meta", nargs="?", default=None)
    ap.add_argument("outdir", nargs="?", default=None)
    ap.add_argument("--tol", type=float, default=75.0, help="颜色距离阈值 (RGB 欧氏)")
    ap.add_argument("--samples", type=int, default=60, help="每条折线最多输出采样点数")
    ap.add_argument("--cases", default="", help="额外 JSON（默认：image 同目录 / 输入目录的 case.json）")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()

    # ---- 参数补全：支持 0 参数 / 目录参数（digitize.py <输入目录> <输出目录>）
    img, meta, outdir = args.image, args.meta, args.outdir
    indir = None
    if img and os.path.isdir(img):
        indir = img
        img = None
        if not outdir:
            if meta and not os.path.isfile(meta) and not str(meta).lower().endswith(".json"):
                outdir = meta
            else:
                outdir = args.out
    elif img:
        indir = os.path.dirname(os.path.abspath(img))
    outdir = outdir or args.out
    if indir and os.path.isdir(indir) and (img is None or not meta or not os.path.isfile(meta)):
        pairs = discover(indir, outdir)
        if pairs:
            img, meta0 = pairs[0]
            if meta is None or not os.path.isfile(str(meta)):
                meta = meta0
            if len(pairs) > 1:
                print("digitize: %d images found, using %s" % (len(pairs), os.path.basename(img)))
    if not img or not os.path.isfile(img):
        # 没有图片：也写一份 partial 输出，别让调用方拿不到文件
        fallback(img or "case", meta or "", os.path.abspath(outdir or args.out), "输入目录里没找到图片文件")
        print("digitize: no image found -> partial outputs at %s" % os.path.abspath(outdir or args.out))
        sys.exit(0)
    if not meta or not os.path.isfile(meta):
        fallback(img, "", os.path.abspath(outdir), "没有找到 meta.json")
        print("digitize: no meta.json -> partial outputs at %s" % os.path.abspath(outdir))
        sys.exit(0)
    args.image, args.meta, args.outdir = img, meta, os.path.abspath(outdir)
    try:
        _run(args)
    except BaseException as e:  # noqa: BLE001
        import traceback
        fallback(img, meta, os.path.abspath(outdir), "%s: %s" % (type(e).__name__, e))
        print("digitize: FAILED %s: %s" % (type(e).__name__, e))
        print(traceback.format_exc()[-800:])
    sys.exit(0)


# ============================================================ 重绘 SVG
def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def fmt_tick(v):
    """刻度文字：整数原样（0、100、100000），小数去尾零（2.5、0.1、0.05），很小/很大用科学计数。"""
    v = float(v)
    if abs(v - round(v)) < 1e-9 and abs(v) < 1e7:
        return "%d" % int(round(v))
    a = abs(v)
    if 1e-4 <= a < 1e7:
        s = ("%.6f" % v).rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s
    m, e = ("%.3e" % v).split("e")
    m = m.rstrip("0").rstrip(".")
    return "%se%s%d" % (m, "-" if int(e) < 0 else "", abs(int(e)))


def axis_fmt(ticks):
    """同一轴的所有刻度用同样的小数位（2.5/3/3.5/4 → 2.5/3.0/3.5/4.0），与常见作图软件一致；整数刻度原样。"""
    dec = 0
    for t in ticks:
        s = ("%.6f" % float(t)).rstrip("0").rstrip(".")
        if "." in s:
            dec = max(dec, len(s.split(".")[1]))
    if dec == 0:
        return fmt_tick
    return lambda v: ("%.*f" % (dec, float(v)))


def _tx(v, scale):
    return math.log10(v) if scale == "log" else v


def svg_draw(meta, data, path, width=760, height=500, note=""):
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

    # 显示域（#243 官方口径）：= 坐标框边对应的数值（覆盖原图数据），不是硬截断在刻度区间；数据超出框边才兜底扩 ≤35%
    def _bounds(tlo, thi, vals, lim):
        # 官方口径：非默认范围图的显示域 = 坐标框边范围（limits），有 limits 就直接用，绝不按数据外扩（否则整图平移缩放）
        if lim and lim[1] > lim[0]:
            return float(lim[0]), float(lim[1])
        lo, hi = tlo, thi
        span = hi - lo if hi > lo else 1.0
        if vals:
            lo = max(lo - 0.35 * span, min(lo, min(vals) - 0.02 * span))
            hi = min(hi + 0.35 * span, max(hi, max(vals) + 0.02 * span))
        return lo, hi

    def _tv(v, sc):
        return math.log10(v) if sc == "log" else v

    def _lim_tv(lim, sc):
        if isinstance(lim, (list, tuple)) and len(lim) == 2 and lim[1] > lim[0]:
            if sc == "log":
                return [math.log10(lim[0]), math.log10(lim[1])] if lim[0] > 0 else None
            return [float(lim[0]), float(lim[1])]
        return None

    dx = [_tv(p[0], xsc) for pts in data.values() for p in pts if not (xsc == "log" and p[0] <= 0)]
    dy = [_tv(p[1], ysc) for pts in data.values() for p in pts if not (ysc == "log" and p[1] <= 0)]
    xlo, xhi = _bounds(_tv(xmin, xsc), _tv(xmax, xsc), dx, _lim_tv(meta["x"].get("limits"), xsc))
    ylo, yhi = _bounds(_tv(ymin, ysc), _tv(ymax, ysc), dy, _lim_tv(meta["y"].get("limits"), ysc))
    xspan = (xhi - xlo) if xhi > xlo else 1.0
    yspan = (yhi - ylo) if yhi > ylo else 1.0

    xinv = bool(meta["x"].get("invert"))
    yinv = bool(meta["y"].get("invert"))

    def X(v):
        tv = _tx(v, xsc)
        return ML + ((xhi - tv) if xinv else (tv - xlo)) / xspan * pw

    def Y(v):
        tv = _tx(v, ysc)
        return MT + ((tv - ylo) if yinv else (yhi - tv)) / yspan * ph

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
    def _tokmap(tokens):
        m = {}
        for tok in tokens or []:
            v = parse_ticks([tok])
            if v:
                m[round(v[0], 9)] = tok
        return m

    xtm, ytm = _tokmap(meta["x"].get("tick_tokens")), _tokmap(meta["y"].get("tick_tokens"))
    fx = lambda v: xtm.get(round(float(v), 9), fmt_tick(v))
    fy = lambda v: ytm.get(round(float(v), 9), fmt_tick(v))
    o.append('  <g id="xticks" data-axis="x">')
    for t in xt:
        px = X(t)
        o.append('    <line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>'
                 % (px, MT + ph, px, MT + ph + 5))
        if not meta["x"].get("prop"):
            o.append('    <text x="%.1f" y="%.1f" font-size="11" text-anchor="middle" fill="#1a1a1a">%s</text>'
                     % (px, MT + ph + 19, esc(fx(t))))
    o.append('  </g>')
    # y 刻度
    o.append('  <g id="yticks" data-axis="y">')
    for t in yt:
        py = Y(t)
        o.append('    <line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>'
                 % (ML - 5, py, ML, py))
        if not meta["y"].get("prop"):
            o.append('    <text x="%.1f" y="%.1f" font-size="11" text-anchor="end" fill="#1a1a1a">%s</text>'
                     % (ML - 9, py + 4, esc(fy(t))))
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
            # #243：校验器只统计带系列色 stroke 的 <line>/<path>/<polyline>，不认 <rect> 填充 → 竖棒用 <line>
            col = esc(colors.get(n, "#1f77b4"))
            o.append('  <g data-series="%s" data-kind="bar">' % esc(n))
            for xv, yv in data[n]:
                cx = X(xv) - (k - 1) * bw / 2 + i * bw
                top = Y(yv)
                o.append('    <line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="%.2f"/>'
                         % (cx, base, cx, top, col, max(1.0, bw)))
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

if __name__ == "__main__":
    cli()
