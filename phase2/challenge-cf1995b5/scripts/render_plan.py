#!/usr/bin/env python3
"""render_plan.py — 把 plan.json 渲染成人读的 plan.md（实验方案 + 依据与风险 + 确认项）。

用法: python scripts/render_plan.py --plan plan.json [--check check.json] --out plan.md
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import planlib  # noqa: E402


def _t(v, d="—"):
    if v is None or v == "":
        return d
    if isinstance(v, float):
        return ("%.4g" % v)
    return str(v).replace("|", "\\|").replace("\n", " ")


def render(plan, rep):
    L = []
    a = L.append
    a("# 实验方案：%s" % (_t(plan.get("title"), "未命名")))
    a("")
    if plan.get("case_id"):
        a("- case_id：`%s`" % plan["case_id"])
    if plan.get("objective"):
        a("- 研究目标：%s" % plan["objective"])
    if plan.get("version"):
        a("- 版本：`%s`" % plan["version"])
    if plan.get("based_on"):
        a("- 基于：`%s`" % plan["based_on"])
    if rep:
        st = rep.get("stats", {})
        a("- 自检：**%s**（errors %d / warnings %d）；关键路径 %s min，预算 %s %s"
          % ("PASS" if rep.get("ok") else "FAIL", len(rep.get("errors", [])), len(rep.get("warnings", [])),
             st.get("schedule_total_min"), st.get("budget_total"), plan.get("budget", {}).get("currency", "")))
        for e in rep.get("errors", []):
            a("  - ❌ %s" % e)
        for w in rep.get("warnings", []):
            a("  - ⚠️ %s" % w)
        for s in rep.get("suggestions", []):
            a("  - 🔧 %s" % s)
    a("")

    if plan.get("revision"):
        a("## 0. 版本修订记录（旧值 → 新值 / 原因 / 来源 / 影响）")
        a("")
        a("| 字段 | 旧值 | 新值 | 原因 | 来源 | 影响 |")
        a("|---|---|---|---|---|---|")
        for x in plan.get("revision", []):
            a("| %s | %s | %s | %s | %s | %s |" % (
                _t(x.get("field")), _t(x.get("old")), _t(x.get("new")), _t(x.get("reason")),
                _t(x.get("source")), _t(x.get("impact"))))
        a("")

    a("## 1. 假设（可检验 + 否证条件）")
    a("")
    a("| 编号 | 假设 | 怎么检验 | 什么结果算否定 | 涉及变量 |")
    a("|---|---|---|---|---|")
    for h in plan.get("hypotheses", []):
        a("| %s | %s | %s | %s | %s |" % (_t(h.get("id")), _t(h.get("statement")), _t(h.get("test")),
                                         _t(h.get("falsified_if")), _t(", ".join(h.get("variables") or []))))
    a("")

    a("## 2. 变量（角色 / 操作定义 / 测量 / 单位）")
    a("")
    a("| 变量 | 角色 | 操作定义 | 测量方式 | 单位 | 水平/区间 |")
    a("|---|---|---|---|---|---|")
    for v in plan.get("variables", []):
        lv = v.get("levels") or v.get("range")
        a("| %s | %s | %s | %s | %s | %s |" % (_t(v.get("name")), _t(v.get("role")), _t(v.get("op_def")),
                                               _t(v.get("measure")), _t(v.get("unit")), _t(lv)))
    a("")

    a("## 3. 对照与分组")
    a("")
    a("| 对照 | 类型 | 排除什么混杂 | n |")
    a("|---|---|---|---|")
    for c in plan.get("controls", []):
        a("| %s | %s | %s | %s |" % (_t(c.get("name")), _t(c.get("type")), _t(c.get("excludes")), _t(c.get("n"))))
    if plan.get("groups"):
        a("")
        a("| 组 | 条件 | n |")
        a("|---|---|---|")
        for g in plan.get("groups", []):
            a("| %s | %s | %s |" % (_t(g.get("name")), _t(g.get("condition")), _t(g.get("n"))))
    a("")

    a("## 4. 步骤（时长 / 依赖 / 设备 / 材料 / 参数）")
    a("")
    a("| 步骤 | 名称 | 时长(min) | 依赖 | 设备 | 材料 | 参数 |")
    a("|---|---|---|---|---|---|---|")
    for s in plan.get("steps", []):
        pm = "; ".join("%s=%s" % (k, v) for k, v in (s.get("params") or {}).items())
        a("| %s | %s | %s | %s | %s | %s | %s |" % (_t(s.get("id")), _t(s.get("name")), _t(s.get("duration_min")),
                                                   _t(", ".join(s.get("depends_on") or []) or "—"),
                                                   _t(", ".join(s.get("equipment") or []) or "—"),
                                                   _t(", ".join(s.get("materials") or []) or "—"), _t(pm)))
    a("")

    a("## 5. 设备与材料（规格 / 量程 / 消耗 / 单价）")
    a("")
    if plan.get("equipment"):
        a("| 设备 | 型号 | 量程 | 替代 |")
        a("|---|---|---|---|")
        for e in plan.get("equipment", []):
            a("| %s | %s | %s | %s |" % (_t(e.get("name")), _t(e.get("model")), _t(e.get("range")), _t(e.get("alternatives"))))
        a("")
    if plan.get("materials"):
        b = planlib.budget(plan)
        a("| 材料 | 规格 | 数量 | 单位 | 单价 | 小计 |")
        a("|---|---|---|---|---|---|")
        for it in b["items"]:
            a("| %s | %s | %s | %s | %s | %s |" % (_t(it["name"]), _t(next((m.get("spec") for m in plan["materials"] if (m.get("name") or m.get("id")) == it["name"]), "")),
                                                  _t(it["qty"]), _t(it["unit"]), _t(it["unit_price"]), _t(round(it["cost"], 2))))
        a("| **合计** | | | | | **%s** %s |" % (_t(round(b["total"], 2)), plan.get("budget", {}).get("currency", "")))
        a("")

    a("## 6. 关键参数（区间 / 设定值 / 依据）")
    a("")
    a("| 参数 | 单位 | 允许区间 | 设定值 | 依据 |")
    a("|---|---|---|---|---|")
    for p in plan.get("parameters", []):
        a("| %s | %s | %s | %s | %s |" % (_t(p.get("name")), _t(p.get("unit")), _t(p.get("range")), _t(p.get("setpoint")), _t(p.get("basis"))))
    a("")

    a("## 7. 判读标准")
    a("")
    a("| 指标 | 方法 | 时间点 | 判据 | 判定规则 |")
    a("|---|---|---|---|---|")
    for r in plan.get("readouts", []):
        a("| %s | %s | %s | %s | %s |" % (_t(r.get("variable")), _t(r.get("method")), _t(r.get("timepoint")),
                                           _t(r.get("criterion")), _t(r.get("decision_rule"))))
    a("")

    a("## 8. 风险与异常处置")
    a("")
    a("| 编号 | 失败模式 | 观察信号 | 阈值 | 处置 | 替代路径 | 止损点 |")
    a("|---|---|---|---|---|---|---|")
    for r in plan.get("risks", []):
        a("| %s | %s | %s | %s | %s | %s | %s |" % (_t(r.get("id")), _t(r.get("mode")), _t(r.get("signal")),
                                                   _t(r.get("threshold")), _t(r.get("mitigation")),
                                                   _t(r.get("fallback")), _t(r.get("stop_loss"))))
    a("")

    a("## 9. 确认项（安全 / 伦理 / 设备排期 / 专家）与假设前提")
    a("")
    for c in plan.get("confirmations", []):
        a("- [%s] %s —— %s" % (_t(c.get("type")), _t(c.get("item")), _t(c.get("why"))))
    for s in plan.get("assumptions", []):
        a("- 假设前提：%s" % _t(s))
    a("")

    a("## 10. 依据来源")
    a("")
    a("| 来源 | 定位 | 支持什么 |")
    a("|---|---|---|")
    for s in plan.get("sources", []):
        a("| %s | %s | %s |" % (_t(s.get("ref")), _t(s.get("locator")), _t(s.get("supports"))))
    a("")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--check", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    plan = planlib.normalize_plan(planlib.load_json(args.plan))
    rep = json.load(open(args.check, encoding="utf-8")) if args.check and os.path.exists(args.check) else None
    md = render(plan, rep)
    open(args.out, "w", encoding="utf-8", newline="\n").write(md)
    print("render_plan: %s (%d chars)" % (args.out, len(md)))


if __name__ == "__main__":
    main()
