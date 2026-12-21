#!/usr/bin/env python3
"""chart_advisor.py — 按数据结构给图型建议 + 出一份可执行的出图计划（chart_plan.json）。

用法:
  python scripts/chart_advisor.py --profile work/profile.json --x 组别 --y 响应 [--hue 性别] \
      --out work/chart_plan.json [--question "处理对响应的影响"] [--table T] [--idx 0]

不给 --x/--y 时自动推断（第一条 categorical 作 x / 第一条 numeric 作 y）。

规则（写进 assets/chart_rules.md）:
  * 分类 x（≤8 类）+ 数值 y → bar（均值 ± SD，标 n）；>8 类 → barh（排序），不用饼图/多色
  * 分类 x + 分类 hue（≤8×4）→ grouped_bar；否则 → heatmap（组均值）
  * 时间型 x + 数值 y → line；数值 x（≤12 唯一值）→ line，否则 scatter
  * 只有数值 y → hist（分布）
输出 chart_plan.json：chart / x / y / hue / agg / error / labels / palette / 尺寸 / dpi / 格式 / caption 模板 / why / not_recommended
"""
import argparse
import json
import os
import sys


def find_col(prof, name):
    for c in prof["columns"]:
        if c["name"] == name:
            return c
    # 允许用去掉单位后的名字匹配
    for c in prof["columns"]:
        if c.get("base_name") == name or c["name"].strip().lower() == str(name).strip().lower():
            return c
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True)
    ap.add_argument("--idx", type=int, default=0)
    ap.add_argument("--x", default="")
    ap.add_argument("--y", default="")
    ap.add_argument("--hue", default="")
    ap.add_argument("--question", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    profs = json.load(open(args.profile, encoding="utf-8-sig"))
    prof = profs[args.idx]
    cols = prof["columns"]

    cat = [c for c in cols if c["dtype"] == "categorical"]
    num = [c for c in cols if c["dtype"] == "numeric"]
    dtc = [c for c in cols if c["dtype"] == "datetime"]

    x = find_col(prof, args.x) if args.x else (cat[0] if cat else (dtc[0] if dtc else (num[0] if num else None)))
    y = find_col(prof, args.y) if args.y else next((c for c in num if c is not x), None)
    hue = find_col(prof, args.hue) if args.hue else None

    errors, warnings = [], []
    if y is None:
        errors.append("no numeric y column found; pass --y explicitly")
    if y is not None and y["dtype"] != "numeric":
        errors.append("y column %r is %s, need numeric" % (y["name"], y["dtype"]))
    if x is None:
        errors.append("no x column found; pass --x explicitly")

    plan = {"dataset": prof["path"], "table": prof.get("table"), "n_rows": prof["n_rows"],
            "question": args.question, "x": x["name"] if x else None, "y": y["name"] if y else None,
            "hue": hue["name"] if hue else None, "agg": "mean", "error": "sd",
            "annotate_n": True, "palette": "okabe-ito",
            "formats": ["png", "pdf"], "dpi": 300, "width_mm": 85, "height_mm": 60,
            "why": "", "not_recommended": [], "caption_template": "", "errors": errors, "warnings": warnings}
    if errors:
        json.dump(plan, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("chart_advisor: ERROR", errors)
        sys.exit(4)

    xd = x["dtype"]
    nx = x["unique"] if xd == "categorical" else None
    nh = hue["unique"] if hue else None

    if xd == "categorical" and hue is None:
        if nx <= 8:
            chart = "bar"
            why = "分类 x（%d 类）+ 数值 y：用长度比较组均值，误差线给 SD，柱上标 n。" % nx
        else:
            chart = "barh"
            why = "分类 x 有 %d 类（>8）：改横向条形并排序，避免标签重叠与颜色堆叠。" % nx
        not_rec = ["pie（角度比较无序分类会夸大差异）", "3D 柱（透视扭曲长度）"]
    elif xd == "categorical" and hue is not None:
        if (nx or 0) <= 8 and (nh or 0) <= 4:
            chart = "grouped_bar"
            why = "分类 x × 分类 hue（%d×%d）：分组柱，同一视觉通道比较组间。" % (nx, nh)
        else:
            chart = "heatmap"
            why = "分类组合 %d×%d 过大：改热图（组均值），色标给定量范围。" % (nx, nh)
        not_rec = ["堆叠柱（难以读出绝对值）", "双轴（量纲不同易误导）"]
    elif xd == "datetime":
        chart = "line"
        why = "时间型 x + 数值 y：折线表达趋势，不加入面积或平滑。"
        not_rec = ["并列柱（时间序列应连续）", "饼图"]
    else:  # numeric x
        if (x["unique"] or 0) <= 12:
            chart = "line"
            why = "数值 x 只有 %d 个离散水平：折线表达变化。" % x["unique"]
        else:
            chart = "scatter"
            why = "数值 x（%d 个不同取值）+ 数值 y：散点看关联，可加秩相关（Spearman）说明。" % x["unique"]
        not_rec = ["柱状图（连续 x 用柱会暗示离散）", "百分比堆积（扭曲分布）"]
    plan["chart"] = chart
    plan["not_recommended"] = not_rec
    plan["why"] = why

    # 轴标目与单位
    ylabel = y["name"] if not y.get("unit") else "%s (%s)" % (y.get("base_name") or y["name"], y["unit"])
    xlabel = x["name"] if not x.get("unit") else "%s (%s)" % (x.get("base_name") or x["name"], x["unit"])
    plan["x_label"] = xlabel
    plan["y_label"] = ylabel
    plan["title"] = args.question or ("%s vs %s" % (y["name"], x["name"]))

    # 冒烟估计：类别太大时加宽画布
    if xd == "categorical" and (nx or 0) > 4:
        plan["width_mm"] = 120
    if chart == "grouped_bar":
        plan["width_mm"] = 120
    plan["caption_template"] = (
        "%s 随 %s 的分布。柱高/点为均值，误差线为 %s（%s），n = 每组样本数（见柱上标注）；"
        "未做推断统计，仅描述性汇总。数据来源：%s%s。"
        % (y["name"], x["name"], "标准差", "SD", os.path.basename(prof["path"]),
           (" / table " + prof["table"]) if prof.get("table") else ""))
    plan["notes"] = ("missing values are dropped pairwise for the plotted columns; "
                     "see profile.json for per-column missing counts")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    json.dump(plan, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("chart_advisor: chart=%s x=%s y=%s hue=%s width=%dmm dpi=%d" % (
        chart, plan["x"], plan["y"], plan["hue"], plan["width_mm"], plan["dpi"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
