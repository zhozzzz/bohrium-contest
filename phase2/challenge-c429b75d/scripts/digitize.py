#!/usr/bin/env python3
"""digitize.py — 从曲线图片恢复数据并重绘可编辑 SVG。

用法（平台固定调用方式）:
  python scripts/digitize.py <图片> <meta.json> <输出目录>

步骤:
  1. 读 meta.json（+ 同目录 case.json 里的 series/颜色/刻度 作补充）→ 归一成 meta_norm.json
  2. 在图片里找坐标框（最长暗线 run → 左/右竖线、上/下横线）
  3. 找刻度线（框外的短刻线，框内也试）→ 与 meta 的刻度值配对，做 像素↔数值 标定
     （线性轴最小二乘；对数轴对 log10(v) 拟合；刻度数不一致时找最佳连续子集；都不行退回「框边=刻度区间」并记入 uncertainty）
  4. 按系列颜色分类每个像素（最近色 + 阈值），区分折线（逐列取聚类中心 + 连续性跟踪）与竖棒（逐列聚类成柱）
  5. 写 data.csv（series,x,y）、figure.svg（<text> 可编辑、<polyline>/<rect> 真矢量）、
     calibration.json、report.md、verify.json、result.json
"""
import argparse
import csv
import glob
import json
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import normalize_meta  # noqa: E402
import svg_out  # noqa: E402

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
        if span >= 0.45 * W:
            rows.append((r, span))
    cols = []
    for c in range(W):
        span, s, e = longest_run(dark[:, c], gap=2)
        if span >= 0.45 * H:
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
                if fit and _sign_ok(fit, axis):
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
                    if not (fit and _sign_ok(fit, axis)):
                        continue
                    rel = fit["resid"] / max(tol, 1e-12)
                    if rel > 1.5:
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


def trace_line(mask, fr, gap_cols=3, cluster_gap=3):
    top, bottom, left, right = fr["top"], fr["bottom"], fr["left"], fr["right"]
    inner = mask[top + 2:bottom - 1, :]
    max_jump = max(5.0, 0.07 * (bottom - top))
    cols = {}
    for x in range(left + 2, right - 1):
        ys = np.flatnonzero(inner[:, x]) + top + 2
        if ys.size == 0:
            continue
        cols[x] = clusters(ys, cluster_gap)
    if not cols:
        return []
    xs = sorted(cols)
    first = xs[0]
    best = []
    for y0 in cols[first]:
        pts = [(first, y0)]
        last_x, prev_y = first, y0
        for x in xs[1:]:
            if x - last_x > gap_cols:
                # 允许一次桥接：若跳空后出现合理候选则续上
                cand = min(cols[x], key=lambda yy: abs(yy - prev_y))
                if x - last_x <= max(gap_cols, int(0.06 * (right - left))) and abs(cand - prev_y) <= max_jump * 1.2:
                    pts.append((x, cand))
                    prev_y, last_x = cand, x
                else:
                    break
            else:
                cand = min(cols[x], key=lambda yy: abs(yy - prev_y))
                if abs(cand - prev_y) <= max_jump:
                    pts.append((x, cand))
                    prev_y, last_x = cand, x
                else:
                    last_x = x
        if len(pts) > len(best):
            best = pts
    return best


