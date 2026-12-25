#!/usr/bin/env python3
"""case_rules.py — v3 preflight: 从 case/task/dictionary/workorder 起草规则并选目标表.

设计原则（revision2）：
  * 只执行有来源的规则：workorder / dictionary / unit-QC；默认不推断总体统计、不 impute。
  * 默认关闭 IQR 异常值推断与去重；需要时由 workorder/字典显式开启。
  * 绝不静默拿第一个 CSV：先按 case materials / workorder / 字典字段匹配选表；
    选不出来就如实 partial + uncertainty。
  * case.json、数据字典、workorder 的具体 schema 不固定：用递归键名/角色/表头匹配，
    找不到就写 uncertainty，绝不编造规则。

本模块只返回规则和 preflight，不落盘；run.py 负责写 rules.json / preflight.json /
安全骨架 result.json。
"""
import glob
import json
import os
import re

import dataio


HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RULES_PATH = os.path.join(HERE, "..", "assets", "default_rules.json")
FILE_EXTS = {".csv", ".tsv", ".json", ".md", ".txt", ".db", ".sqlite", ".sqlite3"}
DATA_EXTS = {".csv", ".tsv", ".db", ".sqlite", ".sqlite3"}


# ---- 单位换算表（只在字典/workorder 明确给出单位规则时使用） -----------------
# 单位 -> (维度, 到该维度基准单位的倍率)。温度/任意酶活等单位不做推断。
UNIT_TABLE = {
    # 质量浓度，基准 mg/L
    "mg/l": ("mass_conc", 1.0),
    "g/l": ("mass_conc", 1000.0),
    "μg/l": ("mass_conc", 1e-3),
    "ug/l": ("mass_conc", 1e-3),
    "ng/ml": ("mass_conc", 1e-3),
    "ng/l": ("mass_conc", 1e-6),
    "μg/ml": ("mass_conc", 1.0),
    "ug/ml": ("mass_conc", 1.0),
    "mg/ml": ("mass_conc", 1000.0),
    "g/ml": ("mass_conc", 1e6),
    "mg/dl": ("mass_conc", 10.0),
    "mg/m3": ("mass_conc", 1e-3),
    # 长度，基准 m
    "m": ("length", 1.0),
    "cm": ("length", 1e-2),
    "mm": ("length", 1e-3),
    "μm": ("length", 1e-6),
    "um": ("length", 1e-6),
    "nm": ("length", 1e-9),
    # 质量，基准 g
    "g": ("mass", 1.0),
    "kg": ("mass", 1e3),
    "mg": ("mass", 1e-3),
    "μg": ("mass", 1e-6),
    "ug": ("mass", 1e-6),
    # 体积，基准 L
    "l": ("volume", 1.0),
    "ml": ("volume", 1e-3),
    "μl": ("volume", 1e-6),
    "ul": ("volume", 1e-6),
    # 时间，基准 s
    "s": ("time", 1.0),
    "min": ("time", 60.0),
    "h": ("time", 3600.0),
    "d": ("time", 86400.0),
}


def _s(v):
    return "" if v is None else str(v)


def _norm_key(v):
    s = _s(v).lower().replace("（", "(").replace("）", ")").replace("／", "/")
    s = re.sub(r"[\s_\-]+", "", s)
    return s


def _norm_unit(v):
    s = _s(v).strip().lower().replace("µ", "μ").replace("mcg", "μg")
    s = s.replace("ug", "μg").replace(" ", "")
    return s


def _sha256_text(s):
    import hashlib
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()


def _sha256_file(p):
    import hashlib
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def _read_text(path):
    try:
        return dataio.read_text(path)[0]
    except Exception:  # noqa: BLE001
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()


def _read_json(path):
    return json.loads(_read_text(path).lstrip("\ufeff"))


def _looks_file(s):
    if not isinstance(s, str) or "\n" in s or len(s) > 500:
        return False
    return os.path.splitext(s.strip())[1].lower() in FILE_EXTS


def _resolve(path, bases):
    if not isinstance(path, str):
        return None
    p = path.strip().strip('"').strip("'")
    if not p:
        return None
    candidates = [p]
    # 运行时可能是 /input/...；本地测试/评审时退回到 basename
    if p.startswith("/"):
        candidates.append(os.path.basename(p))
    for base in bases:
        if not base:
            continue
        candidates.append(os.path.join(base, p))
        candidates.append(os.path.join(base, os.path.basename(p)))
    for c in candidates:
        try:
            if os.path.isfile(c):
                return os.path.abspath(c)
        except OSError:
            continue
    return None


def _find_files(input_dir):
    out = []
    for dp, dns, fns in os.walk(input_dir):
        dns[:] = [d for d in dns if d not in ("__pycache__", ".git", ".venv")]
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in FILE_EXTS:
                out.append(os.path.abspath(os.path.join(dp, fn)))
    return sorted(out)


def _ctx_text(ctx):
    return " ".join(_s(x) for x in ctx)


def _iter_path_strings(obj, ctx=()):
    """递归找 case.json 里所有像文件路径的字符串，带父键/角色上下文。"""
    if isinstance(obj, dict):
        role_blob = " ".join(_s(obj.get(k)) for k in
                             ("role", "type", "kind", "purpose", "usage", "label", "title",
                              "name", "description", "desc", "说明"))
        for k, v in obj.items():
            c2 = ctx + (str(k),)
            if isinstance(v, str) and _looks_file(v):
                yield {"ctx": c2, "key": str(k), "value": v, "role": role_blob,
                       "context": _ctx_text(c2), "parent": obj}
            elif isinstance(v, (dict, list)):
                yield from _iter_path_strings(v, c2)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, str) and _looks_file(v):
                yield {"ctx": ctx + (str(i),), "key": str(i), "value": v, "role": "",
                       "context": _ctx_text(ctx + (str(i),)), "parent": None}
            elif isinstance(v, (dict, list)):
                yield from _iter_path_strings(v, ctx + (str(i),))


_IGNORE_CTX = re.compile(r"outputcontract|requiredfiles|expectedoutputs|artifacts|figures|preview|deck|assetmap", re.I)
_WORKORDER_RE = re.compile(r"workorder|workorder|cleaningorder|cleaningworkorder|作业单|工作单|清洗要求|清洗工单", re.I)
_DICT_RE = re.compile(r"dictionary|dictionary|dict|codebook|数据字典|字段字典|字段说明|变量字典", re.I)
_QC_RE = re.compile(r"(?:^|[^a-z])qc(?:[^a-z]|$)|qualitycontrol|unitrule|unitqc|质控|规则表", re.I)
_DATA_RE = re.compile(r"datatable|datafile|dataset|rawdata|inputdata|数据表|数据文件|待清洗|\bdata\b|\btable\b|\binput\b|^数据$|^输入$", re.I)


def _classify(entry):
    blob = " ".join([_s(entry.get("role")), _s(entry.get("context")), os.path.basename(_s(entry.get("value")))]).lower()
    if _IGNORE_CTX.search(blob):
        return None
    if _WORKORDER_RE.search(blob):
        return "workorder"
    if _DICT_RE.search(blob):
        return "dictionary"
    if _QC_RE.search(blob):
        return "dictionary"
    if _DATA_RE.search(blob):
        return "data"
    return None


def _collect_case_sources(case, input_dir):
    """Return dict role -> list of {path,source,inline,obj,text,ctx}."""
    out = {"data": [], "dictionary": [], "workorder": []}
    bases = [input_dir]
    seen = set()
    for ent in _iter_path_strings(case):
        role = _classify(ent)
        if not role:
            continue
        p = _resolve(ent["value"], bases)
        if p:
            key = (role, p)
            if key in seen:
                continue
            seen.add(key)
            out[role].append({"path": p, "source": "case:%s" % ent["context"], "ctx": ent["context"]})
    # materials 里角色已足够明确、但 path 可能没有扩展名的，也尝试 basename 列表
    for ent in _iter_path_strings(case):
        role = _classify(ent)
        if not role:
            continue
        p = _resolve(ent["value"], bases)
        if p is None:
            bn = os.path.basename(_s(ent["value"]))
            for f in _find_files(input_dir):
                if os.path.basename(f) == bn and (role, f) not in seen:
                    seen.add((role, f))
                    out[role].append({"path": f, "source": "case:%s" % ent["context"], "ctx": ent["context"]})
    # 文件名扫描（case.json 不会写 materials 时也可用）
    for f in _find_files(input_dir):
        bn = os.path.basename(f).lower()
        role = None
        if _WORKORDER_RE.search(bn):
            role = "workorder"
        elif _DICT_RE.search(bn):
            role = "dictionary"
        if role and (role, f) not in seen:
            # 不要把 task.md 当 dictionary/workorder；task 单独处理
            if bn in ("task.md", "task.txt") or bn == "case.json":
                continue
            seen.add((role, f))
            out[role].append({"path": f, "source": "filename:%s" % bn, "ctx": "filename"})
    return out


