#!/usr/bin/env python3
"""layout_audit.py — 学术 PPT 的版式体检（只读）：版式继承、越界、图表变形、溢出风险、字号阶梯、页脚一致性。

用法:
  python scripts/layout_audit.py --deck out/slides.pptx [--out out/layout_report.json] [--template tpl.pptx]

检查项（code）:
  L1 形状越界：left/top/left+width/top+height 超出幻灯片（容差 0.01in）
  L2 图片变形：显示宽高比与原始像素宽高比偏差 > 5%
  L3 文本溢出风险：按字号与框宽估算的需要高度 > 框高（启发式，仅提示）
  L4 残留占位符提示（Click to add / 单击此处 …）
  L5 字号阶梯：正文 run 字号 < 12pt，或正文 > 标题字号
  L6 页脚一致性：EVIDENCE_FOOTER 的 top/left/width 跨页不一致（极差 > 0.05in）
  L7 显式字体：统计 run 上显式设置的字体名（未继承主题字体时给出提示）
  L8 版式继承：统计每页使用的 layout 名；若给出 --template，核对 layout 名是否来自模板

退出码: 0 无严重项；5 有 L1/L2/L4（需要修）。
"""
import argparse
import json
import math
import os
import re
import sys

CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
PLACEHOLDER_HINTS = ("click to add", "click icon", "单击此处", "click to edit master")
EMU_IN = 914400.0
TOL = 0.01


def units(s):
    return sum(2 if CJK.match(ch) else 1 for ch in (s or ""))


