#!/usr/bin/env python3
"""chart_advisor.py — 读 case 问题、自动选列/选图、生成多面板 chart_plan.json。

保留显式覆盖：--x/--y/--hue 可强制第一面板；case question 的 x/y/hue/chart/method 优先。
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import input_resolver  # noqa: E402


CORR_RE = re.compile(r"相关|关联|correlat|relationship|linear|pearson|spearman|回归|\br\b|r值|线性")
GROUP_RE = re.compile(r"差异|比较|不同|显著|compare|differ|difference|anova|组间|vs\.?|versus|effect of|影响")
DIST_RE = re.compile(r"分布|distribution|hist|直方")
TREND_RE = re.compile(r"趋势|trend|随.*变化|over time|time course")


def label_for(col):
    if not col:
        return ""
    name = col.get("name", "")
    unit = col.get("unit") or ""
    base = col.get("base_name") or name
    return ("%s (%s)" % (base, unit)) if unit and unit not in base else name


def short_name(col):
    if not col:
        return ""
    base = col.get("base_name") or col.get("name", "")
    base = re.sub(r"\([^)]*\)", "", base)
    base = re.sub(r"\s+", " ", base).strip()
    base = re.sub(r"\s+in\s+cm$", "", base, flags=re.I)
    return base


def short_title(qtype, x, y, qtext):
    if qtype == "correlation":
        t = "%s vs %s" % (short_name(x), short_name(y))
    elif qtype in ("group", "auto") and x:
        t = "%s by %s" % (short_name(y), short_name(x))
    elif qtype == "distribution":
        t = "Distribution of %s" % short_name(y)
    else:
        t = "%s vs %s" % (short_name(y), short_name(x)) if x else short_name(y)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 47:
        t = t[:46] + "…"
    return t or (qtext[:40] + "…")


def numeric_cols(prof):
    return [c for c in prof["columns"] if c["dtype"] == "numeric"]


def groupable_cols(prof):
    out = [c for c in prof["columns"] if c["dtype"] == "categorical"]
    for c in prof["columns"]:
        if c["dtype"] == "numeric" and (c.get("unique") or 0) <= 12:
            out.append(c)
    return out


def pick_by_role(q, prof, explicit, fallback=None):
    if explicit:
        return input_resolver.find_column(explicit, prof)
    return fallback


def plan_one_panel(q, prof, idx, args):
    qtext = q.get("question", "")
    qid = q.get("id") or "Q%d" % (idx + 1)
    explicit_x = q.get("x")
    explicit_y = q.get("y")
    explicit_h = q.get("hue") or q.get("group_by") or q.get("color")
    # 第一面板支持命令行强制覆盖
    if idx == 0:
        explicit_x = args.x or explicit_x
        explicit_y = args.y or explicit_y
        explicit_h = args.hue or explicit_h
    explicit_chart = q.get("chart")
    qm = q.get("method") or q.get("stat_method") or ""
    mentions = input_resolver.mentioned_columns(qtext, prof)
    nums = numeric_cols(prof)
    groups = groupable_cols(prof)
    errors, warnings = [], []

    # ---------- 选列/选图 ----------
    chart = ""
    why = ""
    not_rec = []
    x = input_resolver.find_column(explicit_x, prof) if explicit_x else None
    y = input_resolver.find_column(explicit_y, prof) if explicit_y else None
    hue = input_resolver.find_column(explicit_h, prof) if explicit_h else None
    qtype = ""

    if explicit_chart:
        chart = explicit_chart
        qtype = "explicit"
    elif CORR_RE.search(qtext):
        qtype = "correlation"
        chart = "scatter"
        # 两个数值列；问题里提到的优先；否则前两个数值列
        mnum = [c for c in mentions if c["dtype"] == "numeric"]
        if not (x is not None and y is not None):
            if len(mnum) >= 2:
                x, y = mnum[0], mnum[1]
            elif len(mnum) == 1:
                y = mnum[0]
                x = next((c for c in nums if c is not y), None)
            else:
                x = nums[0] if nums else None
                y = nums[1] if len(nums) > 1 else None
        if hue is None:
            mcat = [c for c in mentions if c["dtype"] in ("categorical", "text")]
            hue = mcat[0] if mcat else None
    elif GROUP_RE.search(qtext):
        qtype = "group"
        # 分组列：提到的 categorical/低基数数值；否则第一个 categorical/低基数数值
        mcat = [c for c in mentions if c in groups]
        mnum = [c for c in mentions if c["dtype"] == "numeric" and c not in mcat]
        gx = next((c for c in mcat if c is not y), None)
        if gx is None:
            gx = next((c for c in groups if c is not y), None)
        if hue is None and y is not None:
            # 若明确指定 hue 缺失，不抢 x 的分组
            pass
        if y is None:
            # 目标：问题提到的 numeric 且不等于分组；否则优先 strength/生物量/花瓣/酒精，再最后一个 numeric
            target = None
            pref = ("strength", "抗压", "biomass", "生物量", "petal", "花瓣", "alcohol", "酒精", "flavanoids", "类黄酮", "proline", "脯氨酸")
            for c in mnum:
                if any(p.lower() in (c.get("name", "") + c.get("base_name", "")).lower() for p in pref):
                    target = c
                    break
            if target is None and mnum:
                target = mnum[-1]
            if target is None and nums:
                target = nums[-1]
            y = target
        x = gx
        chart = "bar"
        hue_eff = hue or q.get("hue")
        if hue_eff:
            chart = "grouped_bar"
        if x is not None and x.get("dtype") == "numeric":
            # 低基数数值变量当作分组（如 Age 3/7/14/28...）
            chart = "barh" if (x.get("unique") or 0) > 8 else chart
        if x is not None and (x.get("unique") or 0) > 8:
            chart = "barh"
        if hue and (x and (x.get("unique") or 0) <= 8) and (hue.get("unique") or 0) <= 4:
            chart = "grouped_bar"
        why = "问题要求比较不同组；用组均值 + 误差线 + 显著性检验，不用饼图/3D。"
    elif DIST_RE.search(qtext):
        qtype = "distribution"
        chart = "hist"
        y = y or (mentions[0] if mentions and mentions[0]["dtype"] == "numeric" else None) or (nums[0] if nums else None)
        x = None
        why = "问题要求分布；用直方图显示整体分布并标 n。"
    elif TREND_RE.search(qtext):
        qtype = "trend"
        chart = "line"
        y = y or next((c for c in nums if c is not x), None)
        x = x or next((c for c in prof["columns"] if c["dtype"] in ("datetime", "numeric")), None)
        why = "问题要求趋势/随时间变化；用折线 + 误差线。"
    else:
        # 没关键词：按结构自动
        if x is None:
            x = next((c for c in prof["columns"] if c["dtype"] in ("categorical", "datetime")), None)
        if y is None:
            y = next((c for c in nums if c is not x), None)
        if x is not None and x["dtype"] == "categorical":
            chart = "barh" if (x.get("unique") or 0) > 8 else "bar"
        elif x is not None and x["dtype"] == "datetime":
            chart = "line"
        elif x is not None and x["dtype"] == "numeric":
            chart = "line" if (x.get("unique") or 0) <= 12 else "scatter"
        else:
            chart = "hist"
            x = None
        if hue and x is not None:
            chart = "grouped_bar"
        qtype = "auto"
        why = "按列类型自动选择：分类/时间/数值 x 与数值 y 的结构化图型。"

    if y is None:
        errors.append("no numeric y column found for %s; pass --y or add question columns" % qid)
    if x is None and chart not in ("hist",):
        errors.append("no x/group column found for %s" % qid)
    if y is not None and y["dtype"] != "numeric":
        errors.append("y column %r in %s is %s, need numeric" % (y["name"], qid, y["dtype"]))
    if x is not None and x is y:
        errors.append("x and y are the same column for %s" % qid)

    if chart in ("bar", "barh", "grouped_bar", "heatmap"):
        not_rec = not_rec or ["pie（角度比较会夸大无序分类差异）", "3D 柱/堆叠柱（透视/比例难读）"]
    elif chart == "scatter":
        not_rec = not_rec or ["柱状图（连续 x 用柱会暗示离散）", "双轴（不同量纲易误导）"]
    elif chart == "line":
        not_rec = not_rec or ["并列柱（时间/连续趋势应连续）", "饼图"]
    elif chart == "hist":
        not_rec = not_rec or ["饼图（不适合连续分布）"]

    x_label = label_for(x) if x else ""
    y_label = label_for(y) if y else ""
    if chart == "hist":
        x_label = label_for(y) if y else "Value"
        y_label = "Count"
    title = short_title(qtype, x, y, qtext)

    return {"id": chr(ord("A") + idx), "question_id": qid, "question": qtext, "type": qtype,
            "chart": chart, "x": x["name"] if x else None, "y": y["name"] if y else None,
            "hue": hue["name"] if hue else None,
            "x_label": x_label, "y_label": y_label, "title": title,
            "why": why, "not_recommended": not_rec,
            "method_hint": qm, "errors": errors, "warnings": warnings,
            "error_bar": "sd", "annotate_n": True, "significance": chart in ("bar", "barh", "grouped_bar", "line"),
            "stats_method": qm or "auto"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True)
    ap.add_argument("--case", default="")
    ap.add_argument("--input", default="")
    ap.add_argument("--idx", type=int, default=0)
    ap.add_argument("--x", default="")
    ap.add_argument("--y", default="")
    ap.add_argument("--hue", default="")
    ap.add_argument("--question", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    raw = json.load(open(args.profile, encoding="utf-8-sig"))
    profs = raw.get("profiles") if isinstance(raw, dict) else raw
    prof = profs[args.idx]
    case, case_path = input_resolver.load_case(args.input, args.case)
    if not case and raw.get("case_id") if isinstance(raw, dict) else False:
        case = {"case_id": raw.get("case_id")}
    task_text = input_resolver.read_task_text(args.input, case)
    qs = input_resolver.parse_questions(case, task_text)
    if args.question:
        qs = [{"id": "Q1", "question": args.question}]
    panels = []
    for i, q in enumerate(qs):
        panels.append(plan_one_panel(q, prof, i, args))
    # 如果 case 显式提供 panels/figures，则覆盖对应设置
    explicit_panels = case.get("panels") or case.get("figures") if isinstance(case, dict) else None
    if isinstance(explicit_panels, list) and explicit_panels:
        for i, ep in enumerate(explicit_panels):
            if i >= len(panels) or not isinstance(ep, dict):
                continue
            for k in ("chart", "x", "y", "hue", "title", "method_hint", "question", "question_id", "significance"):
                if k in ep:
                    panels[i][k] = ep[k]
            if "chart" in ep:
                panels[i]["type"] = "explicit"
    if len(panels) > 6:
        panels = panels[:6]

    errors = []
    for p in panels:
        errors += p.get("errors", [])
    width = 85 if len(panels) == 1 else 190
    height = 65 if len(panels) > 1 else 60
    plan = {"dataset": prof["path"], "data_file": prof.get("data_file"),
            "table": prof.get("table"), "query": prof.get("query"),
            "tables": prof.get("tables", []), "table_selection": prof.get("table_selection"),
            "headerless": prof.get("headerless"), "header_source": prof.get("header_source"),
            "case_id": case.get("case_id") or case.get("id") if isinstance(case, dict) else None,
            "case_path": case_path, "n_rows": prof["n_rows"], "panels": panels,
            "chart": panels[0].get("chart") if panels else None,
            "x": panels[0].get("x") if panels else None,
            "y": panels[0].get("y") if panels else None,
            "hue": panels[0].get("hue") if panels else None,
            "x_label": panels[0].get("x_label") if panels else "",
            "y_label": panels[0].get("y_label") if panels else "",
            "title": case.get("title") or "科研数据可视化" if isinstance(case, dict) else "科研数据可视化",
            "agg": "mean", "error": "sd", "annotate_n": True, "palette": "okabe-ito",
            "formats": ["png", "pdf"], "dpi": 300, "width_mm": width, "height_mm": height,
            "why": "；".join(p.get("why", "") for p in panels),
            "not_recommended": sorted({x for p in panels for x in p.get("not_recommended", [])}),
            "errors": errors, "warnings": [], "caption_template": "",
            "statistics": "auto: 2组→Welch t / Mann-Whitney；≥3组→ANOVA/Welch ANOVA/Kruskal-Wallis + Holm 两两比较；相关→Pearson+Spearman"}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    json.dump(plan, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if errors:
        print("chart_advisor: ERROR", errors)
        sys.exit(4)
    print("chart_advisor: panels=%d charts=%s width=%dmm dpi=%d" % (
        len(panels), [p["chart"] for p in panels], width, plan["dpi"]))
    for p in panels:
        print("  %s %s x=%s y=%s hue=%s" % (p["id"], p["chart"], p["x"], p["y"], p["hue"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
