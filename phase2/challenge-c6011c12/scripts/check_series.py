#!/usr/bin/env python3
"""check_series.py — 系列图风格统一的独立复核（只看产出的 SVG/JSON）。

用法:
  python scripts/check_series.py --out /app/output --spec /app/work/figures_spec.json [--brief /app/work/case_brief.json]

检查项:
  S1 交付件齐全：每张图有 <id>.svg；PNG 预览存在（若 output_contract 提到 png 则缺 PNG 视为 error，否则 warning）
  S2 调色板合规：SVG 里所有 hex 颜色 ∈ style.palette ∪ style.roles
  S3 字体统一：根节点 font-family == style.font_family；任何元素自带的 font-family 也必须等于它
  S4 线宽合规：stroke-width ∈ 阶梯 {0.75,1,1.5,2.25,3} 或其比例倍 {0.8,1.3,1.4,1.6,2.6}×阶梯
  S5 画法统一：同一 data-object 在所有图里的 glyph 内部标记完全一致（去掉 translate），且 data-glyph 相同
  S6 内容保留：required_labels 全部出现在 <text> 里；author 图的节点数 == spec.node_count（若给出）
  S7 restyle 文本未改：文本多重集 == 输入 SVG 的文本多重集
  S8 素材映射+数量：asset_map.json 存在；每个素材 mapped=true（否则 warning 并列 unmapped）；
     同时输出 count_check 对照 asset_map.assets[].count 与实际 glyph 节点使用数；数量不足只记 warning，不阻断出图
  S9 可编辑：SVG 含 <text>（不转曲），不含 <image> 栅格
  S10 配置文件齐全：style.json / series_build.json / asset_map.json

退出码: 0 通过；6 有 error。
"""
import argparse
import collections
import json
import os
import re
import sys

import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serieslib as sl  # noqa: E402

HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b")