def _case_explicit_sources(case, input_dir, key_names):
    """按 case.json 顶层/嵌套键抓 inline workorder/dictionary（字符串或对象）。"""
    found = []
    bases = [input_dir]

    def walk(o, ctx=()):
        if isinstance(o, dict):
            for k, v in o.items():
                kk = _norm_key(k)
                c2 = ctx + (str(k),)
                if kk in key_names:
                    if isinstance(v, str):
                        p = _resolve(v, bases)
                        if p:
                            found.append({"path": p, "source": "case:%s" % _ctx_text(c2), "inline": None})
                        else:
                            found.append({"path": None, "source": "case:%s" % _ctx_text(c2), "inline": v})
                    elif isinstance(v, (dict, list)):
                        found.append({"path": None, "source": "case:%s" % _ctx_text(c2), "inline": v})
                if isinstance(v, (dict, list)):
                    walk(v, c2)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                if isinstance(v, (dict, list)):
                    walk(v, ctx + (str(i),))

    walk(case)
    return found


def _task_workorder_sections(task_text):
    """只取 task.md 里明确写出的 workorder 段，避免把题面总述里的“重复记录”当命令。"""
    out = []
    lines = task_text.splitlines()
    pat_head = re.compile(
        r"^\s*(?:#+\s*)?(?:cleaning\s+|clean\s+)?work\s*order\s*[:：-]\s*(.+)$", re.I)
    pat_head_cn = re.compile(r"^\s*(?:#+\s*)?(?:清洗工单|清洗工作单|清洗要求|作业单)\s*[:：-]\s*(.+)$")
    pat_heading = re.compile(
        r"^\s*(?:#+\s*)?(?:cleaning\s+|clean\s+)?work\s*order\s*$", re.I)
    i = 0
    while i < len(lines):
        line = lines[i]
        m = pat_head.match(line) or pat_head_cn.match(line)
        if m:
            out.append(m.group(1).strip())
            i += 1
            continue
        if pat_heading.match(line):
            chunk = []
            j = i + 1
            while j < len(lines) and j < i + 12:
                if lines[j].strip().startswith("#"):
                    break
                if lines[j].strip():
                    chunk.append(lines[j].strip())
                j += 1
            if chunk:
                out.append(" ".join(chunk))
            i = j
            continue
        i += 1
    return out


def _extract_targets_from_text(text, candidate_paths):
    """从 workorder 文本里抓 .csv/.tsv 文件名；不抓 dictionary/workorder 自己。"""
    names = []
    for m in re.finditer(r"([A-Za-z0-9_\-./\\\u4e00-\u9fff()（）]+?\.(?:csv|tsv))", text, re.I):
        tok = m.group(1).strip().strip("`'\"")
        bn = os.path.basename(tok).lower()
        if _IGNORE_CTX.search(tok) or _DICT_RE.search(bn) or _WORKORDER_RE.search(bn):
            continue
        names.append(tok)
    # 命中候选表（按 basename/完整路径）
    hit = []
    for c in candidate_paths:
        cb = os.path.basename(c)
        for n in names:
            if os.path.basename(n) == cb or c.replace("\\", "/").endswith(n.replace("\\", "/")):
                if c not in hit:
                    hit.append(c)
    return hit, names


# ---- 字典解析 ---------------------------------------------------------------
def _norm_desc(field, raw, source):
    d = {"field": _s(field).strip(), "source": source, "raw": raw}
    if not d["field"]:
        return None
    if isinstance(raw, str):
        raw = {"description": raw}
    if not isinstance(raw, dict):
        raw = {}
    normalized = {_norm_key(k): v for k, v in raw.items()}

    def pick(*keys):
        for k in keys:
            if k in raw and raw[k] not in (None, ""):
                return raw[k]
            nk = _norm_key(k)
            if nk in normalized and normalized[nk] not in (None, ""):
                return normalized[nk]
        return None

    d["description"] = _s(pick("description", "desc", "说明", "含义", "meaning", "comment"))
    d["unit"] = pick("unit", "单位", "target_unit", "targetunit", "unit_target")
    d["target_unit"] = pick("target", "target_unit", "targetunit", "目标单位")
    d["units"] = pick("units", "allowed_units", "allowedunits", "单位列表", "允许单位")
    d["factors"] = pick("factors", "unit_factors", "conversions", "unit_conversions", "换算因子")
    d["limits"] = pick("limits", "range", "valid_range", "范围", "上下限", "qc_range")
    d["min"] = pick("min", "minimum", "lo", "lower", "下限")
    d["max"] = pick("max", "maximum", "hi", "upper", "上限")
    d["qc"] = pick("qc", "QC", "rule", "规则", "qc_rule", "quality_control", "质控", "校验")
    d["missing"] = pick("missing", "missing_code", "missing_codes", "missing_values", "缺失", "缺失码", "missing_token")
    d["sentinels"] = pick("sentinels", "sentinel", "invalid", "invalid_codes", "哨兵", "哨兵值", "无效值")
    d["not_detected"] = pick("not_detected", "not_detected_tokens", "未检测", "nd")
    d["round"] = pick("round", "precision", "decimals", "小数位", "有效位")
    d["type"] = pick("type", "dtype", "类型")
    d["lowercase"] = pick("lowercase", "小写")
    d["categories"] = pick("categories", "categorical_map", "allowed", "allowed_values", "允许值", "分类")
    d["dedup"] = pick("dedup_key", "dedup", "duplicate_key", "去重键")
    d["outlier_iqr_k"] = pick("outlier_iqr_k", "iqr_k", "iqr")
    d["lod_policy"] = pick("lod_policy", "lod", "检出限策略")
    d["encoding"] = pick("encoding", "编码")
    d["storage"] = pick("storage", "storage_fault", "存储故障")
    return d


def _descriptor_from_mapping(obj, source, out):
    if isinstance(obj, dict):
        # wrapper
        for wk in ("fields", "columns", "metrics", "variables", "schema", "数据字典", "variables_meta", "properties"):
            if wk in obj and isinstance(obj[wk], (list, dict)):
                _descriptor_from_mapping(obj[wk], source, out)
                return
        # a single descriptor?
        f = None
        for k in ("field", "name", "column", "字段", "指标", "变量", "metric", "item"):
            if k in obj and isinstance(obj[k], str):
                f = obj[k]
                break
        if f and any(k in obj for k in ("unit", "qc", "limits", "type", "description", "说明", "含义", "缺失码", "sentinels")):
            nd = _norm_desc(f, obj, source)
            if nd:
                out.append(nd)
            return
        # mapping field -> descriptor
        for k, v in obj.items():
            if _norm_key(k) in ("name", "title", "version", "description", "schema", "source", "notes"):
                continue
            if isinstance(v, (dict, str)):
                nd = _norm_desc(k, v, source)
                if nd:
                    out.append(nd)
        return
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, dict):
                f = None
                for k in ("field", "name", "column", "字段", "指标", "变量", "metric", "item"):
                    if isinstance(v.get(k), str):
                        f = v[k]
                        break
                if f:
                    nd = _norm_desc(f, v, "%s[%d]" % (source, i))
                    if nd:
                        out.append(nd)
                else:
                    _descriptor_from_mapping(v, "%s[%d]" % (source, i), out)


