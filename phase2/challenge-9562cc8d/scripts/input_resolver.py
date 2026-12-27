#!/usr/bin/env python3
"""input_resolver.py — 读 case/task、发现输入、解析问题、列名/语义匹配。

让 `run_all.py --input /input` 无需手填 --data/--x/--y 也能工作；显式参数仍可覆盖。
"""
import json
import os
import re


def load_case(input_dir="", case_path=""):
    if case_path and os.path.exists(case_path):
        try:
            return json.load(open(case_path, encoding="utf-8-sig")), os.path.abspath(case_path)
        except Exception:  # noqa: BLE001
            return {}, os.path.abspath(case_path)
    if input_dir:
        for n in ("case.json", "case.yml", "case.yaml"):
            p = os.path.join(input_dir, n)
            if os.path.exists(p):
                if n.endswith(".json"):
                    try:
                        return json.load(open(p, encoding="utf-8-sig")), os.path.abspath(p)
                    except Exception:  # noqa: BLE001
                        return {}, os.path.abspath(p)
    return {}, ""


def read_task_text(input_dir="", case=None):
    case = case or {}
    paths = []
    for key in ("task_file", "task_md", "task"):
        v = case.get(key)
        if isinstance(v, str) and v:
            paths.append(v if os.path.isabs(v) else os.path.join(input_dir, v))
    if input_dir:
        paths += [os.path.join(input_dir, "task.md"), os.path.join(input_dir, "README.md")]
    for p in paths:
        if p and os.path.exists(p):
            try:
                return open(p, encoding="utf-8-sig", errors="replace").read()
            except Exception:  # noqa: BLE001
                pass
    return ""


def _norm(s):
    s = str(s or "").lower()
    s = s.replace("（", "(").replace("）", ")")
    s = re.sub(r"[\s_\-\(\)\[\]\{\}/,;:：，。]+", "", s)
    return s


def _names_in_case(case):
    c = case or {}
    for key in ("columns", "column_names", "columns_order", "fields"):
        v = c.get(key)
        if isinstance(v, list):
            out = []
            for x in v:
                if isinstance(x, dict):
                    out.append(str(x.get("name") or x.get("column") or x.get("field") or ""))
                else:
                    out.append(str(x))
            if all(out):
                return out
        if isinstance(v, dict) and key == "fields":
            return [str(x) for x in v.keys()]
    return []


def discover_data_files(input_dir, case):
    """返回 {selected, candidates, reason}；case 点名优先，其次最大表型文件。"""
    case = case or {}
    candidates = []
    named = []
    for key in ("data_file", "data_files", "data", "dataset", "file", "path", "input_file"):
        v = case.get(key)
        if isinstance(v, str) and v:
            named.append(v)
        elif isinstance(v, list):
            named += [x for x in v if isinstance(x, str)]
        elif isinstance(v, dict):
            for k2 in ("file", "path", "name"):
                if isinstance(v.get(k2), str):
                    named.append(v[k2])
    for n in named:
        p = n if os.path.isabs(n) else os.path.join(input_dir, n)
        if os.path.exists(p) and not os.path.isdir(p):
            candidates.append(os.path.abspath(p))
    allowed = (".csv", ".tsv", ".txt", ".data", ".db", ".sqlite", ".sqlite3")
    ignored = {"case.json", "task.md", "readme.md", "readme.txt", "submission.md", "skill.md"}
    if input_dir and os.path.isdir(input_dir):
        for fn in os.listdir(input_dir):
            p = os.path.join(input_dir, fn)
            if not os.path.isfile(p) or fn.lower() in ignored:
                continue
            if os.path.splitext(fn)[1].lower() in allowed and fn.lower().endswith(".names") is False:
                if os.path.abspath(p) not in candidates:
                    candidates.append(os.path.abspath(p))
    if not candidates:
        return {"selected": "", "candidates": [], "reason": "no tabular data file found"}
    # 唯一/点名：若 case 点名，取第一个
    if named:
        selected = candidates[0]
        reason = "case-named data file"
    else:
        # 有 query/table 时优先 SQLite；否则取最大文件
        db = [p for p in candidates if os.path.splitext(p)[1].lower() in (".db", ".sqlite", ".sqlite3")]
        if (case.get("query") or case.get("sql") or case.get("queries") or case.get("table")) and db:
            selected = db[0]
            reason = "SQLite (case query/table)"
        else:
            selected = max(candidates, key=lambda p: os.path.getsize(p))
            reason = "largest tabular file (case data_file absent)"
    return {"selected": selected, "candidates": candidates, "reason": reason}