def texts_of(path):
    root = ET.parse(path).getroot()
    out = []
    for t in root.iter():
        if sl.svg_local(t.tag) in ("text",):
            s = "".join(t.itertext()).strip()
            if s:
                out.append(s)
    return out, root


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--spec", default="")
    ap.add_argument("--brief", default="")
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    errors, warnings, stats = [], [], {}
    style = sl.read_json(os.path.join(args.out, "style.json"))
    build = sl.read_json(os.path.join(args.out, "series_build.json"))
    spec = sl.read_json(args.spec) if args.spec and os.path.exists(args.spec) else {"figures": []}
    brief = sl.read_json(args.brief) if args.brief and os.path.exists(args.brief) else {}
    spec_by_id = {str(f.get("id")): f for f in spec.get("figures", [])}
    contract_str = json.dumps(brief.get("output_contract") or "", ensure_ascii=False).lower()
    png_required = "png" in contract_str

    allowed_colors = {c.upper() for c in style["palette"]} | {v.upper() for v in style["roles"].values()}
    ladder = style["stroke_ladder"]
    allowed_sw = set()
    for w in ladder:
        allowed_sw.add(round(w, 3))
        for f in (0.8, 1.3, 1.4, 1.6, 2.6):
            allowed_sw.add(round(w * f, 3))
    fam = style["font_family"]

    fig_meta = {m["id"]: m for m in build.get("figures", [])}
    glyph_seen = {}   # object -> (glyph_sig, inner_markup, figure)
    inner_strip = re.compile(r'\s*transform="[^"]*"')

    for fid, meta in fig_meta.items():
        svg_path = os.path.join(args.out, "figures", "%s.svg" % fid)
        if not os.path.exists(svg_path):
            errors.append("S1 %s.svg missing" % fid)
            continue
        # S1 PNG
        png_path = os.path.join(args.out, "figures", "%s.png" % fid)
        if not os.path.exists(png_path):
            (errors if png_required else warnings).append("S1 %s.png preview %s" % (fid, "missing (contract mentions png)" if png_required else "missing (rasterizer unavailable?)"))

        raw = open(svg_path, encoding="utf-8").read()
        labels, root = texts_of(svg_path)

        # S2 palette
        bad_colors = sorted({c.upper() for c in HEX_RE.findall(raw)} - allowed_colors)
        if bad_colors:
            errors.append("S2 %s colors not in palette/roles: %s" % (fid, bad_colors[:6]))
        # S3 font
        rf = root.get("font-family")
        if rf != fam:
            errors.append("S3 %s root font-family=%r != style %r" % (fid, rf, fam))
        bad_fonts = []
        for el in root.iter():
            f = el.get("font-family")
            if f is not None and f != fam:
                bad_fonts.append(f)
        if bad_fonts:
            errors.append("S3 %s elements with non-style font-family: %s" % (fid, sorted(set(bad_fonts))[:3]))
        # S4 stroke widths
        bad_sw = set()
        for el in root.iter():
            v = el.get("stroke-width")
            if v is None:
                continue
            try:
                val = round(float(str(v).replace("px", "")), 3)
            except ValueError:
                continue
            if val != 0 and val not in allowed_sw:
                bad_sw.add(val)
        if bad_sw:
            errors.append("S4 %s stroke-width not in ladder: %s" % (fid, sorted(bad_sw)[:5]))
        # S5 glyph consistency
        for g in root.iter():
            if sl.svg_local(g.tag) == "g" and g.get("data-object"):
                obj = g.get("data-object")
                sig = g.get("data-glyph")
                inner = inner_strip.sub("", ET.tostring(g, encoding="unicode"))
                inner = re.sub(r"</?g[^>]*>", "", inner).strip()
                if obj in glyph_seen:
                    prev_sig, prev_inner, prev_fig = glyph_seen[obj]
                    if sig != prev_sig:
                        errors.append("S5 object %r glyph differs: %s (%s) vs %s (%s)" % (obj, prev_sig, prev_fig, sig, fid))
                    elif inner != prev_inner:
                        errors.append("S5 object %r glyph markup differs between %s and %s" % (obj, prev_fig, fid))
                else:
                    glyph_seen[obj] = (sig, inner, fid)
        # S6 content
        req = meta.get("required_labels") or spec_by_id.get(fid, {}).get("required_labels") or []
        joined = "\n".join(labels)
        miss = [r for r in req if str(r) not in joined]
        if miss:
            errors.append("S6 %s missing required labels: %s" % (fid, miss[:5]))
        if meta.get("mode") == "author":
            n_obj = sum(1 for g in root.iter() if sl.svg_local(g.tag) == "g" and g.get("data-object"))
            if n_obj != meta.get("n_nodes"):
                errors.append("S6 %s node glyphs %d != spec nodes %s" % (fid, n_obj, meta.get("n_nodes")))
            nc = spec_by_id.get(fid, {}).get("node_count")
            if nc is not None and int(nc) != n_obj:
                errors.append("S6 %s node count %d != required node_count %s" % (fid, n_obj, nc))
        # S7 restyle text preserved
        if meta.get("mode") == "restyle" and meta.get("input_svg") and os.path.exists(meta["input_svg"]):
            src_labels, _ = texts_of(meta["input_svg"])
            if collections.Counter(src_labels) != collections.Counter(labels):
                errors.append("S7 %s text changed by restyle: %s" % (
                    fid, [k for k in (collections.Counter(src_labels) - collections.Counter(labels))][:5]))
        # S9 editable
        if "<text" not in raw:
            errors.append("S9 %s has no <text> (labels outlined or missing)" % fid)
        if "<image" in raw:
            warnings.append("S9 %s contains embedded <image> raster" % fid)

    if not fig_meta:
        errors.append("S1 series_build.json lists no figures")

    # S8 asset map
    count_check = {"ok": True, "assets": [], "shortfalls": [],
                   "note": "actual_usage=图稿中该素材 glyph 的节点出现次数；required 来自 asset_map.assets[].count（case_brief 抽出的数量要求）；仅数量不足记 warning，不阻断出图。"}
    amap_path = os.path.join(args.out, "asset_map.json")
    if not os.path.exists(amap_path):
        errors.append("S8 asset_map.json missing")
    else:
        amap = sl.read_json(amap_path)
        un = amap.get("unmapped_assets", [])
        if un:
            warnings.append("S8 assets not mapped to any figure: %s" % un[:6])
        stats["assets_total"] = len(amap.get("assets", []))
        stats["assets_mapped"] = sum(1 for a in amap.get("assets", []) if a.get("mapped"))
        stats["objects"] = len(amap.get("objects", {}))
        # v2_candidate 新增：素材数量核对（缺失的数量要求记 warning；不阻断 status/出图）
        def _required_count(v):
            if v is None or v == "":
                return None
            if isinstance(v, bool):
                return None
            if isinstance(v, (int, float)):
                return float(v)
            if isinstance(v, dict):
                for k in ("min", "count", "required", "value", "minimum"):
                    if k in v:
                        r = _required_count(v[k])
                        if r is not None:
                            return r
                return None
            if isinstance(v, str):
                m = re.search(r"-?\d+(?:\.\d+)?", v)
                if m:
                    try:
                        return float(m.group(0))
                    except ValueError:
                        return None
            return None

        objects = amap.get("objects", {}) or {}
        shortfalls = []
        for a in amap.get("assets", []) or []:
            glyph = a.get("glyph") or a.get("object")
            obj = objects.get(glyph, {}) or {}
            actual_usage = len(obj.get("nodes", []) or [])
            actual_figures = len(obj.get("figures", []) or []) or len(a.get("used_in_figures", []) or [])
            required = _required_count(a.get("count"))
            rec = {"id": a.get("id"), "name": a.get("name"), "glyph": glyph,
                   "required": required, "actual_usage": actual_usage,
                   "actual_figures": actual_figures, "mapped": bool(a.get("mapped"))}
            if required is None:
                rec.update({"status": "not_specified", "ok": True, "message": "未给出数量要求"})
            elif actual_usage < required:
                rec.update({"status": "shortfall", "ok": False,
                            "message": "数量不足：要求 %g，实际节点/素材落实 %d" % (required, actual_usage)})
                warnings.append("S8 asset %s (%s) count shortfall: required %g, actual usage %d" % (
                    a.get("id"), glyph, required, actual_usage))
                shortfalls.append(rec)
            elif actual_usage > required:
                rec.update({"status": "overage", "ok": True,
                            "message": "实际节点数 %d 多于要求 %g（不阻断；请人工确认是否允许额外重复）" % (actual_usage, required)})
            else:
                rec.update({"status": "ok", "ok": True, "message": "数量一致"})
            count_check["assets"].append(rec)
        count_check["shortfalls"] = shortfalls
        count_check["ok"] = len(shortfalls) == 0
        stats["assets_count_checked"] = len(count_check["assets"])
        stats["assets_count_shortfall"] = len(shortfalls)

    # S10 config files
    for f in ("style.json", "series_build.json", "asset_map.json"):
        if not os.path.exists(os.path.join(args.out, f)):
            errors.append("S10 %s missing" % f)

    stats.update({"figures": len(fig_meta), "objects_checked": len(glyph_seen),
                  "modes": sorted({m.get("mode") for m in fig_meta.values()}),
                  "png_ok": sum(1 for m in fig_meta.values() if m.get("png_ok"))})
    rep = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings,
           "count_check": count_check, "stats": stats}
    out = args.report or os.path.join(args.out, "series_report.json")
    sl.write_json(out, rep)
    print("check_series: %s | errors=%d warnings=%d figures=%d objects=%d png_ok=%d/%d"
          % ("PASS" if rep["ok"] else "FAIL", len(errors), len(warnings), len(fig_meta), len(glyph_seen),
             stats["png_ok"], len(fig_meta)))
    for e in errors[:20]:
        print("  -", e)
    for w in warnings[:10]:
        print("  ~", w)
    sys.exit(0 if rep["ok"] else 6)


if __name__ == "__main__":
    main()