def _parse_dictionary_source(src):
    """src: {path, inline, source}. Return (descriptors, meta)."""
    out = []
    path = src.get("path")
    inline = src.get("inline")
    srcname = src.get("source") or (os.path.basename(path) if path else "inline")
    if inline is not None:
        _descriptor_from_mapping(inline, srcname, out)
        return out, {"path": None, "source": srcname, "format": "inline"}
    if path:
        ext = os.path.splitext(path)[1].lower()
        if ext == ".json":
            obj = _read_json(path)
            _descriptor_from_mapping(obj, "dictionary:%s" % os.path.basename(path), out)
        elif ext in (".csv", ".tsv", ".txt"):
            try:
                t = dataio.load_table(path)
            except Exception:  # noqa: BLE001
                t = {"columns": [], "rows": []}
            cols = t.get("columns") or []
            # field 列
            fcol = None
            for c in cols:
                if _norm_key(c) in ("field", "name", "column", "字段", "指标", "变量", "metric", "item", "字段名", "变量名"):
                    fcol = c
                    break
            if fcol:
                for i, r in enumerate(t.get("rows") or []):
                    f = r.get(fcol)
                    if f in (None, ""):
                        continue
                    raw = {c: r.get(c) for c in cols if c != fcol and r.get(c) not in (None, "")}
                    nd = _norm_desc(f, raw, "dictionary:%s row %d" % (os.path.basename(path), i + 2))
                    if nd:
                        out.append(nd)
            else:
                # 文本/CSV 表格：按 pipe/逗号的内容尝试字段名匹配
                txt = _read_text(path)
                # 复用文本解析（下面）
                out.extend(_parse_dictionary_text(txt, os.path.basename(path)))
        else:
            txt = _read_text(path)
            out.extend(_parse_dictionary_text(txt, os.path.basename(path)))
        return out, {"path": path, "source": srcname, "format": ext}
    return out, {"path": None, "source": srcname, "format": "unknown"}


def _parse_dictionary_text(txt, name):
    out = []
    # Markdown/pipe 表头
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    header = None
    for i, l in enumerate(lines):
        if "|" in l and l.count("|") >= 2:
            cells = [c.strip() for c in l.strip("|").split("|")]
            if header is None:
                header = cells
                continue
            if all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c):
                continue
            if header:
                row = {}
                for k, v in zip(header, cells):
                    row[k] = v
                f = None
                for k in header:
                    if _norm_key(k) in ("field", "name", "column", "字段", "指标", "变量", "metric"):
                        f = row.get(k)
                        break
                if f:
                    fcol = None
                    for k in header:
                        if _norm_key(k) in ("field", "name", "column", "字段", "指标", "变量", "metric"):
                            fcol = k
                            break
                    raw = {k: v for k, v in row.items() if k != fcol}
                    nd = _norm_desc(f, raw, "dictionary:%s" % name)
                    if nd:
                        out.append(nd)
    if out:
        return out
    # 简单 `- field: description` / `field: ...` 行
    for l in lines:
        m = re.match(r"^\s*[-*]?\s*([^:：|]{1,80})[:：]\s*(.+)$", l)
        if not m:
            continue
        f, rest = m.group(1).strip(), m.group(2).strip()
        if _norm_key(f) in ("note", "notes", "说明", "description", "version", "备注"):
            continue
        nd = _norm_desc(f, {"description": rest}, "dictionary:%s" % name)
        if nd:
            out.append(nd)
    return out


def _merge_dictionary_sources(sources, input_dir):
    descs = []
    metas = []
    for src in sources:
        try:
            ds, meta = _parse_dictionary_source(src)
        except Exception as e:  # noqa: BLE001
            ds, meta = [], {"path": src.get("path"), "source": src.get("source"), "error": str(e)}
        descs.extend(ds)
        metas.append(meta)
    # 按 field 合并（后出现的非空字段覆盖；source 保留列表）
    by = {}
    order = []
    for d in descs:
        f = d.get("field")
        if not f:
            continue
        if f not in by:
            by[f] = d
            order.append(f)
        else:
            prev = by[f]
            for k, v in d.items():
                if v not in (None, "", [], {}) and k not in ("raw",):
                    prev[k] = v
            prev["source"] = (prev.get("source", "") + " + " + d.get("source", "")).strip(" +")
    return [by[f] for f in order], metas


def _parse_limits(desc):
    # limits 可能是 list/dict/字符串
    lim = desc.get("limits")
    lo, hi = desc.get("min"), desc.get("max")
    if isinstance(lim, (list, tuple)) and len(lim) == 2:
        try:
            return [float(lim[0]) if lim[0] not in (None, "") else None,
                    float(lim[1]) if lim[1] not in (None, "") else None]
        except (TypeError, ValueError):
            pass
    if isinstance(lim, dict):
        lo = lim.get("min", lim.get("lo", lim.get("lower", lo)))
        hi = lim.get("max", lim.get("hi", lim.get("upper", hi)))
    if lo is not None or hi is not None:
        try:
            return [float(lo) if lo not in (None, "") else None,
                    float(hi) if hi not in (None, "") else None]
        except (TypeError, ValueError):
            pass
    txt = " ".join(_s(x) for x in (lim, desc.get("qc")) if x)
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:-|–|~|至|到|,|，)\s*(-?\d+(?:\.\d+)?)", txt)
    if m:
        return [float(m.group(1)), float(m.group(2))]
    return None


def _parse_missing_tokens(v):
    out = []
    if v is None:
        return out
    if isinstance(v, (list, tuple)):
        vals = v
    elif isinstance(v, dict):
        vals = []
        for k in ("missing_tokens", "missing", "codes", "values", "缺失码"):
            if k in v:
                vals += v[k] if isinstance(v[k], list) else [v[k]]
    else:
        vals = re.split(r"[,，;；|]\s*|\s+", _s(v))
    for x in vals:
        x = _s(x).strip()
        if x and x not in out:
            out.append(x)
    return out


def _parse_sentinels(v):
    vals = []
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        vals = list(v)
    elif isinstance(v, dict):
        for k in ("sentinels", "sentinel", "codes", "values", "invalid"):
            if k in v:
                vals += v[k] if isinstance(v[k], list) else [v[k]]
    else:
        vals = re.findall(r"-?\d+(?:\.\d+)?", _s(v))
    out = []
    for x in vals:
        try:
            f = float(_s(x).strip())
            if f not in out:
                out.append(f)
        except ValueError:
            continue
    return out


def _unit_options(desc):
    """Return (target, factors) or (None, None). 只在字典/workorder 给出单位时调用。"""
    target = desc.get("target_unit") or desc.get("unit")
    allowed = desc.get("units")
    factors = desc.get("factors")
    if isinstance(factors, dict):
        f2 = {}
        for k, v in factors.items():
            try:
                f2[_s(k).strip()] = float(v)
            except (TypeError, ValueError):
                continue
        if f2:
            if not target:
                target = next(iter(f2))
            return _s(target), f2
    units = []
    if isinstance(allowed, dict):
        # 可能 {"mg/L": 1, "μg/L": 0.001}; 也可能是 {unit: description}
        cand = {}
        for k, v in allowed.items():
            try:
                cand[_s(k).strip()] = float(v)
            except (TypeError, ValueError):
                pass
        if cand:
            if not target:
                # 找值为 1 的作为目标，否则第一个
                target = next((k for k, v in cand.items() if v == 1.0), next(iter(cand)))
            return _s(target), cand
        units = list(allowed.keys())
    elif isinstance(allowed, (list, tuple)):
        units = [_s(x).strip() for x in allowed if _s(x).strip()]
    elif isinstance(allowed, str):
        units = [x.strip() for x in re.split(r"[,，;；|]|\s+or\s+|或", allowed) if x.strip()]
    if target:
        t = _s(target).strip()
        if units and t not in units:
            units.append(t)
        # 只有 target 时也给出 target->1，以便识别 target 单位；其他单位记为 unknown
        if not units:
            units = [t]
        dim_t = UNIT_TABLE.get(_norm_unit(t))
        out = {}
        for u in units:
            nu, nt = _norm_unit(u), _norm_unit(t)
            if nu == nt:
                out[u] = 1.0
            elif dim_t and UNIT_TABLE.get(nu) and UNIT_TABLE[nu][0] == dim_t[0]:
                out[u] = UNIT_TABLE[nu][1] / dim_t[1]
            else:
                # 未知/跨维度：不猜，保留未识别单位
                out[u] = None
        # 移除无法换算的条目，避免 clean.py float(None)
        out = {k: v for k, v in out.items() if v is not None}
        if out:
            return t, out
    return None, None


