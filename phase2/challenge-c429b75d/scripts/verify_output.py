#!/usr/bin/env python3
"""verify_output.py — 对 digitize.py 的输出做独立复核（V1–V10）。

用法: python scripts/verify_output.py --out <输出目录>
退出码 0 = PASS，5 = FAIL（errors 非空）。
"""
import argparse
import csv
import json
import math
import os
import sys

VERSION = "1"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = args.out
    errors, warnings, info = [], [], {}

    def rd(p):
        return open(os.path.join(out, p), encoding="utf-8-sig").read()

    # ---- meta_norm
    meta = None
    try:
        meta = json.loads(rd("meta_norm.json"))
    except Exception as e:  # noqa: BLE001
        errors.append("V0 缺 meta_norm.json 或解析失败: %s" % e)

    # ---- V1 data.csv
    rows = []
    try:
        with open(os.path.join(out, "data.csv"), encoding="utf-8-sig", newline="") as f:
            rd_csv = list(csv.reader(f))
        if not rd_csv:
            errors.append("V1 data.csv 为空")
        else:
            if [c.strip() for c in rd_csv[0]] != ["series", "x", "y"]:
                errors.append("V1 data.csv 表头应为 series,x,y，实际 %r" % (rd_csv[0],))
            rows = rd_csv[1:]
    except FileNotFoundError:
        errors.append("V1 缺 data.csv")

    # ---- V2 数值合法
    bad = 0
    for r in rows:
        if len(r) != 3:
            bad += 1
            continue
        try:
            xv, yv = float(r[1]), float(r[2])
            if not (math.isfinite(xv) and math.isfinite(yv)):
                bad += 1
        except ValueError:
            bad += 1
    if bad:
        errors.append("V2 data.csv 有 %d 行数值非法/列数不对" % bad)
    info["rows"] = len(rows)

    # ---- V3 每个系列都有数据
    by_series = {}
    for r in rows:
        if len(r) == 3:
            try:
                by_series.setdefault(r[0], []).append((float(r[1]), float(r[2])))
            except ValueError:
                pass
    if meta:
        for s in meta.get("series", []):
            n = len(by_series.get(s["name"], []))
            info.setdefault("points", {})[s["name"]] = n
            need = 1 if s.get("type") == "bar" else 2
            if n < need:
                errors.append("V3 系列 %r 只有 %d 个点（应 ≥%d）" % (s["name"], n, need))

    # ---- V4 每个系列 x 单调不减
    for name, pts in by_series.items():
        xs = [p[0] for p in pts]
        if any(b < a - 1e-9 for a, b in zip(xs, xs[1:])):
            errors.append("V4 系列 %r 的 x 不是单调不减" % name)

    # ---- V5 值落在坐标范围内（软检查）
    if meta:
        xt = meta.get("x", {}).get("ticks") or []
        yt = meta.get("y", {}).get("ticks") or []
        if len(xt) >= 2 and len(yt) >= 2:
            lo_x, hi_x = min(xt), max(xt)
            lo_y, hi_y = min(yt), max(yt)
            spanx = (hi_x - lo_x) or 1
            spany = (hi_y - lo_y) or 1
            outrange = 0
            for name, pts in by_series.items():
                for xv, yv in pts:
                    if xv < lo_x - 0.03 * spanx or xv > hi_x + 0.03 * spanx:
                        outrange += 1
                    if yv < lo_y - 0.05 * spany or yv > hi_y + 0.05 * spany:
                        outrange += 1
            info["out_of_range"] = outrange
            if outrange:
                warnings.append("V5 有 %d 个点落在刻度范围外（允许小余量，可查 calibration.json）" % outrange)

    # ---- V6–V10 figure.svg
    try:
        svg = rd("figure.svg")
    except FileNotFoundError:
        svg = ""
        errors.append("V6 缺 figure.svg")
    if svg:
        n_text = svg.count("<text")
        info["text_elements"] = n_text
        if n_text < 3:
            errors.append("V6 figure.svg 里 <text> 太少（%d），文字可能不可编辑" % n_text)
        if "<image" in svg or "data:image" in svg or "base64" in svg:
            errors.append("V7 figure.svg 含位图/<image>/base64，不是纯矢量重绘")
        if meta:
            for s in meta.get("series", []):
                nm = s["name"]
                if nm not in svg:
                    errors.append("V8 图例里缺系列名 %r" % nm)
                if s.get("type") == "bar":
                    if 'data-kind="bar"' not in svg:
                        errors.append("V9 系列 %r 标称 bar，但 SVG 里没有 rect 柱" % nm)
                else:
                    if 'data-kind="line"' not in svg:
                        errors.append("V9 系列 %r 标称 line，但 SVG 里没有 polyline 折线" % nm)
            lab = (meta.get("x", {}).get("label") or "").strip()
            if lab and lab not in svg:
                errors.append("V10 x 轴名 %r 没出现在 SVG 文本里" % lab)
            lab = (meta.get("y", {}).get("label") or "").strip()
            if lab and lab not in svg:
                errors.append("V10 y 轴名 %r 没出现在 SVG 文本里" % lab)
            for s in meta.get("series", []):
                if s.get("color") and s["color"].lower() not in svg.lower():
                    warnings.append("V10 系列 %r 的颜色 %s 没在 SVG 里出现" % (s["name"], s["color"]))

    rep = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings, "info": info, "version": VERSION}
    json.dump(rep, open(os.path.join(out, "verify.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("verify_output: %s | rows=%d series=%d text=%d errors=%d warnings=%d"
          % ("PASS" if rep["ok"] else "FAIL", info.get("rows", 0), len(by_series),
             info.get("text_elements", 0), len(errors), len(warnings)))
    for e in errors[:20]:
        print("  -", e)
    sys.exit(0 if rep["ok"] else 5)


if __name__ == "__main__":
    main()
