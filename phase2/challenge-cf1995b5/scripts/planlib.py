#!/usr/bin/env python3
"""planlib.py — 实验方案（plan.json）的归一、排期/预算/booking、检查（V1–V12+BOOKING）、
候选版本解包/排序、材料/契约读取、确定性修订与变更记录。

被 run.py / check_plan.py 调用；也可直接 `python scripts/planlib.py --help` 看函数清单（见文件末尾）。
schema 以 SKILL.md 与 assets/plan_schema.json 为准；归一器容忍中英文与常见别名。
"""
import copy
import hashlib
import json
import math
import os
import re


PLAN_WRAPPER_KEYS = ("plan", "content", "draft", "方案")
PLAN_BODY_KEYS = ("hypotheses", "variables", "controls", "steps", "parameters", "readouts", "risks")
MAX_MATERIAL_BYTES = 2_000_000
MAX_MATERIAL_FILES = 40

# ----------------------------------------------------------------- 读 / 挖
def load_json(p):
    return json.load(open(p, encoding="utf-8-sig"))


def dig(obj, path="", out=None):
    """递归展开 → [(key_lower, path, value)]。"""
    if out is None:
        out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).strip().lower()
            pp = path + "/" + kl
            out.append((kl, pp, v))
            dig(v, pp, out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            dig(v, path + "[]", out)
    return out


def _get(d, *names, default=None):
    if not isinstance(d, dict):
        return default
    low = {str(k).strip().lower(): v for k, v in d.items()}
    for n in names:
        if n.lower() in low:
            return low[n.lower()]
    return default


def num(v, default=None):
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:\.\d+)?", v.replace(",", ""))
        return float(m.group(0)) if m else default
    return default


# ----------------------------------------------------------------- 归一
def _list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _as_list_of_dict(v):
    if isinstance(v, dict):
        # {名字: {...}} 映射 → 补 name
        out = []
        for k, x in v.items():
            if isinstance(x, dict):
                d = dict(x)
                d.setdefault("name", k)
                out.append(d)
        return out
    return [x for x in _list(v) if isinstance(x, dict)]


def _norm_revision(x):
    if isinstance(x, dict):
        return {
            "field": _get(x, "field", "path", "参数", "旧字段", default=""),
            "old": _get(x, "old", "from", "旧值", default=""),
            "new": _get(x, "new", "to", "新值", default=""),
            "reason": _get(x, "reason", "why", "原因", default=""),
            "source": _get(x, "source", "basis", "依据", "来源", default=""),
            "impact": _get(x, "impact", "effect", "影响", default=""),
        }
    return {"field": "", "old": "", "new": "", "reason": str(x), "source": "", "impact": ""}


def unwrap_candidate(raw):
    """解开 {version/id, plan/content/draft} 包装；返回 (plan_dict, wrapper_meta)。"""
    meta = {}
    cur = raw
    for _ in range(3):
        if not isinstance(cur, dict):
            break
        inner = None
        for wk in PLAN_WRAPPER_KEYS:
            cand = _get(cur, wk)
            if isinstance(cand, dict) and any(_get(cand, bk) is not None for bk in PLAN_BODY_KEYS):
                inner = cand
                break
        if inner is None:
            break
        outer_id = _get(cur, "id", "candidate_id", "方案编号")
        outer_v = _get(cur, "version", "version_id", "plan_version", "版本") or outer_id
        outer_title = _get(cur, "title", "name", "标题", "方案名")
        if outer_v is not None and meta.get("version") is None:
            meta["version"] = outer_v
        if outer_id is not None and meta.get("candidate_id") is None:
            meta["candidate_id"] = outer_id
        if outer_title is not None and meta.get("title") is None:
            meta["title"] = outer_title
        cur = inner
    return cur, meta


def normalize_plan(raw, case_id=None):
    """把任意写法的候选方案 dict 归一到 canonical plan。"""
    raw, wm = unwrap_candidate(raw)
    if not isinstance(raw, dict):
        raw = {}
    g = lambda *names, default=None: _get(raw, *names, default=default)
    plan = {
        "case_id": g("case_id", "方案编号") or case_id or g("id"),
        "candidate_id": g("candidate_id", "id", "方案编号", default=wm.get("candidate_id", "")),
        "version": g("version", "version_id", "plan_version", "版本",
                     default=wm.get("version", "") or g("candidate_id", "id", "方案编号", default="")),
        "based_on": g("based_on", "parent", "derived_from", "from_version", default=""),
        "title": g("title", "name", "label", "version", "标题", "方案名", default=wm.get("title", "")),
        "objective": g("objective", "goal", "aim", "目标", "研究目标", default=""),
        "hypotheses": [], "variables": [], "controls": [], "groups": [], "steps": [],
        "equipment": [], "materials": [], "parameters": [], "readouts": [], "risks": [],
        "sources": [], "confirmations": [], "assumptions": [], "constraints": [],
        "budget": {"currency": g("currency", default="CNY"), "cap": None},
        "notes": g("notes", "description", "说明", default=""),
        "uncertainty": [], "revision": [], "change_log": [],
    }
    for x in _list(g("uncertainty", "uncertainties", "不确定性", "不确定", default=[])):
        if isinstance(x, str) and x.strip():
            plan["uncertainty"].append(x.strip())
    for x in _list(g("revision", "revisions", "changes", "修订", default=[])):
        plan["revision"].append(_norm_revision(x))
    for x in _list(g("change_log", "changelog", "修改日志", default=[])):
        plan["change_log"].append(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False))
    # hypotheses
    for h in _as_list_of_dict(g("hypotheses", "hypothesis", "假设")):
        plan["hypotheses"].append({
            "id": _get(h, "id", "编号", default=""),
            "statement": _get(h, "statement", "text", "hypothesis", "陈述", "内容", default=""),
            "test": _get(h, "test", "检验", "how", default=""),
            "falsified_if": _get(h, "falsified_if", "falsify", "否证", "否定条件", default=""),
            "variables": _list(_get(h, "variables", "变量", default=[])),
        })
    # variables
    for v in _as_list_of_dict(g("variables", "variable", "变量")):
        lv = _get(v, "levels", "values", "取值", "梯度")
        rng = _get(v, "range", "区间", "范围")
        plan["variables"].append({
            "name": str(_get(v, "name", "名称", "variable", default="")).strip(),
            "role": str(_get(v, "role", "type", "角色", "类型", default="")).strip().lower(),
            "op_def": _get(v, "op_def", "operational_definition", "definition", "操作定义", "操作化", default=""),
            "measure": _get(v, "measure", "measurement", "测量", "测量方式", default=""),
            "unit": _get(v, "unit", "单位", default=""),
            "levels": lv if isinstance(lv, list) else None,
            "range": rng if isinstance(rng, list) else None,
        })
    # controls
    for c in _as_list_of_dict(g("controls", "control", "对照", "对照组")):
        plan["controls"].append({
            "name": str(_get(c, "name", "名称", default="")).strip(),
            "type": str(_get(c, "type", "kind", "类型", default="")).strip().lower(),
            "excludes": _get(c, "excludes", "purpose", "排除", "排除的混杂", "目的", default=""),
            "n": num(_get(c, "n", "replicates", "重复", "例数")),
            "source": _get(c, "source", "merged_from", "origin", "来源", default=""),
        })
    for gp in _as_list_of_dict(g("groups", "groups_list", "分组", "组别")):
        plan["groups"].append({"name": str(_get(gp, "name", "名称", default="")),
                               "n": num(_get(gp, "n", "replicates", "例数")),
                               "condition": _get(gp, "condition", "treatment", "处理", default="")})
    # steps
    for i, s in enumerate(_as_list_of_dict(g("steps", "step", "procedure", "protocol", "步骤", "流程"))):
        deps = _get(s, "depends_on", "depends", "after", "前置", "依赖", default=[])
        if isinstance(deps, str):
            deps = [x.strip() for x in deps.split(",") if x.strip()]
        params = _get(s, "params", "parameters", "参数", default={})
        plan["steps"].append({
            "id": str(_get(s, "id", "编号", default="S%d" % (i + 1))),
            "name": str(_get(s, "name", "名称", "step", "title", default="")).strip(),
            "duration_min": num(_get(s, "duration_min", "duration", "minutes", "时长", "耗时", default=None)),
            "depends_on": [str(x) for x in (deps or [])],
            "equipment": [str(x) for x in _list(_get(s, "equipment", "device", "设备", default=[]))],
            "materials": [str(x) for x in _list(_get(s, "materials", "reagent", "试剂", "耗材", default=[]))],
            "params": params if isinstance(params, dict) else {},
            "parallel_group": _get(s, "parallel_group", "parallel", "并行", default=""),
            "optional": bool(_get(s, "optional", "can_drop", "可裁剪", "可省略", default=False)),
            "alternatives": _get(s, "alternatives", "substitute", "替代", default=""),
            "notes": _get(s, "notes", "step_notes", "步骤说明", "说明", default=""),
            "rationale": _get(s, "rationale", "reason", "why", "理由", default=""),
        })
    # equipment
    for e in _as_list_of_dict(g("equipment", "devices", "设备", "仪器")):
        plan["equipment"].append({
            "id": str(_get(e, "id", "name", "名称", default="")),
            "name": str(_get(e, "name", "名称", default="")),
            "model": _get(e, "model", "型号", "spec", default=""),
            "range": _get(e, "range", "量程", "limits", default=""),
            "alternatives": _get(e, "alternatives", "substitute", "替代", "备选", default=""),
            "booked_min": num(_get(e, "booked_min", "booked", "占用分钟", "booking_min")),
            "alternative_for": _get(e, "alternative_for", "for", "替代对象", default=""),
        })
    # materials
    for m in _as_list_of_dict(g("materials", "reagents", "consumables", "试剂", "材料", "耗材")):
        plan["materials"].append({
            "id": str(_get(m, "id", "name", "名称", default="")),
            "name": str(_get(m, "name", "名称", default="")),
            "spec": _get(m, "spec", "规格", "grade", default=""),
            "qty": num(_get(m, "qty", "quantity", "数量", default=0.0)),
            "unit": _get(m, "unit", "单位", default=""),
            "unit_price": num(_get(m, "unit_price", "price", "单价", "价格", default=0.0)),
            "alternatives": _get(m, "alternatives", "substitute", "替代", "备选", default=""),
        })
    # parameters
    for p in _as_list_of_dict(g("parameters", "params", "parameter", "参数")):
        rng = _get(p, "range", "区间", "范围", "allowed", "domain")
        plan["parameters"].append({
            "name": str(_get(p, "name", "名称", "参数", default="")).strip(),
            "unit": _get(p, "unit", "单位", default=""),
            "range": rng if isinstance(rng, list) and len(rng) == 2 else None,
            "setpoint": num(_get(p, "setpoint", "value", "设定", "取值", "值")),
            "basis": _get(p, "basis", "source", "依据", "来源", default=""),
        })
    # readouts
    for r in _as_list_of_dict(g("readouts", "readout", "outcomes", "endpoints", "判读", "判读标准", "指标")):
        plan["readouts"].append({
            "variable": str(_get(r, "variable", "name", "指标", "变量", default="")),
            "method": _get(r, "method", "measure", "方法", "测量", default=""),
            "timepoint": _get(r, "timepoint", "when", "时间点", default=""),
            "criterion": _get(r, "criterion", "标准", "判据", default=""),
            "decision_rule": _get(r, "decision_rule", "rule", "判定规则", "规则", default=""),
        })
    # risks
    for r in _as_list_of_dict(g("risks", "risks_and_failures", "failures", "风险", "风险与异常")):
        plan["risks"].append({
            "id": str(_get(r, "id", "编号", default="")),
            "mode": _get(r, "mode", "failure", "name", "失败模式", "风险", default=""),
            "signal": _get(r, "signal", "detect", "判据", "信号", "现象", default=""),
            "threshold": _get(r, "threshold", "阈值", default=""),
            "mitigation": _get(r, "mitigation", "action", "处置", "缓解", default=""),
            "fallback": _get(r, "fallback", "alternative", "替代路径", "备选", default=""),
            "stop_loss": _get(r, "stop_loss", "止损", "止损点", default=""),
        })
    # sources / confirmations / assumptions / constraints
    for s in _as_list_of_dict(g("sources", "references", "evidence", "依据", "来源")):
        plan["sources"].append({"ref": _get(s, "ref", "title", "名称", default=str(s)[:80]),
                                "locator": _get(s, "locator", "page", "位置", default=""),
                                "supports": _get(s, "supports", "用于", "支持", default=""),
                                "sha256": _get(s, "sha256", default="")})
    for c in _as_list_of_dict(g("confirmations", "confirm", "专家确认", "确认项", "待确认")):
        plan["confirmations"].append({"item": _get(c, "item", "name", "事项", default=str(c)[:80]),
                                      "type": _get(c, "type", "kind", "类型", default="expert"),
                                      "why": _get(c, "why", "reason", "原因", default="")})
    for a in _list(g("assumptions", "假设前提", default=[])):
        plan["assumptions"].append(a if isinstance(a, str) else str(a))
    for c in _list(g("constraints", "约束", default=[])):
        plan["constraints"].append(c if isinstance(c, str) else json.dumps(c, ensure_ascii=False))
    b = g("budget")
    if isinstance(b, dict):
        plan["budget"]["cap"] = num(_get(b, "cap", "max", "limit", "上限"))
        plan["budget"]["currency"] = _get(b, "currency", "币种", default="CNY")
    elif isinstance(b, (int, float)):
        plan["budget"]["cap"] = float(b)
    return plan