def _apply_descriptor_to_rules(desc, rules, rule_sources, audit):
    f = desc.get("field")
    if not f:
        return
    src = desc.get("source") or "dictionary"
    # units
    tu, tf = _unit_options(desc)
    if tu and tf:
        rules.setdefault("units", {})[f] = {"target": tu, "factors": tf}
        rule_sources.setdefault("units", {})[f] = src
        audit.append({"field": f, "rule": "units", "target": tu, "factors": tf, "source": src})
    # limits
    lim = _parse_limits(desc)
    if lim:
        rules.setdefault("limits", {})[f] = lim
        rule_sources.setdefault("limits", {})[f] = src
        audit.append({"field": f, "rule": "limits", "value": lim, "source": src})
    # round
    r = desc.get("round")
    if r not in (None, ""):
        try:
            rules.setdefault("round", {})[f] = int(float(r))
            rule_sources.setdefault("round", {})[f] = src
            audit.append({"field": f, "rule": "round", "value": int(float(r)), "source": src})
        except (TypeError, ValueError):
            pass
    # lowercase
    if desc.get("lowercase") in (True, "true", "yes", "1", "是"):
        if f not in rules.get("lowercase", []):
            rules.setdefault("lowercase", []).append(f)
        rule_sources.setdefault("lowercase", {})[f] = src
        audit.append({"field": f, "rule": "lowercase", "source": src})
    # categorical / allowed values
    cats = desc.get("categories")
    if isinstance(cats, dict):
        rules.setdefault("categorical_map", {})[f] = cats
        rule_sources.setdefault("categorical_map", {})[f] = src
        audit.append({"field": f, "rule": "categorical_map", "source": src})
    # missing / sentinel / not_detected：字典指标级规则只作用于该列，绝不污染备注等文本列
    missing_vals = _parse_missing_tokens(desc.get("missing"))
    missing_text, missing_num = [], []
    for v in missing_vals:
        if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", _s(v).strip()):
            missing_num.append(v)
        else:
            missing_text.append(v)
    if missing_text:
        for v in missing_text:
            if v not in rules.setdefault("missing_tokens_by_field", {}).setdefault(f, []):
                rules["missing_tokens_by_field"][f].append(v)
        rule_sources.setdefault("missing_tokens_by_field", {})[f] = src
        audit.append({"field": f, "rule": "missing_tokens_by_field", "values": missing_text, "source": src})
    if missing_num:
        for v in missing_num:
            fv = float(v)
            if fv not in rules.setdefault("sentinels_by_field", {}).setdefault(f, []):
                rules["sentinels_by_field"][f].append(fv)
        rule_sources.setdefault("sentinels_by_field", {})[f] = src
        audit.append({"field": f, "rule": "sentinels_by_field", "values": missing_num, "source": src})
    nd_vals = _parse_missing_tokens(desc.get("not_detected"))
    if nd_vals:
        for v in nd_vals:
            if v not in rules.setdefault("not_detected_tokens_by_field", {}).setdefault(f, []):
                rules["not_detected_tokens_by_field"][f].append(v)
        rule_sources.setdefault("not_detected_tokens_by_field", {})[f] = src
        audit.append({"field": f, "rule": "not_detected_tokens_by_field", "values": nd_vals, "source": src})
    sent = _parse_sentinels(desc.get("sentinels"))
    if sent:
        for v in sent:
            if v not in rules.setdefault("sentinels_by_field", {}).setdefault(f, []):
                rules["sentinels_by_field"][f].append(v)
        rule_sources.setdefault("sentinels_by_field", {})[f] = src
        audit.append({"field": f, "rule": "sentinels_by_field", "values": sent, "source": src})
    if desc.get("lod_policy") in ("keep", "missing", "half"):
        rules["lod_policy"] = desc["lod_policy"]
        rule_sources["lod_policy"] = src
    # 日期：只有字典显式日期类型/格式/ISO，或列内混格式（auto）才转换
    qc = _s(desc.get("qc"))
    typ = _s(desc.get("type")).lower()
    if ("date" in typ or "日期" in typ or "时间" in typ or
            re.search(r"ISO\s*8601|日期格式|date\s*format|统一日期|转换为\s*ISO", qc, re.I)):
        rules.setdefault("date_convert_by_field", {})[f] = "always"
        rule_sources.setdefault("date_by_field", {})[f] = src
        audit.append({"field": f, "rule": "date_convert", "value": "always", "source": src})
    if re.search(r"(?:do not|don't|no|不要|不做|禁止|never|不|保留|keep).{0,20}(?:convert|转换|normalize).{0,10}(?:date|日期)|保留日期|keep\s+date", qc, re.I):
        rules.setdefault("date_convert_by_field", {})[f] = "never"
        rule_sources.setdefault("date_by_field", {})[f] = src + " (explicit keep)"
        audit.append({"field": f, "rule": "date_convert", "value": "never", "source": src})
    # dedup: 仅在字典显式给出 dedup 键/布尔时
    if desc.get("dedup") not in (None, "", False, "false", "no", "否", "0"):
        rules["dedup_enabled"] = True
        keys = desc["dedup"]
        if keys is True or keys == "true" or keys == "yes" or keys == "是":
            keys = [f]
        elif isinstance(keys, str):
            keys = [x.strip() for x in re.split(r"[,，;；|]", keys) if x.strip()]
        elif not isinstance(keys, list):
            keys = [f]
        for k in keys:
            if k and k not in rules.setdefault("dedup_key", []):
                rules["dedup_key"].append(k)
        rule_sources["dedup"] = src
        audit.append({"field": f, "rule": "dedup", "keys": keys, "source": src})
    # outlier IQR: 仅在字典显式给出时
    if desc.get("outlier_iqr_k") not in (None, "", False, "false", "no", "否"):
        try:
            rules["outlier_iqr_k"] = float(desc["outlier_iqr_k"])
        except (TypeError, ValueError):
            rules["outlier_iqr_k"] = 1.5
        rule_sources["outlier"] = src
        audit.append({"field": f, "rule": "outlier_iqr_k", "value": rules["outlier_iqr_k"], "source": src})
    # QC text: 仅明确关键词才启用；否定优先
    qc = _s(desc.get("qc"))
    if qc:
        if re.search(r"(?:do not|don't|no|不要|不做|禁止|never|不).{0,20}(?:iqr|outlier|异常|离群)", qc, re.I):
            # 明确禁止 IQR；不覆盖已明确开启的字典值？以更严格的显式禁令为准
            rules["outlier_iqr_k"] = None
            rule_sources["outlier"] = src + " (explicit no-IQR)"
        elif re.search(r"(?:^|[^a-z])iqr|outlier|异常值|离群", qc, re.I) and not re.search(r"No\s+IQR|不使用|不做", qc, re.I):
            if rules.get("outlier_iqr_k") in (None, "", False):
                rules["outlier_iqr_k"] = 1.5
            rule_sources["outlier"] = src
            audit.append({"field": f, "rule": "outlier_iqr_k", "value": rules["outlier_iqr_k"], "source": src})
        if re.search(r"(?:do not|don't|no|不要|不做|禁止|never|不).{0,20}(?:dedup|duplicate|去重|重复)", qc, re.I):
            rules["dedup_enabled"] = False
            rule_sources["dedup"] = src + " (explicit no-dedup)"
        elif re.search(r"dedup|duplicate|去重", qc, re.I):
            rules["dedup_enabled"] = True
            rule_sources["dedup"] = src
        if re.search(r"(?:do not|don't|no|不要|不做|禁止|never|不).{0,20}(?:imput|fill|填补|均值|中位数|众数)", qc, re.I):
            rules["impute_policy"] = "none"
            rule_sources["impute"] = src + " (explicit no-impute)"