def inch(v):
    return round(v / EMU_IN, 3) if v is not None else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--template", default="")
    args = ap.parse_args()
    if not os.path.exists(args.deck):
        print("INPUT_MISSING:", args.deck)
        sys.exit(3)
    try:
        from pptx import Presentation  # type: ignore
    except Exception as e:  # noqa: BLE001
        print("PPTX_UNAVAILABLE:", e)
        sys.exit(4)

    prs = Presentation(args.deck)
    W, H = prs.slide_width, prs.slide_height
    tpl_layouts = None
    if args.template and os.path.exists(args.template):
        try:
            tpl_layouts = {lo.name for lo in Presentation(args.template).slide_layouts}
        except Exception:  # noqa: BLE001
            tpl_layouts = None

    rep = {"deck": os.path.abspath(args.deck),
           "slide_size_in": [inch(W), inch(H)],
           "masters": len(prs.slide_masters),
           "slides": 0, "layouts_used": {}, "findings": [], "per_slide": []}
    footers = []

    for i, slide in enumerate(prs.slides, 1):
        rec = {"slide": i, "layout": slide.slide_layout.name, "shapes": len(slide.shapes),
               "issues": []}
        rep["layouts_used"][rec["layout"]] = rep["layouts_used"].get(rec["layout"], 0) + 1
        if tpl_layouts is not None and rec["layout"] not in tpl_layouts:
            rec["issues"].append({"code": "L8", "detail": "layout %r not in template" % rec["layout"]})
        title_size = None
        body_sizes = []
        for sh in slide.shapes:
            # L1 越界
            try:
                if None not in (sh.left, sh.top, sh.width, sh.height):
                    if (sh.left < -TOL * EMU_IN or sh.top < -TOL * EMU_IN
                            or sh.left + sh.width > W + TOL * EMU_IN
                            or sh.top + sh.height > H + TOL * EMU_IN):
                        rec["issues"].append({"code": "L1", "detail": "%s out of bounds (%.2f,%.2f,%.2f,%.2f in)"
                                              % (sh.name, inch(sh.left), inch(sh.top), inch(sh.width), inch(sh.height))})
            except Exception:  # noqa: BLE001
                pass
            # L2 图片变形
            try:
                if sh.shape_type is not None and "PICTURE" in str(sh.shape_type).upper():
                    iw, ih = sh.image.size
                    shown = (sh.width / sh.height) if sh.height else 0
                    native = (iw / ih) if ih else 0
                    if native and abs(shown - native) / native > 0.05:
                        rec["issues"].append({"code": "L2", "detail": "%s aspect shown %.3f vs native %.3f (distort %.0f%%)"
                                              % (sh.name, shown, native, 100 * abs(shown - native) / native)})
            except Exception:  # noqa: BLE001
                pass
            # 文本相关
            if getattr(sh, "has_text_frame", False):
                tf = sh.text_frame
                txt = tf.text or ""
                low = txt.lower()
                for h in PLACEHOLDER_HINTS:
                    if h in low:
                        rec["issues"].append({"code": "L4", "detail": "%s leftover placeholder hint %r" % (sh.name, h)})
                is_title = (slide.shapes.title is not None and sh._element is slide.shapes.title._element)
                sizes = []
                for p in tf.paragraphs:
                    for r in p.runs:
                        if r.font.size is not None:
                            sizes.append(r.font.size.pt)
                        if r.font.name:
                            rec.setdefault("fonts", set())
                            rec["fonts"].add(r.font.name)
                if sizes:
                    if is_title:
                        title_size = max(title_size or 0, max(sizes))
                    elif sh.name not in ("EVIDENCE_FOOTER", "FIG_CAPTION"):
                        body_sizes.extend(sizes)
                # L3 溢出估计
                if txt.strip() and sh.width and sh.height:
                    fs = (max(sizes) if sizes else (title_size or 18)) or 18
                    cap_units = max(1.0, 144.0 * inch(sh.width) / max(6.0, fs))  # 0.5em/单位
                    lines = max(1, math.ceil(units(txt) / cap_units))
                    need_in = lines * fs * 1.2 / 72.0
                    if need_in > inch(sh.height) * 1.05:
                        rec["issues"].append({"code": "L3", "detail": "%s text may overflow: need %.2fin > box %.2fin (fs=%.0fpt, %d units)"
                                              % (sh.name, need_in, inch(sh.height), fs, units(txt))})
                if sh.name == "EVIDENCE_FOOTER" and sh.top is not None:
                    footers.append((i, sh.top, sh.left, sh.width))

        # L5 字号阶梯
        if title_size and body_sizes and max(body_sizes) > title_size:
            rec["issues"].append({"code": "L5", "detail": "body size %.0f > title size %.0f" % (max(body_sizes), title_size)})
        if body_sizes and min(body_sizes) < 12:
            rec["issues"].append({"code": "L5", "detail": "body run size %.0fpt < 12pt" % min(body_sizes)})
        if "fonts" in rec:
            rec["fonts"] = sorted(rec["fonts"])
        rep["per_slide"].append(rec)

    # L6 页脚一致性
    if len(footers) >= 2:
        tops = [f[1] for f in footers]
        lefts = [f[2] for f in footers]
        if (max(tops) - min(tops)) / EMU_IN > 0.05 or (max(lefts) - min(lefts)) / EMU_IN > 0.05:
            rep["findings"].append({"code": "L6", "detail": "EVIDENCE_FOOTER 位置跨页不一致: top range %.2f-%.2f in, left range %.2f-%.2f in"
                                    % (inch(min(tops)), inch(max(tops)), inch(min(lefts)), inch(max(lefts)))})

    all_issues = [it for r in rep["per_slide"] for it in r["issues"]]
    rep["slides"] = len(rep["per_slide"])
    rep["summary"] = {"total_issues": len(all_issues),
                      "by_code": {}, "severe": 0}
    for it in all_issues:
        rep["summary"]["by_code"][it["code"]] = rep["summary"]["by_code"].get(it["code"], 0) + 1
    for f in rep["findings"]:
        rep["summary"]["by_code"][f["code"]] = rep["summary"]["by_code"].get(f["code"], 0) + 1
    rep["summary"]["severe"] = sum(v for k, v in rep["summary"]["by_code"].items() if k in ("L1", "L2", "L4"))

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
        json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("layout_audit: slides=%d issues=%d by_code=%s severe=%d"
          % (rep["slides"], rep["summary"]["total_issues"], rep["summary"]["by_code"], rep["summary"]["severe"]))
    for r in rep["per_slide"]:
        for it in r["issues"][:3]:
            print("  - slide %d %s: %s" % (r["slide"], it["code"], it["detail"][:110]))
    for f in rep["findings"]:
        print("  - %s: %s" % (f["code"], f["detail"]))
    sys.exit(5 if rep["summary"]["severe"] else 0)


if __name__ == "__main__":
    main()