# ----------------------------------------------------------------- 排期 / 预算
def schedule(plan):
    """按 depends_on 求最早开始/总时长（分钟）；有环则报 cycle。"""
    steps = plan.get("steps", [])
    dur = {s["id"]: (s.get("duration_min") or 0.0) for s in steps}
    deps = {s["id"]: [d for d in s.get("depends_on", []) if d in dur] for s in steps}
    missing = sorted({d for s in steps for d in s.get("depends_on", []) if d not in dur})
    # Kahn
    order, indeg = [], {k: 0 for k in dur}
    for s, ds in deps.items():
        indeg[s] = len(ds)
    ready = [k for k in dur if indeg[k] == 0]
    while ready:
        ready.sort()
        k = ready.pop(0)
        order.append(k)
        for s, ds in deps.items():
            if k in ds:
                indeg[s] -= 1
                if indeg[s] == 0:
                    ready.append(s)
    cycle = [k for k in dur if k not in order]
    start = {}
    for k in order:
        start[k] = max([start.get(d, 0.0) + dur.get(d, 0.0) for d in deps.get(k, [])] or [0.0])
    total = max([start.get(k, 0.0) + dur[k] for k in order] or [0.0])
    return {"order": order, "cycle": cycle, "missing_deps": missing, "start": start, "dur": dur, "total_min": total}


def budget(plan, prices=None):
    prices = prices or {}
    items = []
    for m in plan.get("materials", []):
        up = m.get("unit_price")
        if up is None or up == 0:
            up = prices.get(m.get("name"))
            if up is None:
                up = prices.get(m.get("id"))
        up = float(up or 0.0)
        q = float(m.get("qty") or 0.0)
        items.append({"name": m.get("name") or m.get("id"), "qty": q, "unit": m.get("unit"), "unit_price": up, "cost": q * up})
    total = sum(i["cost"] for i in items)
    cap = plan.get("budget", {}).get("cap")
    return {"items": items, "total": total, "cap": cap,
            "over": bool(cap is not None and total > cap + 1e-9),
            "missing_price": [i["name"] for i in items if i["unit_price"] == 0]}


# ----------------------------------------------------------------- 检查
NONBLANK_CONTROL = {"positive", "negative", "vehicle", "dose", "gradient", "阳性", "阴性", "溶剂", "剂量", "梯度", "载体"}
TEMPLATE_PLACEHOLDER_RE = re.compile(r"(?i)\b(?:TODO|TBD)\b|待补充|待定|待填写|待完善")
GENERIC_FLOW_PHRASE = "准备样品—设置对照—检测分析—统计分析"


def _template_hit(text):
    s = str(text or "")
    return bool(TEMPLATE_PLACEHOLDER_RE.search(s) or GENERIC_FLOW_PHRASE in s)


def is_dep(role):
    r = str(role or "").strip().lower()
    return r.startswith("depend") or r in ("dep", "outcome", "response", "y", "因变量", "因变") or r.startswith("因变")


def is_indep(role):
    r = str(role or "").strip().lower()
    return r.startswith("indep") or r in ("ind", "treatment", "x", "自变量", "自变") or r.startswith("自变")


def booking_usage(plan, cons):
    """按 organizer booking 契约算每台设备的占用；返回 [(设备名, 用量, 上限)] 超限项。"""
    cons = cons or {}
    out = []
    for e in plan.get("equipment", []):
        bk = (cons.get("booking") or {}).get(e.get("name")) or (cons.get("booking") or {}).get(e.get("id"))
        used = e.get("booked_min")
        if used is None:
            used = sum(s.get("duration_min") or 0 for s in plan.get("steps", [])
                       if (e.get("name") in s.get("equipment", []) or e.get("id") in s.get("equipment", [])))
        if bk is not None and used is not None and used > bk + 1e-9:
            out.append((e.get("name") or e.get("id"), used, bk))
    return out