# ---- workorder 解析 ---------------------------------------------------------
def _merge_workorder_obj(obj, rules, rule_sources, audit, src, state):
    if isinstance(obj, list):
        for x in obj:
            _merge_workorder_obj(x, rules, rule_sources, audit, src, state)
        return
    if isinstance(obj, str):
        _merge_workorder_text(obj, rules, rule_sources, audit, src, state)
        return
    if not isinstance(obj, dict):
        return
    # target
    for k in ("target_file", "target_table", "data_file", "data_table", "input_file", "input", "table", "path", "file"):
        v = obj.get(k)
        if isinstance(v, str) and _looks_file(v):
            state["target_paths"].append({"path": v, "source": src + ":" + k})
    # explicit units/limits/rules
    for k in ("units", "unit_rules", "unit_conversions"):
        if isinstance(obj.get(k), dict):
            for f, cfg in obj[k].items():
                if isinstance(cfg, dict):
                    rules.setdefault("units", {})[f] = cfg
                elif isinstance(cfg, (list, tuple)) and len(cfg) == 2:
                    rules.setdefault("units", {})[f] = {"target": cfg[0], "factors": cfg[1]}
                rule_sources.setdefault("units", {})[f] = src + ":" + k
                audit.append({"field": f, "rule": "units", "source": src + ":" + k})
    if isinstance(obj.get("limits"), dict):
        for f, v in obj["limits"].items():
            lim = _parse_limits({"limits": v})
            if lim:
                rules.setdefault("limits", {})[f] = lim
                rule_sources.setdefault("limits", {})[f] = src + ":limits"
                audit.append({"field": f, "rule": "limits", "source": src + ":limits"})
    for k in ("rules", "cleaning_rules", "field_rules"):
        if isinstance(obj.get(k), dict):
            for f, cfg in obj[k].items():
                if isinstance(cfg, dict):
                    d = _norm_desc(f, cfg, src + ":" + k)
                    if d:
                        _apply_descriptor_to_rules(d, rules, rule_sources, audit)
    # dedup
    if "dedup_enabled" in obj:
        rules["dedup_enabled"] = bool(obj.get("dedup_enabled"))
        rule_sources["dedup"] = src + ":dedup_enabled"
    if "dedup" in obj:
        v = obj["dedup"]
        if isinstance(v, bool):
            rules["dedup_enabled"] = v
            rule_sources["dedup"] = src + ":dedup"
        elif isinstance(v, dict):
            rules["dedup_enabled"] = bool(v.get("enabled", True))
            keys = v.get("key", v.get("keys", v.get("columns", [])))
            if isinstance(keys, str):
                keys = [x.strip() for x in re.split(r"[,，;；|]", keys) if x.strip()]
            if keys:
                rules["dedup_key"] = list(keys)
            rule_sources["dedup"] = src + ":dedup"
            audit.append({"rule": "dedup", "keys": keys, "source": src + ":dedup"})
        elif isinstance(v, str):
            if re.search(r"no|false|不要|不", v, re.I):
                rules["dedup_enabled"] = False
                rule_sources["dedup"] = src + ":dedup"
            else:
                rules["dedup_enabled"] = True
                rule_sources["dedup"] = src + ":dedup"
        elif isinstance(v, list):
            rules["dedup_enabled"] = True
            rules["dedup_key"] = list(v)
            rule_sources["dedup"] = src + ":dedup"
            audit.append({"rule": "dedup", "keys": v, "source": src + ":dedup"})
    # outlier / IQR
    for k in ("outlier", "outliers", "iqr", "outlier_iqr", "outlier_rule"):
        if k in obj:
            v = obj[k]
            if isinstance(v, dict):
                en = v.get("enabled", True)
                kval = v.get("k", v.get("outlier_iqr_k", 1.5))
                if en:
                    rules["outlier_iqr_k"] = float(kval)
                    rule_sources["outlier"] = src + ":" + k
                else:
                    rules["outlier_iqr_k"] = None
                    rule_sources["outlier"] = src + ":" + k + " (disabled)"
            elif v is False or (isinstance(v, str) and re.search(r"no|false|不要|不", v, re.I)):
                rules["outlier_iqr_k"] = None
                rule_sources["outlier"] = src + ":" + k + " (disabled)"
            elif v is True:
                rules["outlier_iqr_k"] = 1.5
                rule_sources["outlier"] = src + ":" + k
            elif isinstance(v, str) and re.search(r"iqr|outlier|异常|离群", v, re.I):
                rules["outlier_iqr_k"] = 1.5
                rule_sources["outlier"] = src + ":" + k
    # imputation
    if "impute" in obj or "imputation" in obj or "fill" in obj:
        v = obj.get("impute", obj.get("imputation", obj.get("fill")))
        if v in (False, "false", "none", "no", "不要", "不填补"):
            rules["impute_policy"] = "none"
            rule_sources["impute"] = src + ":impute (disabled)"
        elif v not in (None, "", True, "true", "yes"):
            state["impute_requested"] = _s(v)
            rules["impute_policy"] = _s(v)
            rule_sources["impute"] = src + ":impute"
    # missing / sentinels / lod
    for key, target in (("missing_tokens", "missing_tokens"), ("not_detected_tokens", "not_detected_tokens")):
        vals = _parse_missing_tokens(obj.get(key))
        if vals:
            for v in vals:
                if v not in rules.setdefault(target, []):
                    rules[target].append(v)
            rule_sources[target] = src + ":" + key
    for key in ("sentinels", "sentinel", "invalid_codes"):
        vals = _parse_sentinels(obj.get(key))
        if vals:
            for v in vals:
                if v not in rules.setdefault("sentinels", []):
                    rules["sentinels"].append(v)
            rule_sources["sentinels"] = src + ":" + key
    if obj.get("lod_policy") in ("keep", "half", "missing"):
        rules["lod_policy"] = obj["lod_policy"]
        rule_sources["lod_policy"] = src + ":lod_policy"
    for k in ("date_convert", "date_format", "dates", "date_rules"):
        if k in obj:
            v = obj.get(k)
            if isinstance(v, dict):
                mode = v.get("mode", v.get("convert", v.get("enabled")))
                if mode is True:
                    rules["date_convert"] = "always"
                elif mode is False:
                    rules["date_convert"] = "never"
                elif isinstance(mode, str) and mode.lower() in ("auto", "always", "never", "keep"):
                    rules["date_convert"] = mode.lower()
                rule_sources["date"] = src + ":" + k
            elif isinstance(v, bool):
                rules["date_convert"] = "always" if v else "never"
                rule_sources["date"] = src + ":" + k
            elif isinstance(v, str):
                vl = v.lower()
                if vl in ("auto", "always", "never", "keep"):
                    rules["date_convert"] = vl
                elif "iso" in vl or "convert" in vl or "转换" in vl:
                    rules["date_convert"] = "always"
                elif "keep" in vl or "保留" in vl:
                    rules["date_convert"] = "never"
                rule_sources["date"] = src + ":" + k
    if obj.get("encoding") or obj.get("storage") or obj.get("storage_fault"):
        state["storage_notes"].append(src + ":" + _s(obj.get("encoding") or obj.get("storage") or obj.get("storage_fault")))
    if obj.get("dictionary") or obj.get("data_dictionary"):
        v = obj.get("dictionary") or obj.get("data_dictionary")
        if isinstance(v, str) and _looks_file(v):
            state["dictionary_paths"].append({"path": v, "source": src + ":dictionary"})
        elif isinstance(v, (dict, list)):
            state["dictionary_inline"].append({"inline": v, "source": src + ":dictionary"})


