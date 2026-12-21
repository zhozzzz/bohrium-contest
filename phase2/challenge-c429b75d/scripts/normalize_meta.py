#!/usr/bin/env python3
"""normalize_meta.py — 把平台/案例给的 meta.json 归一成 digitize.py 用的固定结构。

归一后的结构（写 meta_norm.json）:
{
  "x": {"label": "时间 (min)", "scale": "linear", "ticks": [0, 10, 20, 30]},
  "y": {"label": "吸光度 (a.u.)", "scale": "log" | "linear", "ticks": [0.1, 1, 10]},
  "series": [{"name": "对照", "color": "#1f77b4", "type": "line" | "bar"}]
}
容忍的写法（递归搜索，不挑 schema）:
  * 轴名: x_label/xLabel/xlabel/x轴/横轴/xtitle/x_axis.name …（y 同理）
  * 刻度: x_ticks/xticks/tick_labels/刻度 …（元素可为数字、数字串、{"value":…}）
  * 尺度: x_scale/yscale/y_type/轴类型…（含 log/对数 → log，否则 linear）
  * 系列: series/data_series/datasets/lines/bars（列表或 {名字: {...}}），
         每项取 name/label/名称、color/颜色、type/kind/类型（含 bar/柱/竖棒 → bar）
  * 颜色支持 #rgb/#rrggbb、rgb(r,g,b)、常见英文名与 tab:xxx
"""
import re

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
    out = {"x": {"label": "", "scale": "linear", "ticks": []},
           "y": {"label": "", "scale": "linear", "ticks": []}, "series": []}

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
                        break
        # 二次机会：ticks 在 axis 子字典里（key 无 x/y 前缀，但路径含 /x 或 /y）
        if not out[axis]["ticks"]:
            for kl, pp, v in items:
                if re.search(r"tick|刻度", kl) and isinstance(v, list) and ("/%s/" % axis) in pp:
                    t = parse_ticks(v)
                    if len(t) >= 2:
                        out[axis]["ticks"] = t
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

    if not out["x"]["ticks"]:
        warn.append("x ticks not found in meta")
    if not out["y"]["ticks"]:
        warn.append("y ticks not found in meta")
    if not out["series"]:
        warn.append("series list not found in meta")
    return out