def booking_details(plan, cons):
    """每台设备的占用/上限/余量（用于 plan.md 的数值核算展示）。"""
    cons = cons or {}
    out = []
    for e in plan.get("equipment", []):
        bk = (cons.get("booking") or {}).get(e.get("name")) or (cons.get("booking") or {}).get(e.get("id"))
        used = e.get("booked_min")
        if used is None:
            used = sum(s.get("duration_min") or 0 for s in plan.get("steps", [])
                       if (e.get("name") in s.get("equipment", []) or e.get("id") in s.get("equipment", [])))
        out.append({"equipment": e.get("name") or e.get("id"), "used_min": used, "cap_min": bk,
                    "headroom_min": (bk - used) if bk is not None and used is not None else None,
                    "over": bool(bk is not None and used is not None and used > bk + 1e-9)})
    return out


def check(plan, cons=None):
    """返回 {ok, errors, warnings, stats}。errors = 必须先改的硬伤；warnings = 建议。"""
    cons = cons or {}
    E, W = [], []
    st = {}

    def need(cond, code, msg, bucket=E):
        if not cond:
            bucket.append("%s %s" % (code, msg))

    # V1 六类要素
    for k, label in (("hypotheses", "假设"), ("variables", "变量"), ("controls", "对照"),
                     ("steps", "步骤"), ("parameters", "参数"), ("risks", "风险"), ("readouts", "判读")):
        need(bool(plan.get(k)), "V1", "缺少 %s（%s 为空）" % (k, label))
    # V2 假设可检验
    vnames = {v["name"] for v in plan.get("variables", []) if v.get("name")}
    for i, h in enumerate(plan.get("hypotheses", []), 1):
        hid = h.get("id") or ("H%d" % i)
        need(bool(str(h.get("statement", "")).strip()), "V2", "假设 %s 缺 statement" % hid)
        need(bool(str(h.get("falsified_if", "")).strip()), "V2", "假设 %s 缺 falsified_if（什么结果算否定）" % hid)
        bad = [x for x in (h.get("variables") or []) if x not in vnames]
        need(not bad, "V2", "假设 %s 引用了未定义变量 %s" % (hid, bad))
        need(bool(h.get("variables")), "V2", "假设 %s 没挂任何变量" % hid)
    # V3 变量
    roles = {str(v.get("role", "")) for v in plan.get("variables", [])}
    need(any(is_indep(r) for r in roles), "V3", "没有自变量（role=independent）")
    need(any(is_dep(r) for r in roles), "V3", "没有因变量（role=dependent）")
    for v in plan.get("variables", []):
        nm = v.get("name") or "?"
        need(bool(str(v.get("op_def", "")).strip()), "V3", "变量 %s 缺操作定义 op_def" % nm)
        need(bool(str(v.get("measure", "")).strip()), "V3", "变量 %s 缺测量方式 measure" % nm)
        need(bool(str(v.get("unit", "")).strip()), "V3", "变量 %s 缺单位 unit" % nm)
    # V4 对照
    ctrls = plan.get("controls", [])
    need(len(ctrls) >= 2, "V4", "对照只有 %d 个（至少 2 个：空白/溶剂 + 阳性或阴性）" % len(ctrls))
    need(any(any(t in str(c.get("type", "")).lower() or t in str(c.get("name", "")) for t in NONBLANK_CONTROL) for c in ctrls),
         "V4", "缺少非空白对照（阳性/阴性/溶剂/剂量梯度）")
    for c in ctrls:
        need(bool(str(c.get("excludes", "")).strip()), "V4", "对照 %s 没说排除什么混杂" % (c.get("name") or "?"))
        need(bool(str(c.get("type", "")).strip()), "V4", "对照 %s 缺 type" % (c.get("name") or "?"))
    # V5 步骤
    ids = [s["id"] for s in plan.get("steps", [])]
    need(len(ids) == len(set(ids)), "V5", "步骤 id 重复")
    for s in plan.get("steps", []):
        need(s.get("duration_min") is not None and s.get("duration_min", 0) > 0, "V5",
             "步骤 %s 缺 duration_min 或 ≤0" % s.get("id"))
        need(bool(str(s.get("name", "")).strip()), "V5", "步骤 %s 缺 name" % s.get("id"))
    sch = schedule(plan)
    st["schedule_total_min"] = round(sch["total_min"], 1)
    st["time_limit_min"] = cons.get("time_limit_min")
    need(not sch["cycle"], "V5", "步骤依赖有环：%s" % sch["cycle"])
    need(not sch["missing_deps"], "V5", "depends_on 指向不存在的步骤：%s" % sch["missing_deps"], W)
    tl = cons.get("time_limit_min")
    if tl is not None:
        need(sch["total_min"] <= tl + 1e-9, "V6",
             "关键路径总时长 %.0f min 超过时间上限 %.0f min" % (sch["total_min"], tl))
    # 设备引用
    eq_ids = {e.get("id") or e.get("name") for e in plan.get("equipment", [])} | {e.get("name") for e in plan.get("equipment", [])}
    for s in plan.get("steps", []):
        bad = [x for x in s.get("equipment", []) if x not in eq_ids]
        need(not bad, "V5", "步骤 %s 引用了未列出的设备 %s" % (s.get("id"), bad), W)
    for name, used, bk in booking_usage(plan, cons):
        need(False, "BOOKING", "%s: %s>%s" % (name, used, bk))
    st["booking"] = booking_details(plan, cons)
    # V7 预算
    b = budget(plan, cons.get("prices"))
    st["budget_total"] = round(b["total"], 2)
    caps = [x for x in (b["cap"], cons.get("budget_cap")) if x is not None]
    cap = min(caps) if caps else None
    st["budget_cap"] = cap
    if cap is not None:
        need(b["total"] <= cap + 1e-9, "V7", "预算合计 %.2f 超过上限 %.2f" % (b["total"], cap))
    need(not b["missing_price"], "V7", "这些材料没有单价（预算算不全）：%s" % b["missing_price"], W)
    # V8 参数
    for p in plan.get("parameters", []):
        nm = p.get("name") or "?"
        rng = p.get("range")
        sp = p.get("setpoint")
        need(bool(rng) and len(rng) == 2 and num(rng[0]) is not None and num(rng[1]) is not None and num(rng[0]) < num(rng[1]),
             "V8", "参数 %s 缺合法 range [lo,hi]" % nm)
        if rng and len(rng) == 2 and sp is not None:
            lo, hi = num(rng[0]), num(rng[1])
            need(lo - 1e-9 <= sp <= hi + 1e-9, "V8", "参数 %s 设定值 %s 超出区间 [%s, %s]" % (nm, sp, lo, hi))
        dom = (cons.get("domains") or {}).get(nm)
        if dom:
            vals = dom if isinstance(dom, list) else (dom.get("values") or dom.get("allowed") or [])
            if vals and sp is not None:
                need(any(abs(sp - num(x)) < 1e-9 for x in vals if num(x) is not None), "V8",
                     "参数 %s 设定值 %s 不在离散允许域 %s 内" % (nm, sp, vals))
        need(bool(str(p.get("basis", "")).strip()), "V8", "参数 %s 没写依据（设备手册/预实验/文献）" % nm)
    # V9 风险
    need(len(plan.get("risks", [])) >= 3, "V9", "风险条目只有 %d 条（建议 ≥3 类失败模式）" % len(plan.get("risks", [])))
    for i, r in enumerate(plan.get("risks", []), 1):
        rid = r.get("id") or ("R%d" % i)
        for f in ("mode", "signal", "threshold", "mitigation", "fallback", "stop_loss"):
            need(bool(str(r.get(f, "")).strip()), "V9", "风险 %s 缺 %s" % (rid, f))
    # V10 判读
    ro_vars = {r.get("variable") for r in plan.get("readouts", [])}
    for v in plan.get("variables", []):
        if is_dep(v.get("role", "")):
            need(v.get("name") in ro_vars, "V10", "因变量 %s 没有对应判读（readouts）" % v.get("name"))
    for r in plan.get("readouts", []):
        need(bool(str(r.get("criterion", "")).strip()), "V10", "判读 %s 缺 criterion" % r.get("variable"))
        need(bool(str(r.get("decision_rule", "")).strip()), "V10", "判读 %s 缺 decision_rule" % r.get("variable"))
    # V11 依据来源
    need(bool(plan.get("sources")), "V11", "没有任何 sources/依据条目（假设与参数的依据无法复核）")
    for i, src in enumerate(plan.get("sources", []), 1):
        need(bool(str(src.get("ref", "")).strip()), "V11", "source %d 缺 ref" % i)
        need(bool(str(src.get("locator", "")).strip()), "V11", "source %d 缺 locator（页/段/行）" % i)
    # V12 确认项 / 假设前提
    need(bool(plan.get("confirmations")) or bool(plan.get("assumptions")), "V12",
         "既没有确认项（安全/伦理/设备排期/专家）也没有假设前提")
    # V13 模板占位/套话（核心字段 error；其它字段 warning；不误伤正常术语）
    core_vals = []
    for h in plan.get("hypotheses", []):
        hid = h.get("id") or "?"
        for f in ("statement", "test", "falsified_if"):
            core_vals.append(("hypotheses[%s].%s" % (hid, f), h.get(f)))
    for c in plan.get("controls", []):
        core_vals.append(("controls[%s].excludes" % (c.get("name") or "?"), c.get("excludes")))
    for p in plan.get("parameters", []):
        core_vals.append(("parameters[%s].basis" % (p.get("name") or "?"), p.get("basis")))
    for fld, val in core_vals:
        need(not _template_hit(val), "V13", "核心字段 %s 出现模板占位/套话：%s" % (fld, str(val)[:80]))
    other_vals = []
    def collect(prefix, vals):
        for i, v in enumerate(vals if isinstance(vals, list) else [vals]):
            if isinstance(v, dict):
                for k2, v2 in v.items():
                    other_vals.append(("%s[%d].%s" % (prefix, i, k2), v2))
            else:
                other_vals.append(("%s[%d]" % (prefix, i), v))
    for key in ("notes", "uncertainty", "assumptions", "constraints"):
        collect(key, plan.get(key))
    for key in ("variables", "steps", "equipment", "materials", "readouts", "risks", "sources", "confirmations"):
        collect(key, plan.get(key, []))
    for fld, val in other_vals:
        if _template_hit(val):
            W.append("V13 字段 %s 出现模板占位/套话，建议改为具体科学内容：%s" % (fld, str(val)[:80]))
    for r in plan.get("risks", []):
        if str(r.get("mitigation", "")).strip() in ("注意安全", "注意安全。") and not str(r.get("fallback", "")).strip():
            W.append("V13 风险 %s 只有『注意安全』，没有具体措施/替代路径" % (r.get("id") or r.get("mode") or "?"))
    st["steps"] = len(plan.get("steps", []))
    st["hypotheses"] = len(plan.get("hypotheses", []))
    st["controls"] = len(plan.get("controls", []))
    st["risks"] = len(plan.get("risks", []))
    st["parameters"] = len(plan.get("parameters", []))
    return {"ok": len(E) == 0, "errors": E, "warnings": W, "stats": st}