def _merge_workorder_text(text, rules, rule_sources, audit, src, state):
    t = _s(text)
    # target file
    for m in re.finditer(r"([A-Za-z0-9_\-./\\\u4e00-\u9fff()（）]+?\.(?:csv|tsv))", t, re.I):
        tok = m.group(1).strip().strip("`'\"")
        if not _DICT_RE.search(os.path.basename(tok)) and not _WORKORDER_RE.search(os.path.basename(tok)):
            state["target_paths"].append({"path": tok, "source": src})
    # 否定/红线
    no_iqr = re.search(r"(?:do not|don't|no|不要|不做|禁止|never|不).{0,30}(?:iqr|outlier|异常值|离群)", t, re.I)
    no_dedup = re.search(r"(?:do not|don't|no|不要|不做|禁止|never|不).{0,30}(?:dedup|duplicate|去重|删除重复)", t, re.I)
    no_impute = re.search(r"(?:do not|don't|no|不要|不做|禁止|never|不).{0,30}(?:imput|fill|填补|均值|中位数|众数)", t, re.I)
    if re.search(r"do not infer|不要推断|no inference|不做总体|不做统计推断", t, re.I):
        state["redline_no_inference"] = True
    if no_impute:
        rules["impute_policy"] = "none"
        rule_sources["impute"] = src + " (explicit no-impute)"
    if no_iqr:
        rules["outlier_iqr_k"] = None
        rule_sources["outlier"] = src + " (explicit no-IQR)"
    elif re.search(r"(?:iqr|outlier|异常值|离群)", t, re.I) and re.search(r"(?:flag|marked?|标记|检测|detect|report|IQR)", t, re.I):
        rules["outlier_iqr_k"] = 1.5
        rule_sources["outlier"] = src
    if no_dedup:
        rules["dedup_enabled"] = False
        rule_sources["dedup"] = src + " (explicit no-dedup)"
    elif re.search(r"(?:dedup|deduplicate|去重|删除重复)", t, re.I):
        rules["dedup_enabled"] = True
        rule_sources["dedup"] = src
        # 尝试抓 key
        m = re.search(r"(?:dedup|deduplicate|去重|删除重复)[^.;\n]{0,50}?(?:on|by|key|按|以|依据|键)[：:\s]*([^.;\n]+)", t, re.I)
        if m:
            keys = [x.strip() for x in re.split(r"[,，、;；]", m.group(1)) if x.strip()]
            if keys:
                rules["dedup_key"] = keys
                audit.append({"rule": "dedup", "keys": keys, "source": src})
    if re.search(r"unit\s*conversion|convert\s+units?|单位换算|统一单位|normalize\s+units?", t, re.I):
        state["unit_conversion_requested"] = True
    # LOD 指令必须逐句判断，避免把 "Do not impute missing..." 的 missing 误读成 LOD 规则
    for line in re.split(r"(?<=[.。;；!?！？])\s+|\n+", t):
        if not re.search(r"LOD|检出限|below[-\s]*LOD|<LOD", line, re.I):
            continue
        if re.search(r"LOD\s*/\s*2|半检出限|half\s*LOD", line, re.I):
            rules["lod_policy"] = "half"
            rule_sources["lod_policy"] = src
        elif re.search(r"missing|缺失|置空|set\s+to\s+missing", line, re.I):
            rules["lod_policy"] = "missing"
            rule_sources["lod_policy"] = src
        elif re.search(r"keep|保留|不改|do\s+not\s+(?:convert|change|recode)|不转换", line, re.I):
            rules["lod_policy"] = "keep"
            rule_sources["lod_policy"] = src
    if re.search(r"ISO\s*8601|日期格式|date\s*format|统一日期|convert\s+dates?", t, re.I):
        rules["date_convert"] = "always"
        rule_sources["date"] = src
    if re.search(r"(?:do not|don't|no|不要|不做|禁止|never|不|保留|keep).{0,20}(?:convert|转换|normalize).{0,10}(?:date|日期)|保留日期|keep\s+date", t, re.I):
        rules["date_convert"] = "never"
        rule_sources["date"] = src + " (explicit keep)"
    # 只从明确的 sentinel/哨兵 行抓数值，避免把普通数字当哨兵
    for line in t.splitlines():
        if re.search(r"sentinel|哨兵|缺失码|missing\s*codes?|invalid\s*codes?", line, re.I):
            vals = _parse_sentinels(line)
            if vals:
                for v in vals:
                    if v not in rules.setdefault("sentinels", []):
                        rules["sentinels"].append(v)
                rule_sources["sentinels"] = src
                audit.append({"rule": "sentinels", "values": vals, "source": src})


def _find_case_objects(case):
    w, d = [], []
    if not isinstance(case, dict):
        return w, d

    def walk(o, ctx=()):
        if isinstance(o, dict):
            for k, v in o.items():
                kk = _norm_key(k)
                c2 = ctx + (str(k),)
                if kk in ("workorder", "cleaningworkorder", "workordertext",
                          "cleaninginstructions", "cleaningrequirements",
                          "cleaningworkordertext"):
                    if isinstance(v, str) and _looks_file(v):
                        w.append({"path": v, "source": "case:%s" % _ctx_text(c2), "inline": None})
                    elif isinstance(v, (str, dict, list)):
                        w.append({"path": None, "source": "case:%s" % _ctx_text(c2), "inline": v})
                if kk in ("dictionary", "datadictionary", "datadictionarypath", "dictionarypath",
                          "fielddictionary", "codebook", "variablesmeta", "fieldsmeta",
                          "字段字典", "数据字典"):
                    if isinstance(v, str) and _looks_file(v):
                        d.append({"path": v, "source": "case:%s" % _ctx_text(c2), "inline": None})
                    elif isinstance(v, (dict, list)):
                        d.append({"path": None, "source": "case:%s" % _ctx_text(c2), "inline": v})
                if isinstance(v, (dict, list)):
                    walk(v, c2)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                if isinstance(v, (dict, list)):
                    walk(v, ctx + (str(i),))

    walk(case)
    return w, d


def _load_workorder_sources(case, input_dir, task_text, case_sources):
    out = []
    # materials role
    for s in case_sources.get("workorder", []):
        p = s.get("path")
        if p and os.path.exists(p):
            out.append({"path": p, "source": s.get("source", "case:workorder"), "inline": None})
        elif s.get("inline") is not None:
            out.append({"path": None, "source": s.get("source", "case:workorder"), "inline": s["inline"]})
    # case keys
    w, _ = _find_case_objects(case)
    for s in w:
        if s.get("path"):
            p = _resolve(s["path"], [input_dir])
            if p:
                out.append({"path": p, "source": s["source"], "inline": None})
        elif s.get("inline") is not None:
            out.append({"path": None, "source": s["source"], "inline": s["inline"]})
    # task.md explicit sections (只取明确 workorder 段)
    if task_text:
        for i, snippet in enumerate(_task_workorder_sections(task_text)):
            out.append({"path": None, "source": "task.md:workorder-section-%d" % (i + 1), "inline": snippet})
    # 去重
    seen = set()
    uniq = []
    for s in out:
        key = (s.get("path"), _sha256_text(json.dumps(s.get("inline"), ensure_ascii=False, sort_keys=True))
               if s.get("inline") is not None else None)
        if key not in seen:
            seen.add(key)
            uniq.append(s)
    return uniq


def _load_dictionary_sources(case, input_dir, case_sources, workorder_state):
    out = []
    for s in case_sources.get("dictionary", []):
        p = s.get("path")
        if p and os.path.exists(p):
            out.append({"path": p, "source": s.get("source", "case:dictionary"), "inline": None})
    # case keys
    _, d = _find_case_objects(case)
    for s in d:
        if s.get("path"):
            p = _resolve(s["path"], [input_dir])
            if p:
                out.append({"path": p, "source": s["source"], "inline": None})
        elif s.get("inline") is not None:
            out.append({"path": None, "source": s["source"], "inline": s["inline"]})
    # workorder named dictionary
    for s in workorder_state.get("dictionary_paths", []):
        p = _resolve(s["path"], [input_dir])
        if p:
            out.append({"path": p, "source": s["source"], "inline": None})
    for s in workorder_state.get("dictionary_inline", []):
        out.append({"path": None, "source": s["source"], "inline": s["inline"]})
    seen = set()
    uniq = []
    for s in out:
        key = (s.get("path"), _sha256_text(json.dumps(s.get("inline"), ensure_ascii=False, sort_keys=True))
               if s.get("inline") is not None else None)
        if key not in seen:
            seen.add(key)
            uniq.append(s)
    return uniq