def extract_bars(mask, fr, min_h=2, cluster_gap=1):
    top, bottom, left, right = fr["top"], fr["bottom"], fr["left"], fr["right"]
    cols = []
    for x in range(left + 2, right - 1):
        ys = np.flatnonzero(mask[top + 2:bottom - 1, x]) + top + 2
        if ys.size >= min_h:
            cols.append((x, int(ys.min()), int(ys.max())))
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
        out.append({"x_px": float(np.mean(xs)), "x0": min(xs), "x1": max(xs),
                    "top_px": float(np.median(tops)), "bot_px": float(np.median(bots)), "w": max(xs) - min(xs) + 1})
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
            meta_norm = normalize_meta.normalize(merged, un)
            log.append("meta normalized from meta.json + %s" % os.path.basename(case_path))
        except Exception as e:  # noqa: BLE001
            un.append("case.json merge failed: %s" % e)
            meta_norm = normalize_meta.normalize(meta_raw, un)
            log.append("meta normalized from meta.json only")
    else:
        meta_norm = normalize_meta.normalize(meta_raw, un)
        log.append("meta normalized from meta.json only")
    json.dump(meta_norm, open(os.path.join(outdir, "meta_norm.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    if len(meta_norm["x"]["ticks"]) < 2 or len(meta_norm["y"]["ticks"]) < 2:
        raise RuntimeError("meta 里找不到 x/y 刻度（≥2 个）。把刻度写成 x_ticks/y_ticks 数组，或手动补 meta_norm.json 后再跑。")
    if not meta_norm["series"]:
        raise RuntimeError("meta 里找不到 series（名称/颜色/类型）。")

    # ---- 2. 图像 → 框
    arr = load_rgb(args.image)
    H, W, _ = arr.shape
    gray = arr @ np.array([0.299, 0.587, 0.114], np.float32)
    dark = gray < 110
    fr = find_frame(dark)
    if fr is None:
        fr = guess_frame(arr)
        un.append("找不到明显的坐标框（最长暗线 < 45% 图幅）：用内容外接框 left=%d right=%d top=%d bottom=%d 代替，标定误差可能较大"
                  % (fr["left"], fr["right"], fr["top"], fr["bottom"]))
    log.append("frame: top=%d bottom=%d left=%d right=%d" % (fr["top"], fr["bottom"], fr["left"], fr["right"]))

    # ---- 3. 刻度 → 标定
    detx = tick_positions_x(dark, fr)
    dety = tick_positions_y(dark, fr)
    fitx = calibrate({("out" if k == "out" else "in"): v for k, v in detx.items() if len(v) >= 2},
                     meta_norm["x"]["ticks"], meta_norm["x"]["scale"], "x", fr)
    fity = calibrate({("out" if k == "out" else "in"): v for k, v in dety.items() if len(v) >= 2},
                     meta_norm["y"]["ticks"], meta_norm["y"]["scale"], "y", fr)
    if fitx is None or fitx.get("rel", 0.0) > 1.0:
        # 退回：框边 = 刻度区间
        tx = meta_norm["x"]["ticks"]
        fitx = {"a": None, "b": None, "resid": None, "n": 0, "scale": meta_norm["x"]["scale"],
                "direction": "frame", "mode": "frame_edge", "pix": [fr["left"], fr["right"]], "vals": [tx[0], tx[-1]]}
        un.append("x 轴刻度线检测失败，退回「框边=刻度区间」标定（误差可能较大）")
        fitx.update({k: v for k, v in fit_axis(fitx["pix"], fitx["vals"], fitx["scale"]).items() if k in ("a", "b", "resid")})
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
    ok_svg = svg_out.draw(meta_norm, data, svg_path, note=note)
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

    # ---- 8. 复核 + result.json
    vf = os.path.join(HERE, "verify_output.py")
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    rc = subprocess.run([sys.executable, vf, "--out", outdir], capture_output=True, env=env)
    vout = (rc.stdout or b"").decode("utf-8", "replace")
    sys.stdout.write(vout)
    verify_ok = rc.returncode == 0
    res = {"case_id": os.path.splitext(os.path.basename(args.image))[0],
           "status": "success" if verify_ok else "partial",
           "artifacts": {"data_csv": csv_path, "figure_svg": svg_path,
                         "calibration": os.path.join(outdir, "calibration.json"),
                         "meta_norm": os.path.join(outdir, "meta_norm.json"),
                         "report": os.path.join(outdir, "report.md"),
                         "verify": os.path.join(outdir, "verify.json")},
           "series": [{"name": s["name"], "type": s.get("type", "line"), "color": s["color"], "points": len(data.get(s["name"], []))} for s in meta_norm["series"]],
           "rows": n_rows,
           "selfcheck": {"verify": "PASS" if verify_ok else "FAIL"},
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
        meta_norm = normalize_meta.normalize(json.load(open(meta_path, encoding="utf-8-sig")), [])
    except Exception:  # noqa: BLE001
        pass
    svg_path = os.path.join(outdir, "figure.svg")
    if not os.path.exists(svg_path):
        try:
            if not svg_out.draw(meta_norm, {}, svg_path, note="数据由 digitize.py 从图片估读（非原始测量记录）"):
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


if __name__ == "__main__":
    cli()