# ----------------------------------------------------------------- 案例约束
def extract_constraints(case, docs=None):
    """从 case.json 里尽量挖出：时间上限、预算上限、单价表、设备排期、参数允许域、候选方案。"""
    cons = {"time_limit_min": None, "budget_cap": None, "currency": None,
            "prices": {}, "booking": {}, "domains": {}, "candidates": [], "notes": [],
            "materials": [], "material_notes": [], "contract_conflicts": [], "contract_files": []}
    items = dig(case)

    # 候选方案：完整 plan dict，或 {version|version_id|id, plan|content|draft} 包装
    cand_lists = []
    for k, path, v in items:
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            hit_items = 0
            for x in v:
                body, _meta = unwrap_candidate(x)
                keys = {str(kk).lower() for kk in (body.keys() if isinstance(body, dict) else [])}
                hit = sum(1 for t in ("steps", "步骤", "procedure", "plan", "steps_list", "parameters", "risks")
                          if t in keys)
                if hit >= 2:
                    hit_items += 1
            if hit_items >= 1:
                path_bonus = 1 if re.search(r"candidate|plan|version|方案|版本", path) else 0
                cand_lists.append((hit_items, len(v), path_bonus, path, v))
    if cand_lists:
        cand_lists.sort(key=lambda t: (-t[0], -t[1], -t[2]))
        cons["candidates"] = cand_lists[0][4]

    for k, path, v in items:
        kl = k
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if re.search(r"time[_ ]?(limit|budget|cap|max)|max[_ ]?(min|minutes|duration)|deadline|时间上限|时限|总时限", kl):
                cons["time_limit_min"] = float(v) if cons["time_limit_min"] is None else min(cons["time_limit_min"], float(v))
            elif re.search(r"budget[_ ]?(cap|max|limit)|max[_ ]?budget|预算上限", kl):
                cons["budget_cap"] = float(v)
        if isinstance(v, str):
            m = re.search(r"(时间上限|时限)[^\d]{0,6}(\d+(?:\.\d+)?)\s*(min|分钟|h|小时)", v)
            if m:
                val = float(m.group(2)) * (60 if m.group(3) in ("h", "小时") else 1)
                cons["time_limit_min"] = val if cons["time_limit_min"] is None else min(cons["time_limit_min"], val)
            m = re.search(r"(预算上限|预算)[^\d]{0,6}(\d+(?:\.\d+)?)", v)
            if m and cons["budget_cap"] is None:
                cons["budget_cap"] = float(m.group(2))
        if isinstance(v, dict):
            if re.search(r"price|cost|单价|价格|报价", kl) and all(not isinstance(x, (dict, list)) for x in v.values()):
                for kk, vv in v.items():
                    if num(vv) is not None:
                        cons["prices"][str(kk)] = num(vv)
            if re.search(r"budget|预算", kl):
                for kk in ("cap", "max", "limit", "total", "上限"):
                    if kk in {str(x).lower() for x in v.keys()}:
                        for kk2, vv in v.items():
                            if str(kk2).lower() == kk and num(vv) is not None:
                                cons["budget_cap"] = num(vv)
                for kk2, vv in v.items():
                    if isinstance(vv, str) and "currency" in str(kk2).lower():
                        cons["currency"] = vv
            if re.search(r"book|slot|schedule|排期|可用|占用", kl):
                for kk, vv in v.items():
                    if num(vv) is not None:
                        cons["booking"][str(kk)] = num(vv)
                    elif isinstance(vv, dict):
                        m = num(_get(vv, "minutes", "min", "minutes_available", "available", "minutes_total", "duration"))
                        if m is not None:
                            cons["booking"][str(kk)] = m
            if re.search(r"domain|allowed|levels|取值|允许|范围|domain", kl):
                for kk, vv in v.items():
                    if isinstance(vv, list) and all(num(x) is not None for x in vv):
                        cons["domains"][str(kk)] = [num(x) for x in vv]
                    elif isinstance(vv, dict):
                        vals = _get(vv, "values", "allowed", "levels", "domain")
                        if isinstance(vals, list):
                            cons["domains"][str(kk)] = vals
                        elif _get(vv, "min") is not None and _get(vv, "max") is not None:
                            cons["domains"][str(kk)] = [num(_get(vv, "min")), num(_get(vv, "max"))]
        if isinstance(v, list) and all(isinstance(x, (str, int, float)) for x in v) and re.search(r"allowed|domain|levels|取值域|允许域", kl):
            cons["domains"][k] = list(v)
    if cons["budget_cap"] is None:
        for k, path, v in items:
            if k in ("budget", "预算") and isinstance(v, (int, float)):
                cons["budget_cap"] = float(v)
    if docs:
        _merge_material_constraints(cons, docs)
    return cons


MATERIAL_EXTS = {".json", ".csv", ".tsv", ".md", ".txt", ".pdf", ".yaml", ".yml"}
MATERIAL_REF_KEYS = {"materials", "resources", "attachments", "files", "documents", "inputs",
                     "input_files", "source_files", "paths"}


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _material_rel(path, base):
    try:
        return os.path.relpath(path, base).replace(os.sep, "/")
    except Exception:  # noqa: BLE001
        return path.replace(os.sep, "/")


def _resolve_material_path(p, base):
    if not isinstance(p, str):
        return ""
    p = p.strip().strip("\"'")
    if not p or p.startswith(("http://", "https://", "data:")):
        return ""
    if os.path.isfile(p):
        return os.path.realpath(p)
    q = os.path.join(base, p)
    if os.path.isfile(q):
        return os.path.realpath(q)
    return ""


def _collect_material_refs(val, base, role, out):
    if isinstance(val, str):
        p = _resolve_material_path(val, base)
        if p:
            out.append((p, role))
    elif isinstance(val, list):
        for x in val:
            _collect_material_refs(x, base, role, out)
    elif isinstance(val, dict):
        r2 = _get(val, "role", "type", "kind", "类型", default=role)
        p = _get(val, "path", "file", "filename", "uri", "file_path", "文件", "路径")
        if p:
            _collect_material_refs(p, base, str(r2 or ""), out)
        # 也接受 name/title 直接写文件名
        nm = _get(val, "name", "title", "名称")
        if nm and isinstance(nm, str) and os.path.splitext(nm)[1].lower() in MATERIAL_EXTS:
            _collect_material_refs(nm, base, str(r2 or ""), out)


def _case_material_refs(case, base):
    out = []

    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).strip().lower()
                if kl in MATERIAL_REF_KEYS:
                    _collect_material_refs(v, base, "", out)
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    if isinstance(case, dict):
        walk(case)
    return out


