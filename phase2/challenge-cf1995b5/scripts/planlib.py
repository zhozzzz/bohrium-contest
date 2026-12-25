#!/usr/bin/env python3
"""planlib.py — 实验方案（plan.json）的归一、排期与预算计算、检查（V1–V14）、候选方案比较。

被 run.py / check_plan.py 调用；也可直接 `python scripts/planlib.py --help` 看函数清单（见文件末尾）。
schema 以 SKILL.md 与 assets/plan_schema.json 为准；归一器容忍中英文与常见别名。
"""
import json
import math
import re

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


def normalize_plan(raw, case_id=None):
    """把任意写法的候选方案 dict 归一到 canonical plan。"""
    if not isinstance(raw, dict):
        raw = {}
    g = lambda *names, default=None: _get(raw, *names, default=default)
    plan = {
        "case_id": g("case_id", "方案编号") or case_id or g("id"),
        "title": g("title", "name", "label", "version", "标题", "方案名", default=""),
        "objective": g("objective", "goal", "aim", "目标", "研究目标", default=""),
        "hypotheses": [], "variables": [], "controls": [], "groups": [], "steps": [],
        "equipment": [], "materials": [], "parameters": [], "readouts": [], "risks": [],
        "sources": [], "confirmations": [], "assumptions": [], "constraints": [],
        "budget": {"currency": g("currency", default="CNY"), "cap": None},
        "notes": g("notes", "description", "说明", default=""),
    }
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
                                "supports": _get(s, "supports", "用于", "支持", default="")})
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


def is_dep(role):
    r = str(role or "").strip().lower()
    return r.startswith("depend") or r in ("dep", "outcome", "response", "y", "因变量", "因变") or r.startswith("因变")


def is_indep(role):
    r = str(role or "").strip().lower()
    return r.startswith("indep") or r in ("ind", "treatment", "x", "自变量", "自变") or r.startswith("自变")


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
    need(len(ctrls) >= 2, "V4", "对照只有 %d 个（至少 2 个：空白/溶剂 + 阳性或阴性）" % len(ctrls), W)
    need(any(any(t in str(c.get("type", "")).lower() or t in str(c.get("name", "")) for t in NONBLANK_CONTROL) for c in ctrls),
         "V4", "缺少非空白对照（阳性/阴性/溶剂/剂量梯度）", W)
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
    # V7 预算
    b = budget(plan, cons.get("prices"))
    st["budget_total"] = round(b["total"], 2)
    st["budget_cap"] = b["cap"] if b["cap"] is not None else cons.get("budget_cap")
    cap = b["cap"] if b["cap"] is not None else cons.get("budget_cap")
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
        need(bool(str(p.get("basis", "")).strip()), "V8", "参数 %s 没写依据（设备手册/预实验/文献）" % nm, W)
    # V9 风险
    need(len(plan.get("risks", [])) >= 3, "V9", "风险条目只有 %d 条（建议 ≥3 类失败模式）" % len(plan.get("risks", [])), W)
    for i, r in enumerate(plan.get("risks", []), 1):
        rid = r.get("id") or ("R%d" % i)
        for f in ("mode", "signal", "mitigation", "fallback"):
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
    if any(str(p.get("basis", "")).strip() for p in plan.get("parameters", [])) or plan.get("hypotheses"):
        need(bool(plan.get("sources")), "V11", "没有任何 sources/依据条目（假设与参数的依据无法复核）", W)
    # V12 确认项 / 假设前提
    need(bool(plan.get("confirmations")) or bool(plan.get("assumptions")), "V12",
         "既没有确认项（安全/伦理/设备排期/专家）也没有假设前提", W)
    st["steps"] = len(plan.get("steps", []))
    st["hypotheses"] = len(plan.get("hypotheses", []))
    st["controls"] = len(plan.get("controls", []))
    st["risks"] = len(plan.get("risks", []))
    st["parameters"] = len(plan.get("parameters", []))
    return {"ok": len(E) == 0, "errors": E, "warnings": W, "stats": st}


# ----------------------------------------------------------------- 案例约束
def extract_constraints(case):
    """从 case.json 里尽量挖出：时间上限、预算上限、单价表、设备排期、参数允许域、候选方案。"""
    cons = {"time_limit_min": None, "budget_cap": None, "currency": None,
            "prices": {}, "booking": {}, "domains": {}, "candidates": [], "notes": []}
    items = dig(case)

    # 候选方案：找"list of dicts"，每项含 steps/步骤/procedure 之类
    cand_lists = []
    for k, path, v in items:
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            keys = set()
            for x in v:
                keys |= {str(kk).lower() for kk in x.keys()}
            hit = sum(1 for t in ("steps", "步骤", "procedure", "plan", "steps_list", "parameters", "risks") if t in keys)
            if hit >= 2:
                cand_lists.append((len(v), path, v))
    if cand_lists:
        cand_lists.sort(key=lambda t: -t[0])
        cons["candidates"] = cand_lists[0][2]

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
    return cons


def rank(case, cons=None):
    """评估所有候选方案并排序（可行 → 快/省）。返回 (rows, best_plan_raw)。"""
    cons = cons or extract_constraints(case)
    rows = []
    for i, raw in enumerate(cons.get("candidates") or []):
        plan = normalize_plan(raw, case_id=case.get("case_id") or case.get("id"))
        c = check(plan, cons)
        sch = schedule(plan)
        b = budget(plan, cons.get("prices"))
        # 设备排期超时
        over_booking = []
        for e in plan.get("equipment", []):
            bk = cons.get("booking", {}).get(e.get("name")) or cons.get("booking", {}).get(e.get("id"))
            used = e.get("booked_min")
            if used is None:
                used = sum(s.get("duration_min") or 0 for s in plan.get("steps", []) if (e.get("name") in s.get("equipment", []) or e.get("id") in s.get("equipment", [])))
            if bk is not None and used is not None and used > bk + 1e-9:
                over_booking.append("%s: %s>%s" % (e.get("name"), used, bk))
        rows.append({"index": i, "id": plan.get("title") or ("P%d" % (i + 1)), "plan": plan,
                     "ok": c["ok"] and not over_booking, "n_errors": len(c["errors"]) + len(over_booking),
                     "errors": c["errors"] + ["BOOKING " + x for x in over_booking],
                     "warnings": c["warnings"], "stats": c["stats"],
                     "total_min": round(sch["total_min"], 1), "budget_total": round(b["total"], 2)})
    order = sorted(rows, key=lambda r: (0 if r["ok"] else 1, r["n_errors"], r["budget_total"], r["total_min"]))
    return order


if __name__ == "__main__":
    print("planlib: normalize_plan / schedule / budget / check / extract_constraints / rank")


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
    return out