# 常见 UCI/科研表的中英别名；匹配时做 norm 后包含判断
_ALIASES = {
    "sepallength": ["sepal length", "sepal_length", "花萼长度", "花萼长"],
    "sepalwidth": ["sepal width", "sepal_width", "花萼宽度", "花萼宽"],
    "petallength": ["petal length", "petal_length", "花瓣长度", "花瓣长"],
    "petalwidth": ["petal width", "petal_width", "花瓣宽度", "花瓣宽"],
    "species": ["species", "class", "物种", "类别"],
    "class": ["class", "species", "物种", "类别"],
    "alcohol": ["alcohol", "酒精", "酒精度"],
    "malicacid": ["malic acid", "malic_acid", "苹果酸"],
    "flavanoids": ["flavanoids", "flavanoid", "类黄酮", "黄酮"],
    "proline": ["proline", "脯氨酸"],
    "magnesium": ["magnesium", "镁"],
    "ash": ["ash", "灰分"],
    "age": ["age", "龄期", "养护龄期", "days", "day"],
    "cement": ["cement", "水泥"],
    "compressivestrength": ["compressive strength", "compressive_strength", "strength", "抗压强度", "强度"],
    "strength": ["strength", "抗压强度", "强度", "compressive strength"],
    "treatment": ["treatment", "处理", "组别"],
    "biomass": ["biomass", "生物量"],
    "pid": ["pid", "plant id", "植株编号", "编号"],
    "mixid": ["mix_id", "mix id", "配合比编号"],
    "water": ["water", "水"],
    "fineaggregate": ["fine aggregate", "细骨料", "砂"],
    "coarseaggregate": ["coarse aggregate", "粗骨料", "石"],
    "细胞活力": ["细胞活力", "cell viability", "viability"],
    "处理组": ["处理组", "treatment group", "group"],
    "孵育时间": ["孵育时间", "incubation time", "incubation_time"],
}


def _aliases_for(col):
    base, name = _norm(col.get("base_name")), _norm(col.get("name"))
    out = []
    for key, vals in _ALIASES.items():
        if key in base or base in key:
            out += vals
            continue
        # 只对整词/明确子串做有限匹配，避免短词误伤
        if key in name and len(key) >= 4:
            out += vals
    return out


def _col_candidates(col):
    vals = [col.get("name", ""), col.get("base_name", "")]
    vals += _aliases_for(col)
    seen, out = set(), []
    for v in vals:
        n = _norm(v)
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def mentioned_columns(question, profile):
    q = _norm(question)
    hits = []
    for col in profile.get("columns", []):
        best = 0
        pos = None
        for cand in _col_candidates(col):
            if len(cand) >= 2 and cand in q:
                best = max(best, len(cand))
                p = q.find(cand)
                pos = p if pos is None else min(pos, p)
        if best:
            hits.append((best, pos, col))
    # 按问题文本中首次出现顺序优先；同位置再按匹配长度
    hits.sort(key=lambda x: (x[1] if x[1] is not None else 10 ** 9, -x[0]))
    return [c for _, _, c in hits]


def find_column(name, profile):
    if not name:
        return None
    n = _norm(name)
    for c in profile.get("columns", []):
        if _norm(c.get("name")) == n or _norm(c.get("base_name")) == n:
            return c
    for c in profile.get("columns", []):
        if n in _norm(c.get("name")) or _norm(c.get("name")) in n:
            return c
    for c in profile.get("columns", []):
        for cand in _col_candidates(c):
            if n and (n in cand or cand in n):
                return c
    return None


def _raw_questions(case):
    c = case or {}
    for key in ("questions", "research_questions", "analyses", "tasks"):
        v = c.get(key)
        if not v:
            continue
        if isinstance(v, str):
            return [{"question": v}]
        if isinstance(v, dict):
            out = []
            for k, vv in v.items():
                if isinstance(vv, str):
                    out.append({"id": k, "question": vv})
                elif isinstance(vv, dict):
                    d = dict(vv)
                    d.setdefault("id", k)
                    out.append(d)
            return out
        if isinstance(v, list):
            return [x if isinstance(x, dict) else {"question": str(x)} for x in v]
    one = c.get("question") or c.get("research_question") or c.get("prompt")
    if one:
        return [{"question": str(one)}]
    return []


def parse_questions(case, task_text=""):
    """解析问题并带上显式/顶层覆盖参数。"""
    case = case or {}
    qs = _raw_questions(case)
    if not qs and task_text:
        lines = [ln.strip() for ln in task_text.splitlines() if ln.strip()]
        maybe = []
        for ln in lines:
            if re.match(r"^(Q\d+|问题\s*\d+|\d+[.、)])\s*", ln) and ("?" in ln or "？" in ln or len(ln) > 12):
                maybe.append({"question": re.sub(r"^(Q\d+|问题\s*\d+|\d+[.、)])\s*", "", ln)})
        if maybe:
            qs = maybe[:8]
    if not qs:
        qs = [{"question": "Describe the data and provide a publication-ready figure."}]
    top = {k: case.get(k) for k in ("x", "y", "hue", "group_by", "target", "chart", "stat_method", "method") if case.get(k)}
    out = []
    for i, q in enumerate(qs):
        d = dict(q)
        d.setdefault("id", "Q%d" % (i + 1))
        d["question"] = str(d.get("question") or d.get("text") or d.get("prompt") or d.get("title") or "")
        for k, v in top.items():
            d.setdefault(k, v)
        out.append(d)
    return out