def read_materials(input_dir, case=None, case_path=""):
    """读取 /input 下 JSON/CSV/TSV/MD/TXT（及可抽取的 PDF）材料；有大小/数量上限。"""
    input_dir = os.path.abspath(input_dir or ".")
    docs, notes = [], []
    roles = {}
    for p, role in _case_material_refs(case or {}, input_dir):
        if p not in roles or (role and not roles[p]):
            roles[p] = role

    chosen = []
    seen = set()
    case_real = os.path.realpath(case_path) if case_path and os.path.exists(case_path) else ""

    def add(p, role=""):
        p = os.path.realpath(p)
        if p in seen or not os.path.isfile(p):
            return
        seen.add(p)
        chosen.append((p, role or roles.get(p, "")))

    for p, role in _case_material_refs(case or {}, input_dir):
        add(p, role)
    if os.path.isdir(input_dir):
        for dp, dns, fns in os.walk(input_dir):
            dns[:] = sorted(d for d in dns if d not in (".git", "__pycache__"))
            for fn in sorted(fns):
                p = os.path.join(dp, fn)
                if case_real and os.path.realpath(p) == case_real:
                    continue
                if fn.lower() in ("case.json", "task.md"):
                    continue
                if os.path.splitext(fn)[1].lower() in MATERIAL_EXTS:
                    add(p)
    else:
        notes.append("input directory not found or not a directory: %s" % input_dir)

    for p, role in chosen[:MAX_MATERIAL_FILES]:
        try:
            size = os.path.getsize(p)
        except OSError as e:
            notes.append("material stat failure %s: %s" % (p, e))
            continue
        if size > MAX_MATERIAL_BYTES:
            notes.append("material skipped (> %d bytes): %s" % (MAX_MATERIAL_BYTES, p))
            continue
        ext = os.path.splitext(p)[1].lower()
        doc = {"path": _material_rel(p, input_dir), "abs": p, "format": ext,
               "sha256": _sha256_file(p), "role": role, "rows": [], "text": "", "pages": []}
        try:
            if ext == ".json":
                with open(p, encoding="utf-8-sig") as f:
                    doc["obj"] = json.load(f)
                doc["text"] = json.dumps(doc["obj"], ensure_ascii=False)[:200000]
            elif ext in (".csv", ".tsv"):
                import csv
                with open(p, encoding="utf-8-sig", newline="") as f:
                    delim = "\t" if ext == ".tsv" else ","
                    reader = csv.DictReader(f, delimiter=delim)
                    doc["rows"] = [dict(r) for r in reader]
                doc["text"] = "\n".join(" | ".join("%s=%s" % (k, v) for k, v in r.items())
                                        for r in doc["rows"])[:200000]
            elif ext == ".pdf":
                try:
                    from pypdf import PdfReader  # type: ignore
                    reader = PdfReader(p)
                    doc["pages"] = [{"page": i + 1, "text": (pg.extract_text() or "")}
                                    for i, pg in enumerate(reader.pages)]
                    doc["text"] = "\n".join(pg["text"] for pg in doc["pages"])[:200000]
                    if not doc["text"].strip():
                        notes.append("PDF text empty (scan/encrypted?): %s" % doc["path"])
                except Exception as e:  # noqa: BLE001
                    notes.append("PDF text extraction failed %s: %s" % (doc["path"], e))
            else:
                with open(p, encoding="utf-8-sig") as f:
                    doc["text"] = f.read()[:200000]
        except Exception as e:  # noqa: BLE001
            notes.append("material read failed %s: %s" % (doc["path"], e))
            continue
        docs.append(doc)
    if len(chosen) > MAX_MATERIAL_FILES:
        notes.append("materials truncated to %d files (found %d): %s" %
                     (MAX_MATERIAL_FILES, len(chosen), ", ".join(_material_rel(p, input_dir) for p, _ in chosen[MAX_MATERIAL_FILES:])))
    return {"docs": docs, "notes": notes,
            "metadata": [{"path": d["path"], "sha256": d["sha256"], "format": d["format"], "role": d.get("role", "")} for d in docs]}


def _tabular_constraints(rows):
    mc = {"time_limit_min": None, "budget_cap": None, "currency": None,
          "prices": {}, "booking": {}, "domains": {}, "notes": []}

    def lower(row):
        return {str(k).strip().lower(): v for k, v in (row or {}).items()}

    def get(row, names):
        for n in names:
            if n in row and str(row[n]).strip() != "":
                return row[n]
        return None

    for raw in rows or []:
        r = lower(raw)
        ts = get(r, ["time_limit_min", "time limit min", "time_limit", "时间上限", "时限"])
        if ts is not None and num(ts) is not None:
            mc["time_limit_min"] = num(ts)
        bs = get(r, ["budget_cap", "budget cap", "budget", "预算上限", "预算"])
        if bs is not None and num(bs) is not None:
            mc["budget_cap"] = num(bs)
        cur = get(r, ["currency", "币种"])
        if cur:
            mc["currency"] = str(cur)
        item = get(r, ["item", "name", "项目", "名称", "材料", "试剂", "设备", "equipment", "device"])
        price = get(r, ["unit_price", "price", "单价", "价格", "报价"])
        book = get(r, ["booking", "booked_min", "minutes", "可用分钟", "排期", "capacity", "可用时长"])
        if item and price is not None and num(price) is not None:
            mc["prices"][str(item)] = num(price)
        if item and book is not None and num(book) is not None:
            mc["booking"][str(item)] = num(book)
        key = get(r, ["key", "字段", "参数"])
        val = get(r, ["value", "值", "取值"])
        if key and val is not None:
            kl = str(key).strip().lower()
            if re.search(r"time[_ ]?(limit|cap|max)|时间上限|时限", kl) and num(val) is not None:
                mc["time_limit_min"] = num(val)
            elif re.search(r"budget[_ ]?(cap|max|limit)|预算上限", kl) and num(val) is not None:
                mc["budget_cap"] = num(val)
            elif re.search(r"domain|allowed|允许域|取值域", kl):
                vals = [x.strip() for x in re.split(r"[,;，；/]", str(val)) if x.strip()]
                nums = [num(x) for x in vals if num(x) is not None]
                if nums:
                    mc["domains"][str(key)] = nums
    return mc


def _text_constraints(text):
    mc = {"time_limit_min": None, "budget_cap": None, "currency": None,
          "prices": {}, "booking": {}, "domains": {}, "notes": []}
    m = re.search(r"(?is)(?:time[_ ]?(?:limit|cap|max)|时间上限|时限|总时限)\s*[:=：]?\s*(\d+(?:\.\d+)?)\s*(min|分钟|h|小时)?", text)
    if m:
        mc["time_limit_min"] = float(m.group(1)) * (60 if (m.group(2) or "") in ("h", "小时") else 1)
    m = re.search(r"(?is)(?:budget[_ ]?(?:cap|max|limit)|预算上限|预算)\s*[:=：]?\s*(\d+(?:\.\d+)?)", text)
    if m:
        mc["budget_cap"] = float(m.group(1))
    m = re.search(r"(?is)(?:currency|币种)\s*[:=：]?\s*([A-Za-z¥￥]+)", text)
    if m:
        mc["currency"] = m.group(1).strip()
    for line in text.splitlines():
        m = re.search(r"(?i)(?:booking|排期|可用分钟)\s*[:=：]?\s*([^\s:：=,，]+)\s*[:=：]?\s*(\d+(?:\.\d+)?)\s*(min|分钟)?", line)
        if m:
            mc["booking"][m.group(1).strip()] = float(m.group(2))
        m = re.search(r"(?i)(?:domain|allowed|允许域|取值域)\s*[:=：]?\s*([^\s:：=]+)\s*[:=：]?\s*\[([^\]]+)\]", line)
        if m:
            vals = [num(x) for x in m.group(2).split(",") if num(x) is not None]
            if vals:
                mc["domains"][m.group(1).strip()] = vals
    return mc


def _material_doc_constraints(doc):
    if isinstance(doc.get("obj"), dict):
        return extract_constraints(doc["obj"])
    if doc.get("rows"):
        return _tabular_constraints(doc["rows"])
    if doc.get("text"):
        return _text_constraints(doc["text"])
    return {}


def _merge_material_constraints(cons, docs):
    cons["materials"] = [{"path": d.get("path"), "sha256": d.get("sha256"),
                          "format": d.get("format"), "role": d.get("role", "")} for d in docs]

    def conflict(field, old, new, src):
        if old is not None and new is not None and old != new:
            cons["contract_conflicts"].append("%s: base=%s vs %s=%s; use %s" % (field, old, src, new, new))

    for doc in docs:
        mc = _material_doc_constraints(doc)
        src = doc.get("path") or "material"
        touched = False
        for field in ("time_limit_min", "budget_cap", "currency"):
            val = mc.get(field)
            if val not in (None, ""):
                touched = True
                conflict(field, cons.get(field), val, src)
                cons[field] = val
        for field in ("prices", "booking", "domains"):
            vals = mc.get(field) or {}
            if vals:
                touched = True
                for k, v in vals.items():
                    old = (cons.get(field) or {}).get(k)
                    if old is not None and v != old:
                        cons["contract_conflicts"].append("%s[%s]: base=%s vs %s=%s; use %s" %
                                                          (field, k, old, src, v, v))
                    cons.setdefault(field, {})[k] = v
        if not cons.get("candidates") and mc.get("candidates"):
            cons["candidates"] = mc["candidates"]
            cons["notes"].append("candidates read from material: %s" % src)
        if touched or mc.get("candidates"):
            cons["contract_files"].append({"path": src, "sha256": doc.get("sha256", ""),
                                           "time_limit_min": mc.get("time_limit_min"),
                                           "budget_cap": mc.get("budget_cap"),
                                           "prices": list((mc.get("prices") or {}).keys()),
                                           "booking": list((mc.get("booking") or {}).keys()),
                                           "domains": list((mc.get("domains") or {}).keys())})
    cons["material_notes"] = [n for d in docs for n in ([d.get("note")] if d.get("note") else [])]


