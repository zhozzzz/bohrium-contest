#!/usr/bin/env python3
"""render_plan.py — 把 plan.json 渲染成评审可读的 plan.md（科学论证 + 依据/风险/确认 + 核算）。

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


def _texts(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x) for x in v if str(x).strip()]
    if isinstance(v, dict):
        return [json.dumps(v, ensure_ascii=False)]
    s = str(v)
    return [s] if s.strip() else []


def _block(v, indent="  "):
    return str(v or "").replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\n" + indent)


def _num(v, d="—"):
    if v is None:
        return d
    try:
        return ("%.2f" % float(v)) if abs(float(v) - round(float(v))) > 1e-9 else ("%.0f" % float(v))
    except Exception:  # noqa: BLE001
        return str(v)


def _margin(total, cap, unit=""):
    if cap is None:
        return "未提供上限"
    d = float(cap) - float(total)
    suffix = (" " + unit) if unit else ""
    return ("余量 %.2f%s" % (d, suffix)) if d >= -1e-9 else ("超限 %.2f%s" % (-d, suffix))


def render(plan, rep):
    L = []
    a = L.append
    st = (rep or {}).get("stats", {}) if rep else {}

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

    notes = _texts(plan.get("notes"))
    if notes:
        a("## 0. 设计说明与局限（Agent 科学论证）")
        a("")
        for i, n in enumerate(notes, 1):
            if len(notes) > 1:
                a("### 0.%d" % i)
                a("")
            a(n)
            a("")

    a("## 1. 假设（可检验 + 否证条件）")
    a("")
    a("| 编号 | 假设 | 怎么检验 | 什么结果算否定 | 涉及变量 |")
    a("|---|---|---|---|---|")
    for h in plan.get("hypotheses", []):
        a("| %s | %s | %s | %s | %s |" % (_t(h.get("id")), _t(h.get("statement")), _t(h.get("test")),
                                         _t(h.get("falsified_if")), _t(", ".join(h.get("variables") or []))))
    a("")

    a("## 2. 变量（角色 / 操作定义 / 测量 / 单位 / 水平与区间）")
    a("")
    a("| 变量 | 角色 | 操作定义 | 测量方式 | 单位 | levels | range |")
    a("|---|---|---|---|---|---|---|")
    for v in plan.get("variables", []):
        a("| %s | %s | %s | %s | %s | %s | %s |" % (
            _t(v.get("name")), _t(v.get("role")), _t(v.get("op_def")), _t(v.get("measure")),
            _t(v.get("unit")), _t(v.get("levels")), _t(v.get("range"))))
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

    a("## 4. 步骤（时长 / 依赖 / 设备 / 材料 / 参数 / 可选与替代）")
    a("")
    a("| 步骤 | 名称 | 时长(min) | 依赖 | 设备 | 材料 | 参数 | 可选/替代 |")
    a("|---|---|---|---|---|---|---|---|")
    for s in plan.get("steps", []):
        pm = "; ".join("%s=%s" % (k, v) for k, v in (s.get("params") or {}).items())
        oa = []
        if s.get("optional"):
            oa.append("optional")
        if s.get("alternatives"):
            oa.append("替代：" + str(s.get("alternatives")))
        a("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            _t(s.get("id")), _t(s.get("name")), _t(s.get("duration_min")),
            _t(", ".join(s.get("depends_on") or []) or "—"),
            _t(", ".join(s.get("equipment") or []) or "—"),
            _t(", ".join(s.get("materials") or []) or "—"), _t(pm), _t("; ".join(oa))))
    step_notes = [s for s in plan.get("steps", []) if _texts(s.get("notes")) or _texts(s.get("rationale"))]
    if step_notes:
        a("")
        a("### 4.1 步骤说明与设计理由")
        a("")
        for s in step_notes:
            parts = []
            if _texts(s.get("notes")):
                parts.append("说明：" + _block("；".join(_texts(s.get("notes")))))
            if _texts(s.get("rationale")):
                parts.append("理由：" + _block("；".join(_texts(s.get("rationale")))))
            a("- **%s %s**：%s" % (_t(s.get("id")), _t(s.get("name")), "；".join(parts)))
    a("")

    a("## 5. 设备与材料（规格 / 量程 / 占用 / 消耗 / 单价 / 替代）")
    a("")
    if plan.get("equipment"):
        a("| 设备ID | 设备 | 型号 | 量程 | 已占用(min) | 替代项 | 替代对象 |")
        a("|---|---|---|---|---|---|---|")
        for e in plan.get("equipment", []):
            a("| %s | %s | %s | %s | %s | %s | %s |" % (
                _t(e.get("id")), _t(e.get("name")), _t(e.get("model")), _t(e.get("range")),
                _t(e.get("booked_min")), _t(e.get("alternatives")), _t(e.get("alternative_for"))))
        a("")
    if plan.get("materials"):
        b = planlib.budget(plan)
        a("| 材料ID | 材料 | 规格 | 数量 | 单位 | 单价 | 小计 | 替代 |")
        a("|---|---|---|---|---|---|---|---|")
        for it in b["items"]:
            raw = next((m for m in plan["materials"] if (m.get("name") or m.get("id")) == it["name"]), {})
            a("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                _t(raw.get("id")), _t(it["name"]), _t(raw.get("spec")), _t(it["qty"]), _t(it["unit"]),
                _t(it["unit_price"]), _t(round(it["cost"], 2)), _t(raw.get("alternatives"))))
        a("| **合计** | | | | | | **%s** %s |" % (_t(round(b["total"], 2)),
                                                       plan.get("budget", {}).get("currency", "")))
        a("")

    a("## 6. 关键参数（区间 / 设定值 / 依据）")
    a("")
    a("| 参数 | 单位 | 允许区间 | 设定值 | 依据 |")
    a("|---|---|---|---|---|")
    for p in plan.get("parameters", []):
        a("| %s | %s | %s | %s | %s |" % (_t(p.get("name")), _t(p.get("unit")), _t(p.get("range")),
                                           _t(p.get("setpoint")), _t(p.get("basis"))))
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

    a("## 9. 确认项与假设前提")
    a("")
    a("### 9.1 确认项（安全 / 伦理 / 设备排期 / 专家）")
    a("")
    if plan.get("confirmations"):
        for c in plan.get("confirmations", []):
            a("- [%s] %s —— %s" % (_t(c.get("type")), _t(c.get("item")), _t(c.get("why"))))
    else:
        a("- 无待确认事项")
    a("")
    a("### 9.2 假设前提（未确认条件）")
    a("")
    if plan.get("assumptions"):
        for s in plan.get("assumptions", []):
            a("- %s" % _t(s))
    else:
        a("- 无额外假设前提")
    a("")

    a("## 10. 依据来源")
    a("")
    a("| 来源 | 定位 | 支持什么 |")
    a("|---|---|---|")
    for s in plan.get("sources", []):
        a("| %s | %s | %s |" % (_t(s.get("ref")), _t(s.get("locator")), _t(s.get("supports"))))
    a("")

    # 11 资源核算：数值 + 上限 + 余量/公式（用 planlib/check 的真值）
    a("## 11. 资源核算（预算 / 关键路径 / booking）")
    a("")
    try:
        bplan = planlib.budget(plan)
        total = st.get("budget_total", bplan["total"])
    except Exception:  # noqa: BLE001
        total = st.get("budget_total")
    cap = st.get("budget_cap")
    if cap is None and not rep:
        cap = plan.get("budget", {}).get("cap")
    cur = plan.get("budget", {}).get("currency", "") or st.get("currency", "")
    a("- **预算**：总预算 **%s** / 上限 **%s** %s（%s）。核算公式：`Σ(数量 × 单价)`；逐项 qty×unit_price 见 §5。"
      % (_num(total), _num(cap), cur, _margin(total, cap, cur)))
    try:
        sch = planlib.schedule(plan)
        ttotal = st.get("schedule_total_min", sch["total_min"])
    except Exception:  # noqa: BLE001
        ttotal = st.get("schedule_total_min")
    tlimit = st.get("time_limit_min") if rep else None
    a("- **时间**：关键路径 **%s min** / 上限 **%s min**（%s）。核算公式：按 `depends_on` 求最长路径，**不是**所有步骤时长简单相加。"
      % (_num(ttotal), _num(tlimit), _margin(ttotal, tlimit, "min")))
    a("")
    booking = st.get("booking") if rep else None
    if booking is None:
        try:
            booking = planlib.booking_details(plan, {})
        except Exception:  # noqa: BLE001
            booking = []
    if booking:
        a("| 设备 | 占用(min) | 上限(min) | 余量/超限 | 状态 |")
        a("|---|---|---|---|---|")
        for x in booking:
            used, bcap = x.get("used_min"), x.get("cap_min")
            if bcap is None:
                status, margin = "无契约上限", "—"
            elif x.get("over"):
                status, margin = "❌ 超限", _margin(used, bcap, "min")
            else:
                status, margin = "✅ 可行", _margin(used, bcap, "min")
            a("| %s | %s | %s | %s | %s |" % (_t(x.get("equipment")), _num(used), _num(bcap), margin, status))
        a("")
        a("booking 占用公式：步骤 `duration_min` 之和（若 plan 显式给 `booked_min` 则用其值）；上限来自 organizer booking 契约。")
    else:
        a("- **booking**：无设备/契约记录可核算。")
    a("")

    if plan.get("uncertainty") or plan.get("constraints"):
        a("## 12. 不确定性、约束与适用边界")
        a("")
        if plan.get("uncertainty"):
            a("### 12.1 不确定性")
            a("")
            for x in _texts(plan.get("uncertainty")):
                a("- %s" % x)
            a("")
        if plan.get("constraints"):
            a("### 12.2 已知约束")
            a("")
            for x in _texts(plan.get("constraints")):
                a("- %s" % x)
            a("")

    a("## 13. 修订与变更记录")
    a("")
    if plan.get("revision"):
        a("| 字段 | 旧值 | 新值 | 原因 | 来源 | 影响 |")
        a("|---|---|---|---|---|---|")
        for x in plan.get("revision", []):
            a("| %s | %s | %s | %s | %s | %s |" % (
                _t(x.get("field")), _t(x.get("old")), _t(x.get("new")), _t(x.get("reason")),
                _t(x.get("source")), _t(x.get("impact"))))
    else:
        a("- 本版无参数/契约修订记录。")
    if plan.get("change_log"):
        a("")
        a("### 13.1 变更日志")
        a("")
        for x in _texts(plan.get("change_log")):
            a("- %s" % x)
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