def _candidate_tables(input_dir, excluded):
    out = []
    for f in _find_files(input_dir):
        ext = os.path.splitext(f)[1].lower()
        if ext not in (".csv", ".tsv"):
            continue
        if f in excluded:
            continue
        bn = os.path.basename(f).lower()
        if re.search(r"dictionary|dict|workorder|work_order|rules|qc|codebook|数据字典", bn):
            continue
        try:
            t = dataio.load_table(f)
        except Exception:  # noqa: BLE001
            continue
        cols = [c for c in (t.get("columns") or []) if c not in (None, "")]
        if not cols:
            continue
        out.append({"path": f, "columns": cols, "rows": len(t.get("rows") or []), "encoding": t.get("encoding")})
    return out


def _match_count(cols, fields):
    nc = {_norm_key(c) for c in cols}
    nf = {_norm_key(f) for f in fields}
    return len(nc & nf), sorted(nc & nf)


def _select_table(input_dir, case, case_sources, workorder_state, dictionary_fields, dictionary_present, workorder_present):
    # candidate paths: case data role + all CSV/TSV (exclude dictionary/workorder/qc)
    excluded = set()
    for role in ("dictionary", "workorder"):
        for s in case_sources.get(role, []):
            if s.get("path"):
                excluded.add(os.path.abspath(s["path"]))
    candidates = _candidate_tables(input_dir, excluded)
    by_path = {c["path"]: c for c in candidates}
    # explicit case data role
    explicit = []
    for s in case_sources.get("data", []):
        p = s.get("path")
        if p:
            p = os.path.abspath(p)
            if p in by_path:
                explicit.append((p, "case.materials data_table: " + _s(s.get("source"))))
    # workorder named target
    wo_targets = []
    for s in workorder_state.get("target_paths", []):
        p = _resolve(s.get("path"), [input_dir])
        if p and p in by_path:
            wo_targets.append((p, "workorder: " + _s(s.get("source"))))
    # dedupe preserving order
    def _uniq(items):
        seen, out = set(), []
        for p, why in items:
            if p not in seen:
                seen.add(p)
                out.append((p, why))
        return out
    explicit, wo_targets = _uniq(explicit), _uniq(wo_targets)

    chosen = None
    method = ""
    ambiguity = False
    if explicit:
        chosen = explicit[0][0]
        method = explicit[0][1]
        if len(explicit) > 1:
            ambiguity = True
    elif wo_targets:
        chosen = wo_targets[0][0]
        method = wo_targets[0][1]
        if len(wo_targets) > 1:
            ambiguity = True
    else:
        scored = []
        for c in candidates:
            n, _ = _match_count(c["columns"], dictionary_fields)
            scored.append((n, c["rows"], c["path"], c))
        if scored:
            max_n = max(x[0] for x in scored)
            if dictionary_fields and max_n > 0:
                top = [x for x in scored if x[0] == max_n]
                top.sort(key=lambda x: (-x[1], x[2]))
                chosen, method = top[0][2], "dictionary header match: %d/%d fields" % (max_n, len(dictionary_fields))
                if len(top) > 1:
                    # 多个候选同字段数：不可判定
                    ambiguity = True
                    method += " (tie among %d candidates)" % len(top)
            else:
                # 没有字典可匹配：选行数最多的；仍标记不确定
                scored.sort(key=lambda x: (-x[1], x[2]))
                chosen, method = scored[0][2], "fallback: most rows (no dictionary match)"
                if len(scored) > 1:
                    ambiguity = True
    if not chosen:
        return None, method, candidates, {"matched": 0, "matched_fields": [], "ambiguity": True}

    c = by_path.get(chosen, {})
    matched, matched_fields = _match_count(c.get("columns", []), dictionary_fields)
    # 检查是否像字典/工作单
    looks_dict = bool(re.search(r"dictionary|dict|workorder|work_order|rules|qc", os.path.basename(chosen), re.I)) or \
        (len(c.get("columns", [])) <= 5 and any(_norm_key(x) in ("field", "字段", "含义", "description", "unit", "单位", "qc") for x in c.get("columns", [])))
    return chosen, method, candidates, {
        "matched": matched, "matched_fields": matched_fields, "ambiguity": ambiguity,
        "rows": c.get("rows"), "columns": c.get("columns"), "looks_dict": looks_dict,
    }


def _redline_from_task(task_text):
    if not task_text:
        return {}
    t = _s(task_text)
    return {
        "no_inference": bool(re.search(r"do\s+not\s+infer\s+population|不要推断总体|不推断总体|no\s+population\s+statistics|不做总体统计", t, re.I)),
        # 官方原句是 "Do not infer population statistics or impute missing/invalid source values."
        "no_impute": bool(re.search(r"do\s+not\s+(?:[^.\n]{0,120}\bor\s+)?impute|不要填补|不填补|do\s+not\s+impute", t, re.I)),
    }


def _default_rules():
    try:
        r = _read_json(DEFAULT_RULES_PATH)
    except Exception:  # noqa: BLE001
        r = {}
    # 兜底（即使 assets 缺失也不回到 v2 的默认推断）
    r.setdefault("missing_tokens", ["", "na", "n/a", "nan", "null", "missing"])
    r.setdefault("not_detected_tokens", [])
    r.setdefault("missing_tokens_by_field", {})
    r.setdefault("not_detected_tokens_by_field", {})
    r.setdefault("sentinels_by_field", {})
    # v3 铁律：哨兵/去重/IQR/填补都必须显式来自字典/workorder，不继承 v2 的默认推断
    r["sentinels"] = []
    r["dedup_key"] = []
    r["dedup_enabled"] = False
    r["outlier_iqr_k"] = None
    r["impute_policy"] = "none"
    r.setdefault("lod_policy", "keep")
    r.setdefault("date_convert", "auto")
    r.setdefault("date_convert_by_field", {})
    r.setdefault("units", {})
    r.setdefault("limits", {})
    r.setdefault("lowercase", [])
    r.setdefault("categorical_map", {})
    r.setdefault("dedup_keep", "most_complete")
    r.setdefault("round", {})
    r.setdefault("rule_sources", {})
    r.setdefault("impute_policy", "none")
    return r


