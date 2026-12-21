#!/usr/bin/env python3
"""case_brief.py — 读 /input/case.json + task.md，抽出：图稿清单 / 素材 / 样式要求 / 输出契约，并生成 figures_spec 草稿。

用法:
  python scripts/case_brief.py --input /input --out work/case_brief.json [--spec work/figures_spec.json]

原则：不假设字段名（案例 schema 可能不同）——按路径关键词（figure/fig/图、asset/素材/material、style/样式/palette/font/color）
递归收集；抽不出来的就留空并写进 `missing`，由 Agent 读 task.md 补。

输出的 case_brief.json:
  case_id, output_contract, figures[{id,title,desc,svg,labels,objects,node_count,orientation,mode}],
  assets[{id,name,path,object,desc,count}], style_requirements{colors:[..], fonts:[..], raw:[..]}, missing:[..]
并在 --spec 路径（默认 case_brief 同目录 figures_spec.json）写一份可编辑的草稿（已存在则不覆盖）。
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serieslib as sl  # noqa: E402

COLOR_WORDS = ["红", "蓝", "绿", "橙", "黄", "紫", "灰", "黑", "白", "red", "blue", "green", "orange", "yellow",
               "purple", "gray", "grey", "black", "white"]
FONT_HINTS = ["Arial", "Helvetica", "Times", "Calibri", "Verdana", "DejaVu", "宋体", "黑体", "微软雅黑",
              "思源", "Noto", "SimSun", "SimHei", "YaHei", "Source Han"]


def walk(obj, prefix=""):
    """生成 (path, key, value) 三元组，路径用点号连接。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = (prefix + "." + str(k)) if prefix else str(k)
            yield p, str(k), v
            yield from walk(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            p = "%s[%d]" % (prefix, i)
            yield p, "[%d]" % i, v
            yield from walk(v, p)


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


def norm_labels(v):
    out = []
    for x in as_list(v):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            s = sl.find_key(x, ["label", "name", "text", "title", "对象", "名称", "标签"])
            if s:
                out.append(str(s))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input", help="含 case.json / task.md 的目录（或直接给 case.json 路径）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--spec", default="")
    args = ap.parse_args()

    if os.path.isdir(args.input):
        case_path = os.path.join(args.input, "case.json")
        task_path = os.path.join(args.input, "task.md")
        base = args.input
    else:
        case_path = args.input
        task_path = os.path.join(os.path.dirname(args.input), "task.md")
        base = os.path.dirname(args.input)

    case = sl.read_json(case_path) if os.path.exists(case_path) else {}
    task = ""
    if os.path.exists(task_path):
        task = open(task_path, encoding="utf-8", errors="replace").read()

    brief = {"case_dir": os.path.abspath(base), "case_id": sl.find_key(case, ["case_id", "caseId", "id"], None),
             "output_contract": sl.find_key(case, ["output_contract", "outputContract"], None),
             "figures": [], "assets": [], "style_requirements": {"colors": [], "fonts": [], "raw": []},
             "missing": []}
    if brief["output_contract"] is None:
        oc = sl.deep_find(case, {"output_contract", "outputcontract"})
        brief["output_contract"] = oc[0] if oc else None

    # ---- 图稿 ----
    fig_raw = []
    for p, k, v in walk(case):
        kl = k.lower()
        if ("figure" in kl or "fig" == kl or "图稿" in kl or "图" in kl) and isinstance(v, list):
            fig_raw.extend(v)
    seen = set()
    for i, fr in enumerate(fig_raw):
        if isinstance(fr, str):
            fid = fr
            fig = {"id": fid, "title": "", "desc": "", "svg": None, "labels": [], "objects": [],
                   "node_count": None, "orientation": None}
        elif isinstance(fr, dict):
            fid = str(sl.find_key(fr, ["id", "figure_id", "figureId", "name", "fig_id", "编号", "名称"], "FIG%d" % (i + 1)))
            fig = {"id": fid,
                   "title": str(sl.find_key(fr, ["title", "caption", "标题"], "") or ""),
                   "desc": str(sl.find_key(fr, ["description", "desc", "spec", "summary", "说明", "描述"], "") or ""),
                   "svg": sl.find_key(fr, ["svg", "svg_path", "svgPath", "file", "path", "input", "input_svg", "source"], None),
                   "labels": norm_labels(sl.find_key(fr, ["required_labels", "labels", "label", "must_keep", "保留", "标签"], [])),
                   "objects": norm_labels(sl.find_key(fr, ["objects", "nodes", "对象", "elements"], [])),
                   "node_count": sl.find_key(fr, ["node_count", "nodeCount", "n_nodes", "节点数"], None),
                   "orientation": sl.find_key(fr, ["orientation", "direction", "layout", "方向", "布局"], None),
                   "action": sl.find_key(fr, ["action", "op", "operation", "状态", "action_type"], None),
                   "raw": fr}
            if not fig["labels"]:
                fig["labels"] = norm_labels(sl.find_key(fr, ["node_labels", "items", "级"], []))
        else:
            continue
        if fig["id"] in seen:
            continue
        seen.add(fig["id"])
        if fig["svg"]:
            fig["svg"] = sl.rel_or_abs(base, fig["svg"])
            fig["mode"] = "restyle" if os.path.exists(fig["svg"]) else "author"
        else:
            fig["mode"] = "author"
        brief["figures"].append(fig)

    # ---- 素材 ----
    asset_raw = []
    for p, k, v in walk(case):
        kl = k.lower()
        if ("asset" in kl or "素材" in kl or "material" in kl or "icon" in kl or "图标" in kl) and isinstance(v, list):
            asset_raw.extend(v)
    for i, a in enumerate(asset_raw):
        if isinstance(a, str):
            brief["assets"].append({"id": a, "name": a, "path": None, "object": a, "desc": "", "count": None})
        elif isinstance(a, dict):
            brief["assets"].append({
                "id": str(sl.find_key(a, ["id", "asset_id", "name", "编号", "名称"], "A%d" % (i + 1))),
                "name": str(sl.find_key(a, ["name", "title", "名称"], "") or ""),
                "path": sl.find_key(a, ["path", "file", "svg", "png", "src", "文件"], None),
                "object": str(sl.find_key(a, ["object", "for", "target", "对象", "对应对象"], "") or ""),
                "desc": str(sl.find_key(a, ["description", "desc", "说明", "usage", "用法"], "") or ""),
                "count": sl.find_key(a, ["count", "quantity", "数量"], None),
            })

    # ---- 样式要求（case 里的 style 类字段 + task.md 的颜色/字体词）----
    for p, k, v in walk(case):
        if "style" in k.lower() or "样式" in k or "palette" in k.lower() or "font" in k.lower() or "color" in k.lower():
            if isinstance(v, (str, list, dict)):
                s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
                if s not in brief["style_requirements"]["raw"] and len(str(s)) < 2000:
                    brief["style_requirements"]["raw"].append(str(v))
    blob = task + "\n" + json.dumps(case, ensure_ascii=False)
    found_colors = []
    for c in COLOR_WORDS:
        if c.isascii():
            if re.search(r"\b%s\b" % re.escape(c), blob, re.I) and c not in found_colors:
                found_colors.append(c)
        elif c in blob and c not in found_colors:
            found_colors.append(c)
    brief["style_requirements"]["colors"] = found_colors
    brief["style_requirements"]["fonts"] = sorted({f for f in FONT_HINTS if f.lower() in blob.lower()})

    if not brief["figures"]:
        brief["missing"].append("figures: case.json 里没找到图稿列表（读 task.md 后手工写 figures_spec.json）")
    if not brief["assets"]:
        brief["missing"].append("assets: 没找到素材列表（若案例无指定素材可忽略）")
    if not brief["output_contract"]:
        brief["missing"].append("output_contract: 未在 case.json 中找到，result.json 按默认字段写")

    sl.write_json(args.out, brief)

    spec_path = args.spec or os.path.join(os.path.dirname(os.path.abspath(args.out)), "figures_spec.json")
    if not os.path.exists(spec_path):
        spec = {"figures": []}
        for f in brief["figures"]:
            names = f["labels"] or f["objects"] or []
            nodes = [{"id": "n%d" % (i + 1), "object": nm, "label": nm} for i, nm in enumerate(names)]
            spec["figures"].append({"id": f["id"], "title": f["title"], "mode": f["mode"], "input_svg": f["svg"],
                                    "nodes": nodes, "edges": [], "required_labels": f["labels"] or names,
                                    "node_count": f["node_count"] if f["node_count"] is not None else (len(nodes) or None),
                                    "orientation": (str(f["orientation"]).lower() if f["orientation"] else None)})
        sl.write_json(spec_path, spec)
    print("case_brief: figures=%d assets=%d colors=%s fonts=%s missing=%d -> %s"
          % (len(brief["figures"]), len(brief["assets"]), brief["style_requirements"]["colors"],
             brief["style_requirements"]["fonts"], len(brief["missing"]), args.out))
    print("spec draft ->", spec_path)
    sys.exit(0)


if __name__ == "__main__":
    main()