def material_extras(docs):
    """从材料中抽取可引用的来源/确认项/假设前提；不生成新内容。"""
    sources, confirmations, assumptions = [], [], []

    def add_source(ref, locator, supports, sha=""):
        if not ref or not locator:
            return
        if any(x.get("ref") == ref and x.get("locator") == locator for x in sources):
            return
        sources.append({"ref": ref, "locator": locator, "supports": supports, "sha256": sha})

    for doc in docs or []:
        obj = doc.get("obj")
        if isinstance(obj, dict):
            for s in _as_list_of_dict(_get(obj, "sources", "references", "evidence", "依据", "来源", default=[])):
                add_source(_get(s, "ref", "title", default=""), _get(s, "locator", "page", default=""),
                           _get(s, "supports", "for", default=""), doc.get("sha256", ""))
            for c in _as_list_of_dict(_get(obj, "confirmations", "confirm", "确认项", default=[])):
                item = _get(c, "item", "name", default="")
                if item and not any(x.get("item") == item for x in confirmations):
                    confirmations.append({"item": item, "type": _get(c, "type", "kind", default="expert"),
                                          "why": _get(c, "why", "reason", default="")})
            for a in _list(_get(obj, "assumptions", "假设前提", default=[])):
                if a and str(a) not in assumptions:
                    assumptions.append(str(a))
        role = str(doc.get("role", "") or "").lower()
        name = os.path.basename(str(doc.get("path", ""))).lower()
        source_like = (any(t in role for t in ("source", "scientific", "reference", "文献", "来源", "手册"))
                       or any(t in name for t in ("source", "sources", "ref", "readme", "文献", "手册"))
                       or doc.get("format") == ".pdf")
        if source_like:
            added = False
            if doc.get("pages"):
                for pg in doc["pages"]:
                    if pg.get("text", "").strip():
                        add_source(doc.get("path", ""), "p.%d" % pg.get("page", 1),
                                   pg.get("text", "").strip().replace("\n", " ")[:160], doc.get("sha256", ""))
                        added = True
            elif doc.get("text"):
                for ln, line in enumerate(doc["text"].splitlines(), 1):
                    m = re.match(r"^\s*[-*]?\s*\[(S\d+|source[^]]*)\]\s*(.+)$", line, re.I)
                    if m:
                        add_source(doc.get("path", ""), "line %d" % ln, m.group(2).strip()[:200], doc.get("sha256", ""))
                        added = True
                if not added:
                    add_source(doc.get("path", ""), "whole file", "organizer scientific/reference material",
                               doc.get("sha256", ""))
            else:
                add_source(doc.get("path", ""), "whole file", "organizer material", doc.get("sha256", ""))
    return {"sources": sources, "confirmations": confirmations, "assumptions": assumptions}


def rank(case, cons=None):
    """评估所有候选方案并排序（可行 → 快/省）。返回 (rows, best_plan_raw)。"""
    cons = cons or extract_constraints(case)
    rows = []
    for i, raw in enumerate(cons.get("candidates") or []):
        plan = normalize_plan(raw, case_id=case.get("case_id") or case.get("id"))
        c = check(plan, cons)
        sch = schedule(plan)
        b = budget(plan, cons.get("prices"))
        rows.append({"index": i, "id": plan.get("title") or ("P%d" % (i + 1)), "version": plan.get("version") or "",
                     "plan": plan, "ok": c["ok"], "n_errors": len(c["errors"]),
                     "errors": c["errors"],
                     "warnings": c["warnings"], "stats": c["stats"],
                     "total_min": round(sch["total_min"], 1), "budget_total": round(b["total"], 2)})
    order = sorted(rows, key=lambda r: (0 if r["ok"] else 1, r["n_errors"], r["budget_total"], r["total_min"]))
    return order


def _as_alternatives(v):
    out = []

    def one(x):
        if isinstance(x, dict):
            nm = _get(x, "name", "id", "名称", "设备", "材料")
            if nm:
                out.append({"name": str(nm), "spec": _get(x, "spec", "规格", default=""),
                            "unit_price": num(_get(x, "unit_price", "price", "单价", default=None)),
                            "booked_min": num(_get(x, "booked_min", "booking", "minutes", "capacity",
                                                   "可用分钟", default=None))})
        elif x is not None and str(x).strip():
            out.append({"name": str(x).strip(), "spec": "", "unit_price": None, "booked_min": None})

    if isinstance(v, str):
        for x in re.split(r"[,;；、/|]+", v):
            if x.strip():
                one(x.strip())
    elif isinstance(v, list):
        for x in v:
            one(x)
    elif isinstance(v, dict):
        one(v)
    return out


def _find_equipment_alt(e, cons):
    booking = cons.setdefault("booking", {})
    for a in _as_alternatives(e.get("alternatives")):
        nm = a.get("name")
        if not nm or nm == e.get("name"):
            continue
        cap = booking.get(nm)
        if cap is None and a.get("booked_min") is not None:
            cap = a["booked_min"]
            booking[nm] = cap
        if cap is not None:
            return nm, cap
    return None


def _find_material_alt(m, cons):
    cur_price = num(m.get("unit_price")) or 0.0
    for a in _as_alternatives(m.get("alternatives")):
        nm = a.get("name")
        if not nm:
            continue
        price = a.get("unit_price")
        if price is None:
            price = num((cons.get("prices") or {}).get(nm))
        if price is not None and price < cur_price:
            return nm, a.get("spec") or m.get("spec") or "", price
    return None