def build(input_dir, case_path=None, task_path=None, explicit_rules_path=None):
    input_dir = os.path.abspath(input_dir)
    case = {}
    case_id = None
    if case_path and os.path.isfile(case_path):
        try:
            case = _read_json(case_path)
            if isinstance(case, dict):
                case_id = case.get("case_id") or case.get("id")
        except Exception:  # noqa: BLE001
            case = {}
    if not case:
        # 也尝试 input_dir/case.json
        p = os.path.join(input_dir, "case.json")
        if not case_path and os.path.isfile(p):
            case_path = p
            try:
                case = _read_json(p)
                if isinstance(case, dict):
                    case_id = case.get("case_id") or case.get("id")
            except Exception:  # noqa: BLE001
                case = {}
    task_text = ""
    if task_path and os.path.isfile(task_path):
        task_text = _read_text(task_path)
    else:
        p = os.path.join(input_dir, "task.md")
        if os.path.isfile(p):
            task_path = p
            task_text = _read_text(p)

    case_sources = _collect_case_sources(case, input_dir)
    task_wos = _task_workorder_sections(task_text) if task_text else []
    workorder_sources = _load_workorder_sources(case, input_dir, task_text, case_sources)
    # 初次解析 workorder，拿 dictionary 路径/target
    rules = _default_rules()
    rule_sources = {"defaults": "default_rules.json (v3: 不推断总体、不 impute；默认关闭 IQR/dedup)",
                    "missing_tokens": "default_rules.missing_tokens",
                    "not_detected_tokens": "default_rules.not_detected_tokens",
                    "sentinels": "default empty (must be declared by dictionary/workorder)",
                    "missing_tokens_by_field": {}, "not_detected_tokens_by_field": {},
                    "sentinels_by_field": {},
                    "units": {}, "limits": {}, "round": {}, "lowercase": {}, "categorical_map": {},
                    "date": "default:auto (convert only mixed date formats)",
                    "date_by_field": {},
                    "lod_policy": "default:keep",
                    "dedup": "not requested (default off)",
                    "outlier": "not requested (default off)",
                    "impute": "disabled (revision2: do not impute)"}
    rules["rule_sources"] = rule_sources
    audit = []
    state = {"target_paths": [], "dictionary_paths": [], "dictionary_inline": [], "storage_notes": [],
             "impute_requested": None, "unit_conversion_requested": False, "redline_no_inference": False}
    # 先解析 workorder（它可能指出 dictionary）
    w_loaded = []
    for s in workorder_sources:
        try:
            if s.get("path"):
                ext = os.path.splitext(s["path"])[1].lower()
                obj = _read_json(s["path"]) if ext == ".json" else _read_text(s["path"])
            else:
                obj = s.get("inline")
            _merge_workorder_obj(obj, rules, rule_sources, audit, s.get("source", "workorder"), state)
            w_loaded.append({"source": s.get("source"), "path": s.get("path")})
        except Exception as e:  # noqa: BLE001
            state.setdefault("workorder_errors", []).append("%s: %s" % (s.get("source"), e))
    dictionary_sources = _load_dictionary_sources(case, input_dir, case_sources, state)
    descs, dict_metas = _merge_dictionary_sources(dictionary_sources, input_dir)
    for d in descs:
        _apply_descriptor_to_rules(d, rules, rule_sources, audit)

    task_red = _redline_from_task(task_text)
    if task_red.get("no_inference"):
        state["redline_no_inference"] = True
    if task_red.get("no_impute"):
        rules["impute_policy"] = "none"
        rule_sources["impute"] = "task.md (do not impute)"
        # revision2 红线：LOD 默认保留；只有 workorder/字典显式写了 LOD 规则才按其执行并记录冲突
        lod_src = rule_sources.get("lod_policy", "")
        explicit_lod = bool(lod_src and not lod_src.startswith("default:"))
        if explicit_lod and rules.get("lod_policy") in ("missing", "half"):
            state["lod_conflict"] = (
                "task.md 要求不 impute，但 workorder/字典显式写了 lod_policy=%s；"
                "以显式规则为准并请人工确认。" % rules.get("lod_policy"))
        else:
            rules["lod_policy"] = "keep"
            if not explicit_lod:
                rule_sources["lod_policy"] = "task.md no-impute red line: keep"
    # 默认/红线约束
    if state.get("redline_no_inference"):
        if rules.get("outlier_iqr_k") not in (None, "", False):
            state["conflict"] = "workorder/dictionary requested IQR but task.md forbids population inference; IQR disabled."
            rules["outlier_iqr_k"] = None
            rule_sources["outlier"] = "disabled: task.md no-inference red line"
        # 不实现均值/中位数/众数填补
        rules["impute_policy"] = "none"
    if rules.get("impute_policy") not in (None, "", "none"):
        state["impute_requested"] = rules.get("impute_policy")
    # dedup 默认关闭；若 dedup_key 被显式设置且 dedup_enabled 仍是默认 False，则保持显式状态
    # （case_rules 只有在显式 dedup 时才往 dedup_key 加值）
    rules["dedup_enabled"] = bool(rules.get("dedup_enabled", False))
    if rules.get("dedup_enabled") and not rules.get("dedup_key"):
        # 仅显式“去重”但没给 key：只做全行重复；这仍是有来源的
        rule_sources["dedup"] = rule_sources.get("dedup", "workorder/dictionary: dedup")

    # 选表
    dictionary_fields = [d["field"] for d in descs]
    dictionary_present = bool(dictionary_sources or descs)
    workorder_present = bool(w_loaded)
    excluded = {os.path.abspath(s["path"]) for role in ("dictionary", "workorder")
                for s in case_sources.get(role, []) if s.get("path")}
    candidates = _candidate_tables(input_dir, excluded)
    chosen, method, candidate_info, selinfo = _select_table(
        input_dir, case, case_sources, state, dictionary_fields, dictionary_present, workorder_present)

    uncertainty = []
    # 来源/选表不确定
    if not case:
        uncertainty.append({"category": "material_missing", "detail": "case.json 缺失或不可解析；无法确认 materials/字典/workorder。"})
    if not workorder_present:
        uncertainty.append({"category": "material_missing", "detail": "未找到 cleaning workorder；不能确认清洗边界，按默认不做 IQR/dedup/impute。"})
    if not dictionary_present:
        uncertainty.append({"category": "material_missing", "detail": "未找到数据字典/字段规则；无法核对字段语义与 per-metric unit/QC。"})
    if not chosen:
        uncertainty.append({"category": "material_missing", "detail": "未找到可用的数据表（排除字典/工作单后）。"})
    else:
        if selinfo.get("ambiguity"):
            uncertainty.append({"category": "cannot_judge", "detail": "没有 case.materials/workorder 指定目标表，且候选无法判定；已按 fallback 选择但需人工确认。"})
        if dictionary_fields and selinfo.get("matched", 0) == 0:
            uncertainty.append({"category": "cannot_judge", "detail": "选中的表头与字典字段完全不匹配（%s）。" % chosen})
        if selinfo.get("rows") is not None and selinfo.get("rows", 0) < 3:
            uncertainty.append({"category": "cannot_judge", "detail": "选中的表行数过少（%s 行），可能是字典/说明表而不是数据表。" % selinfo.get("rows")})
        if selinfo.get("looks_dict"):
            uncertainty.append({"category": "cannot_judge", "detail": "选中的表内容像字典/规则表；请确认不是材料表。"})
    if state.get("conflict"):
        uncertainty.append({"category": "cannot_judge", "detail": state["conflict"]})
    if state.get("lod_conflict"):
        uncertainty.append({"category": "cannot_judge", "detail": state["lod_conflict"]})
    if state.get("workorder_errors"):
        uncertainty.append({"category": "material_missing", "detail": "workorder 读取失败：" + "; ".join(state["workorder_errors"])})
    if not task_text:
        uncertainty.append({"category": "material_missing", "detail": "task.md 缺失；仍按 case/字典/workorder 执行，但无法核对题面红线。"})
    if rules.get("dedup_enabled") and not (workorder_present or dictionary_present):
        uncertainty.append({"category": "cannot_judge", "detail": "dedup 已开启但没有可追溯来源。"})
    if rules.get("impute_policy") not in (None, "", "none") or state.get("impute_requested"):
        uncertainty.append({"category": "cannot_judge",
                            "detail": "workorder/dictionary 要求填补(%s)，但 v3 遵循 revision2 红线不做 mean/median/mode 填补；请人工确认。" % (rules.get("impute_policy") or state.get("impute_requested"))})

    force_partial = bool(uncertainty)
    # sources
    sources = {
        "data": ({"path": chosen, "sha256": _sha256_file(chosen)} if chosen else None),
        "case": ({"path": os.path.abspath(case_path), "sha256": _sha256_file(case_path)}
                 if case_path and os.path.isfile(case_path) else None),
        "task": ({"path": os.path.abspath(task_path), "sha256": _sha256_file(task_path)}
                 if task_path and os.path.isfile(task_path) else None),
        "dictionary": [dict(m) for m in dict_metas],
        "workorder": [{"source": w["source"], "path": w.get("path")} for w in w_loaded],
    }
    preflight = {
        "case_id": case_id,
        "case_path": os.path.abspath(case_path) if case_path and os.path.isfile(case_path) else None,
        "task_path": os.path.abspath(task_path) if task_path and os.path.isfile(task_path) else None,
        "selected_table": chosen,
        "selection": {
            "method": method,
            "dictionary_fields": len(dictionary_fields),
            "matched_fields": selinfo.get("matched", 0),
            "matched_field_names": selinfo.get("matched_fields", []),
            "rows": selinfo.get("rows"),
            "candidates": [{"path": c["path"], "rows": c["rows"], "columns": c["columns"]} for c in candidates],
        },
        "dictionary_present": dictionary_present,
        "dictionary_sources": dict_metas,
        "workorder_present": workorder_present,
        "workorder_sources": [{"source": w["source"], "path": w.get("path")} for w in w_loaded],
        "rules_audit": audit,
        "uncertainty": uncertainty,
        "force_partial": force_partial,
        "redlines": task_red,
        "storage_notes": state.get("storage_notes", []),
        "sources": sources,
        "explicit_rules_path": os.path.abspath(explicit_rules_path) if explicit_rules_path else None,
    }
    return {"rules": rules, "selected_table": chosen, "preflight": preflight,
            "force_partial": force_partial, "dictionary_descriptors": descs}