def revise_plan(plan, cons, others=None, material=None):
    """只做有证据的确定性修订（同 case 候选/材料已有原文；organizer 有限域/契约）。

    返回 (revised_plan, revisions, unresolved, changed)。
    绝不改样本量/单价/时长/设备，除非候选或材料明确给出可替代项/marked optional。
    """
    cons = cons or {}
    others = others or []
    material = material or {}
    p = copy.deepcopy(plan)
    revisions = list(p.get("revision") or [])
    change_log = list(p.get("change_log") or [])
    unresolved = []
    initial_count = len(revisions)

    def short(x):
        if isinstance(x, (dict, list)):
            return json.dumps(x, ensure_ascii=False)[:300]
        return x

    def record(field, old, new, reason, source, impact):
        rev = {"field": field, "old": short(old), "new": short(new), "reason": reason,
               "source": source, "impact": impact}
        revisions.append(rev)
        change_log.append("%s: %s -> %s (%s)" % (field, short(old), short(new), reason))

    # 1) V4 对照 / V11 来源 / V8 basis / V12 确认/假设：只从同 case 其它版本或材料原文合并
    def nonblank(c):
        return any(any(t in str(c.get("type", "")).lower() or t in str(c.get("name", ""))
                       for t in NONBLANK_CONTROL) for c in [c])

    need_controls = len(p.get("controls", [])) < 2 or not any(nonblank(c) for c in p.get("controls", []))
    if need_controls:
        for o in others:
            for c in o.get("controls", []):
                if any(x.get("name") == c.get("name") or (x.get("type") == c.get("type") and x.get("name") == c.get("name"))
                       for x in p.get("controls", [])):
                    continue
                nc = copy.deepcopy(c)
                nc["source"] = "candidate:%s" % (o.get("version") or o.get("title") or o.get("candidate_id") or "other")
                p.setdefault("controls", []).append(nc)
                record("controls", "missing/nonblank", nc.get("name"), "V4 对照不足；从同 case 候选合并",
                       "candidate:%s" % (o.get("version") or o.get("title") or "other"),
                       "补入已有对照；需重检对照排除混杂与样本量")

    # 来源：补齐缺失/无定位的 sources（优先材料原文，再次候选已有）
    def add_sources(srcs, origin):
        for s in srcs or []:
            ref = str(s.get("ref", "") or "").strip()
            loc = str(s.get("locator", "") or "").strip()
            if not (ref and loc):
                continue
            if any(x.get("ref") == ref and x.get("locator") == loc for x in p.get("sources", [])):
                continue
            ns = copy.deepcopy(s)
            ns["source"] = origin
            p.setdefault("sources", []).append(ns)
            record("sources", "missing", "%s @ %s" % (ref, loc), "V11 来源/定位缺失；合并已有原文",
                   origin, "补入已有来源定位；不生成新文献")

    if not p.get("sources") or any(not str(s.get("ref", "")).strip() or not str(s.get("locator", "")).strip()
                                   for s in p.get("sources", [])):
        add_sources(material.get("sources"), "material")
        for o in others:
            add_sources(o.get("sources"), "candidate:%s" % (o.get("version") or o.get("title") or "other"))
        for s in p.get("sources", []):
            if str(s.get("ref", "")).strip() and not str(s.get("locator", "")).strip():
                for cand in list(material.get("sources") or []) + [x for o in others for x in (o.get("sources") or [])]:
                    if cand.get("ref") == s.get("ref") and cand.get("locator"):
                        s["locator"] = cand["locator"]
                        record("sources", "missing locator", s.get("locator"), "V11 来源无定位", "existing source",
                               "不新增来源，补已有定位")
                        break

    if not p.get("confirmations") and not p.get("assumptions"):
        for c in material.get("confirmations") or []:
            if not any(x.get("item") == c.get("item") for x in p.get("confirmations", [])):
                nc = copy.deepcopy(c)
                nc["source"] = "material"
                p.setdefault("confirmations", []).append(nc)
                record("confirmations", "missing", nc.get("item"), "V12 确认项/假设前提缺失",
                       "material", "补入材料中已有确认项；不代替审批")
        for a in material.get("assumptions") or []:
            if a not in p.get("assumptions", []):
                p.setdefault("assumptions", []).append(a)
                record("assumptions", "missing", a, "V12 确认项/假设前提缺失", "material",
                       "补入材料中已有假设前提")
        for o in others:
            for c in o.get("confirmations", []):
                if not any(x.get("item") == c.get("item") for x in p.get("confirmations", [])):
                    nc = copy.deepcopy(c)
                    nc["source"] = "candidate:%s" % (o.get("version") or o.get("title") or "other")
                    p.setdefault("confirmations", []).append(nc)
                    record("confirmations", "missing", nc.get("item"), "V12 确认项/假设前提缺失",
                           "candidate", "补入同 case 候选已有确认项")
            for a in o.get("assumptions", []):
                if a not in p.get("assumptions", []):
                    p.setdefault("assumptions", []).append(a)
                    record("assumptions", "missing", a, "V12 确认项/假设前提缺失", "candidate",
                           "补入同 case 候选已有假设前提")

    for pset in p.get("parameters", []):
        if str(pset.get("basis", "")).strip():
            continue
        for o in others:
            for q in o.get("parameters", []):
                if q.get("name") == pset.get("name") and str(q.get("basis", "")).strip():
                    pset["basis"] = q.get("basis")
                    record("parameters[%s].basis" % pset.get("name"), "missing", pset.get("basis"),
                           "V8 参数无依据", "candidate:%s" % (o.get("version") or o.get("title") or "other"),
                           "沿用同 case 候选已有依据；需复核适用性")
                    break
            if str(pset.get("basis", "")).strip():
                break

    # 风险：补全已有条目/补足数量（只从其它版本复制已有）
    fields = ("mode", "signal", "threshold", "mitigation", "fallback", "stop_loss")
    for r in p.get("risks", []):
        for o in others:
            match = next((q for q in o.get("risks", [])
                          if (r.get("id") and q.get("id") == r.get("id")) or
                          (r.get("mode") and q.get("mode") == r.get("mode"))), None)
            if match:
                for f in fields:
                    if not str(r.get(f, "")).strip() and str(match.get(f, "")).strip():
                        r[f] = match.get(f)
                        record("risks[%s].%s" % (r.get("id") or r.get("mode"), f), "missing", r.get(f),
                               "V9 风险字段缺失", "candidate:%s" % (o.get("version") or o.get("title") or "other"),
                               "沿用同 case 候选已有风险字段")
                break
    if len(p.get("risks", [])) < 3:
        for o in others:
            for q in o.get("risks", []):
                if len(p.get("risks", [])) >= 3:
                    break
                if not all(str(q.get(f, "")).strip() for f in fields):
                    continue
                if any(x.get("id") == q.get("id") and x.get("mode") == q.get("mode") for x in p.get("risks", [])):
                    continue
                nq = copy.deepcopy(q)
                nq["source"] = "candidate:%s" % (o.get("version") or o.get("title") or "other")
                p.setdefault("risks", []).append(nq)
                record("risks", "count<%3", nq.get("id") or nq.get("mode"), "V9 风险条目不足",
                       "candidate", "补入同 case 候选已有完整风险条目")

    # 假设/判读：补已有文本（不编造）
    for h in p.get("hypotheses", []):
        if str(h.get("falsified_if", "")).strip():
            continue
        for o in others:
            match = next((q for q in o.get("hypotheses", [])
                          if (h.get("id") and q.get("id") == h.get("id")) or
                          (h.get("statement") and q.get("statement") == h.get("statement"))), None)
            if match and str(match.get("falsified_if", "")).strip():
                h["falsified_if"] = match.get("falsified_if")
                record("hypotheses[%s].falsified_if" % (h.get("id") or "?"), "missing", h.get("falsified_if"),
                       "V2 假设缺否证条件", "candidate:%s" % (o.get("version") or o.get("title") or "other"),
                       "沿用同 case 候选已有否证条件")
                break
    ro_vars = {r.get("variable") for r in p.get("readouts", [])}
    for v in p.get("variables", []):
        if not is_dep(v.get("role", "")) or v.get("name") in ro_vars:
            continue
        for o in others:
            q = next((x for x in o.get("readouts", []) if x.get("variable") == v.get("name")), None)
            if q:
                nq = copy.deepcopy(q)
                p.setdefault("readouts", []).append(nq)
                record("readouts[%s]" % v.get("name"), "missing", v.get("name"), "V10 因变量无判读",
                       "candidate:%s" % (o.get("version") or o.get("title") or "other"),
                       "沿用同 case 候选已有判读；需复核阈值适用性")
                break

    # 2) V8 setpoint 越出有限域/区间：只做最近允许值/夹取
    for pset in p.get("parameters", []):
        nm = pset.get("name") or "?"
        sp = pset.get("setpoint")
        if sp is None:
            continue
        rng = pset.get("range")
        dom = (cons.get("domains") or {}).get(nm)
        vals = []
        if isinstance(dom, list):
            vals = [num(x) for x in dom if num(x) is not None]
        elif isinstance(dom, dict):
            vals = [num(x) for x in (dom.get("values") or dom.get("allowed") or []) if num(x) is not None]
        lo = hi = None
        if isinstance(rng, list) and len(rng) == 2:
            lo, hi = num(rng[0]), num(rng[1])
        target = None
        if vals and all(abs(sp - v) > 1e-9 for v in vals):
            in_range = [v for v in vals if (lo is None or v >= lo - 1e-9) and (hi is None or v <= hi + 1e-9)]
            pool = in_range or vals
            target = min(pool, key=lambda v: abs(v - sp))
        elif lo is not None and hi is not None and not (lo - 1e-9 <= sp <= hi + 1e-9):
            target = min(max(sp, lo), hi)
        if target is not None:
            record("parameters[%s].setpoint" % nm, sp, target,
                   "V8 setpoint 不在 organizer 有限允许域/区间", "organizer parameter_domains/range",
                   "移入最近允许值；不改变步骤/材料/样本量，排期与预算不变；需复核参数依据")
            pset["setpoint"] = target
            # C：步骤 params 与主参数同步（只改键等于参数名的显式值；不碰自由文字）
            for si, stp in enumerate(p.get("steps", [])):
                sp_params = stp.get("params") or {}
                if not isinstance(sp_params, dict) or nm not in sp_params:
                    continue
                old_step = sp_params.get(nm)
                if num(old_step) is not None and abs(num(old_step) - target) <= 1e-9:
                    continue
                sp_params[nm] = target
                record("steps[%d].params.%s" % (si, nm), old_step, target,
                       "与 parameters[%s].setpoint 同步" % nm,
                       "organizer parameter_domains/range + synchronized step params",
                       "同步步骤参数，避免方案自相矛盾；步骤时长/依赖/材料不变")
            # 自由文字中的旧数值只记提醒，不用正则替换（防止误伤 137 等）
            if num(sp) is not None:
                old_txt = ("%g" % float(sp))
                for stp in p.get("steps", []):
                    if re.search(r"(?<!\d)" + re.escape(old_txt) + r"(?!\d)", str(stp.get("name", ""))):
                        change_log.append(
                            "提醒：步骤 %s 的 name/说明文字含旧参数值 %s；代码不替换自由文字，请手工确认是否改为 %s（写 revision/change_log）"
                            % (stp.get("id") or "?", old_txt, ("%g" % float(target))))

    # 3) booking：仅有显式替代设备（候选/material 给出且 booking 契约有容量）时替换
    for _ in range(10):
        viol = booking_usage(p, cons)
        if not viol:
            break
        name, used, bk = viol[0]
        e = next((x for x in p.get("equipment", []) if x.get("name") == name or x.get("id") == name), None)
        if not e:
            unresolved.append("booking %s: 无法定位设备对象" % name)
            break
        alt = _find_equipment_alt(e, cons)
        if not alt:
            unresolved.append("booking %s: %s>%s，无显式可替代设备/容量，保留冲突" % (name, used, bk))
            break
        new_name, cap = alt
        record("equipment[%s].name" % name, name, new_name,
               "BOOKING %s: %s>%s" % (name, used, bk),
               "explicit equipment.alternatives + organizer booking contract",
               "换到显式替代设备；设备容量 %s min；需复核量程/参数/排期，不编造设备" % cap)
        e["name"] = new_name
        e["booked_min"] = None

    # 4) 预算：仅有显式更便宜/替代规格时替换；不做任意减量
    for _ in range(10):
        b = budget(p, cons.get("prices"))
        caps = [x for x in (b["cap"], cons.get("budget_cap")) if x is not None]
        cap = min(caps) if caps else None
        if cap is None or b["total"] <= cap + 1e-9:
            break
        changed = False
        for m in sorted(p.get("materials", []), key=lambda x: -((x.get("qty") or 0) * (x.get("unit_price") or 0))):
            alt = _find_material_alt(m, cons)
            if not alt:
                continue
            new_name, new_spec, new_price = alt
            record("materials[%s]" % m.get("name"), "%s @ %s" % (m.get("name"), m.get("unit_price")),
                   "%s @ %s" % (new_name, new_price), "V7 预算超限，显式材料替代",
                   "explicit material.alternatives + organizer prices",
                   "换到显式替代规格；需复核单价/规格/供应与结论范围")
            m["name"], m["spec"], m["unit_price"] = new_name, new_spec, new_price
            changed = True
            break
        if not changed:
            unresolved.append("budget: %.2f>%s，无显式可替代材料/规格，保留冲突" % (b["total"], cap))
            break

    # 5) 时间：只裁剪 marked optional 步骤；不动依赖它的必需步骤
    for _ in range(20):
        sch = schedule(p)
        tl = cons.get("time_limit_min")
        if tl is None or sch["total_min"] <= tl + 1e-9:
            break
        optional = [s for s in p.get("steps", []) if s.get("optional")]
        if not optional:
            unresolved.append("time: %.0f>%s，无 marked optional 步骤，保留冲突" % (sch["total_min"], tl))
            break
        s = max(optional, key=lambda x: x.get("duration_min") or 0)
        deps = [x.get("id") for x in p.get("steps", []) if s.get("id") in (x.get("depends_on") or [])]
        record("steps[%s]" % s.get("id"), "present", "dropped", "V6 超时，提示为 optional 的步骤",
               "explicit optional step flag", "裁剪 optional 步骤；含依赖它的步骤仍保留（需重检）")
        p["steps"] = [x for x in p.get("steps", []) if x is not s]
        for x in p.get("steps", []):
            x["depends_on"] = [d for d in (x.get("depends_on") or []) if d != s.get("id")]

    p["revision"] = revisions
    p["change_log"] = change_log
    changed = len(revisions) > initial_count
    # 记录无法由脚本安全补齐的硬项（不伪造，交给 Agent 读材料/手改）
    if len(p.get("controls", [])) < 2 or not any(nonblank(c) for c in p.get("controls", [])):
        unresolved.append("V4 对照仍不足（<2 或无空白之外的对照）；无同 case 已有对照可合并")
    if not p.get("sources") or any(not str(s.get("ref", "")).strip() or not str(s.get("locator", "")).strip()
                                   for s in p.get("sources", [])):
        unresolved.append("V11 sources 仍缺 ref/locator；需从输入材料原文补，不能编造")
    if not p.get("confirmations") and not p.get("assumptions"):
        unresolved.append("V12 仍无 confirmations/assumptions；需 Agent 根据材料补/确认")
    for pset in p.get("parameters", []):
        if not str(pset.get("basis", "")).strip():
            unresolved.append("V8 参数 %s 仍无 basis；需从设备手册/材料补" % pset.get("name"))
    if len(p.get("risks", [])) < 3 or any(not all(str(r.get(f, "")).strip() for f in fields)
                                          for r in p.get("risks", [])):
        unresolved.append("V9 风险条目/字段仍不全；需读材料补失败模式、阈值/处置/止损")
    if changed:
        base = p.get("version") or p.get("title") or p.get("candidate_id") or "candidate"
        if not str(base).endswith("-revised"):
            p["version"] = "%s-revised" % base
        if not p.get("based_on"):
            p["based_on"] = base
    return p, revisions, unresolved, changed


if __name__ == "__main__":
    print("planlib: normalize_plan / schedule / budget / booking_usage / check / "
          "extract_constraints / read_materials / rank / revise_plan / suggest_fixes")


def suggest_fixes(plan, cons, rep):
    """把 check 报出的冲突翻译成可执行的修改建议（给"优化"用）。"""
    cons = cons or {}
    out = []
    st = rep.get("stats", {}) if rep else {}
    tl = cons.get("time_limit_min")
    if tl is not None and st.get("schedule_total_min", 0) > tl + 1e-9:
        over = st["schedule_total_min"] - tl
        steps = sorted(plan.get("steps", []), key=lambda s: -(s.get("duration_min") or 0))
        cand = ", ".join("%s(%s min)" % (s.get("id"), s.get("duration_min")) for s in steps[:3])
        out.append("V6 超时 %.0f min（上限 %.0f）：压缩/并行化 %s，或放宽时限" % (over, tl, cand))
    cap = st.get("budget_cap")
    if cap is not None and st.get("budget_total", 0) > cap + 1e-9:
        over = st["budget_total"] - cap
        mats = sorted(plan.get("materials", []), key=lambda m: -((m.get("qty") or 0) * (m.get("unit_price") or 0)))
        cand = ", ".join("%s(qty %s×%s)" % (m.get("name"), m.get("qty"), m.get("unit_price")) for m in mats[:3])
        out.append("V7 超预算 %.2f（上限 %s）：减量/换规格 %s，或追加预算" % (over, cap, cand))
    for p in plan.get("parameters", []):
        dom = (cons.get("domains") or {}).get(p.get("name"))
        sp = p.get("setpoint")
        if dom and sp is not None:
            vals = dom if isinstance(dom, list) else (dom.get("values") or dom.get("allowed") or [])
            nums = [float(x) for x in vals if num(x) is not None]
            if nums and all(abs(sp - x) > 1e-9 for x in nums):
                alt = min(nums, key=lambda x: abs(x - sp))
                out.append("V8 参数 %s=%s 不在允许域 %s → 改到最近的 %s" % (p.get("name"), sp, nums, alt))
        rng = p.get("range")
        if rng and len(rng) == 2 and sp is not None:
            lo, hi = num(rng[0]), num(rng[1])
            if lo is not None and hi is not None and not (lo - 1e-9 <= sp <= hi + 1e-9):
                out.append("V8 参数 %s=%s 超出区间 [%s,%s] → 夹到 %s" % (p.get("name"), sp, lo, hi, min(max(sp, lo), hi)))
    for r in plan.get("risks", []):
        miss = [f for f in ("signal", "mitigation", "fallback") if not str(r.get(f, "")).strip()]
        if miss:
            out.append("V9 风险 %s 缺 %s：补观察信号/处置/替代路径" % (r.get("id") or r.get("mode"), "/".join(miss)))
    for e in (rep or {}).get("errors", []):
        if e.startswith("BOOKING"):
            out.append("排期冲突 %s：换时段或换替代设备" % e)
    if len(plan.get("controls", [])) < 2 or not any(
            any(t in str(c.get("type", "")).lower() or t in str(c.get("name", "")) for t in NONBLANK_CONTROL)
            for c in plan.get("controls", [])):
        out.append("V4 对照不足：至少 2 个对照且含非空白对照；可从同 case 其他版本/材料补，不能编造")
    if not plan.get("sources") or any(not str(s.get("ref", "")).strip() or not str(s.get("locator", "")).strip()
                                      for s in plan.get("sources", [])):
        out.append("V11 来源不足：每条 source 需 ref + locator（页/段/行）；读材料补，不能编造")
    if not plan.get("confirmations") and not plan.get("assumptions"):
        out.append("V12 缺确认项/假设前提：读材料补安全/伦理/设备/专家确认或未确认前提")
    if any(not str(p.get("basis", "")).strip() for p in plan.get("parameters", [])):
        out.append("V8 参数缺 basis：从设备手册/预实验/文献补依据")
    if len(plan.get("risks", [])) < 3:
        out.append("V9 风险不足 3 条：补失败模式、阈值、处置、替代路径、止损点")
    return out
