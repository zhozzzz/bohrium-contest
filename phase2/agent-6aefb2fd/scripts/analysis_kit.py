"""analysis_kit.py — 多步骤科研数据分析工具箱（核心库）

只用 Python 3 标准库（csv/json/sqlite3/math/statistics/hashlib）；numpy 仅用于可选加速（缺失时自动走纯 Python）。
提供：读表（csv/tsv/json/sqlite）→ 画像 → 规则化清洗（留痕）→ 描述统计/相关/分组检验/OLS → SVG 图表 → 报告与 result.json → 自查。

所有数字都先写进 `stats.json`，报告里的数字由同一个 dict 格式化生成（数字同源），`check_output.py` 会再核一遍。
"""
import csv
import hashlib
import json
import math
import os
import re
import sqlite3

try:  # 可选
    import numpy as _np  # type: ignore
except Exception:  # noqa: BLE001
    _np = None

NA_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "?", "缺失", "空", "无", "unknown"}


# ------------------------------------------------------------------ 基础
def is_missing(v):
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return isinstance(v, str) and v.strip().lower() in NA_TOKENS


def to_float(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if (isinstance(v, float) and math.isnan(v)) else float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "").replace("，", "")
        if s.lower() in NA_TOKENS:
            return None
        if s.endswith("%"):
            s = s[:-1]
        try:
            return float(s)
        except ValueError:
            return None
    return None


def fmt(v, sig=4):
    """统一的数字格式（报告/表里用；check_output 用它做同源比对）。"""
    if v is None:
        return "NA"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return "NA"
        if v == 0:
            return "0"
        a = abs(v)
        if a >= 1e5 or a < 1e-3:
            return ("%." + str(sig - 1) + "e") % v
        s = ("%." + str(sig) + "g") % v
        return s
    return str(v)


def sha256_file(path, limit=8 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        n = 0
        while True:
            b = f.read(65536)
            if not b or n > limit:
                break
            h.update(b)
            n += len(b)
    return h.hexdigest()[:16]


# ------------------------------------------------------------------ 统计分布函数（纯 Python，避免 scipy 依赖）
def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 200, 3e-12, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def betai(a, b, x):
    """正则化不完全 Beta 函数 I_x(a,b)。"""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    bt = math.exp(a * math.log(x) + b * math.log(1.0 - x) - lbeta)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_sf2(t, df):
    """t 分布双侧 p 值。"""
    if df <= 0 or math.isnan(t):
        return float("nan")
    if math.isinf(t):
        return 0.0
    return betai(df / 2.0, 0.5, df / (df + t * t))


def f_sf(f, d1, d2):
    if f <= 0:
        return 1.0
    if math.isinf(f):
        return 0.0
    return betai(d2 / 2.0, d1 / 2.0, d2 / (d2 + d1 * f))


def _gammaincc(a, x):
    """正则化上不完全 Gamma Q(a,x)。"""
    if x <= 0:
        return 1.0
    if x < a + 1.0:  # 级数算 P，再取 1-P
        ap, s, d = a, 1.0 / a, 1.0 / a
        for _ in range(300):
            ap += 1.0
            d *= x / ap
            s += d
            if abs(d) < abs(s) * 1e-14:
                break
        return max(0.0, 1.0 - s * math.exp(-x + a * math.log(x) - math.lgamma(a)))
    b, c, d2, h = x + 1.0 - a, 1e300, 1.0 / (x + 1.0 - a), 1.0 / (x + 1.0 - a)
    for i in range(1, 300):
        an = -i * (i - a)
        b += 2.0
        d2 = an * d2 + b
        if abs(d2) < 1e-300:
            d2 = 1e-300
        c = b + an / c
        if abs(c) < 1e-300:
            c = 1e-300
        d2 = 1.0 / d2
        de = d2 * c
        h *= de
        if abs(de - 1.0) < 1e-14:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def chi2_sf(x, k):
    if x <= 0:
        return 1.0
    return _gammaincc(k / 2.0, x / 2.0)


# ------------------------------------------------------------------ 读表
def sniff_delim(line):
    best, bc = ",", -1
    for d in (",", "\t", ";", "|"):
        c = line.count(d)
        if c > bc:
            best, bc = d, c
    return best


def looks_like_header(first, second=None):
    """首行是否表头（v3：防无表头快照被吃首行——UCI iris/wine 的原始 .data 首行是数据）。

    - 首行所有非空单元格都能解析为数值 → 不是表头（如 Wine 首行 1,14.23,...；Iris 首行 5.1,3.5,...不满足本条，走下一条）；
    - 首行 ≥70% 是数值、其余是低基数类标字符串（如 Iris 的 Iris-setosa）→ 不是表头；
    - 有第二行可对照时才判无表头；其余（首行含列名文字）→ 按表头处理（原行为）。
    """
    vals = [str(c).strip() for c in first if str(c).strip() != ""]
    if not vals or second is None:
        return True
    num = sum(1 for v in vals if to_float(v) is not None)
    if num == len(vals):
        return False
    if num >= 0.7 * len(vals):
        return False
    return True


def synth_fields_for_headerless(rows):
    """无表头数据的确定性列名：col1..colN；首列 2–10 个整数编码 → class；末列低基数非数值字符串 → species。"""
    ncol = max((len(r) for r in rows), default=0)
    sample = rows[:200]
    info = []
    for j in range(ncol):
        vals = [str(r[j]).strip() for r in sample if j < len(r) and str(r[j]).strip() != ""]
        num = [v for v in vals if to_float(v) is not None]
        numeric = len(vals) > 0 and len(num) >= 0.9 * len(vals)
        info.append({"numeric": numeric, "uniq": len(set(vals)), "vals": vals})
    out = ["col%d" % (j + 1) for j in range(ncol)]
    if ncol >= 2 and info and info[0]["numeric"]:
        ints, ok = set(), True
        for v in info[0]["vals"]:
            f = to_float(v)
            if f is None or abs(f - round(f)) > 1e-9:
                ok = False
                break
            ints.add(int(round(f)))
        if ok and 2 <= len(ints) <= 10:
            out[0] = "class"
    if ncol >= 2 and info and (not info[-1]["numeric"]) and 2 <= info[-1]["uniq"] <= 12 and "species" not in out:
        out[-1] = "species"
    return out


def read_csv(path):
    raw = open(path, encoding="utf-8-sig", errors="replace").read()
    if not raw.strip():
        return [], []
    lines = raw.splitlines()
    delim = sniff_delim(lines[0])
    rdr = csv.reader(lines, delimiter=delim)
    rows_all = [r for r in rdr if any(str(c).strip() for c in r)]
    if not rows_all:
        return [], []
    first = [str(c).strip() for c in rows_all[0]]
    second = [str(c).strip() for c in rows_all[1]] if len(rows_all) > 1 else None
    if looks_like_header(first, second):
        fields = first
        body = rows_all[1:]
    else:
        fields = synth_fields_for_headerless(rows_all)
        body = rows_all
    out = []
    for r in body:
        if len(r) < len(fields):
            r = r + [""] * (len(fields) - len(r))
        out.append({f: r[i] for i, f in enumerate(fields)})
    return fields, out


def read_json_table(path):
    d = json.load(open(path, encoding="utf-8-sig"))
    if isinstance(d, dict):
        for k in ("rows", "data", "records", "items"):
            if isinstance(d.get(k), list):
                d = d[k]
                break
        else:
            # dict of lists
            lists = {k: v for k, v in d.items() if isinstance(v, list)}
            if lists and all(len(v) == len(next(iter(lists.values()))) for v in lists.values()):
                fields = list(lists.keys())
                n = len(next(iter(lists.values())))
                return fields, [{f: lists[f][i] for f in fields} for i in range(n)]
            d = []
    if not isinstance(d, list) or not d:
        return [], []
    if isinstance(d[0], dict):
        fields = []
        for r in d[:200]:
            for k in r.keys():
                if k not in fields:
                    fields.append(k)
        return fields, [{f: r.get(f) for f in fields} for r in d]
    return [], [{"value": v} for v in d]


def read_sqlite(path, queries=None, outdir=None):
    """读 SQLite：所有表 + 执行 case 内嵌查询。v3：内嵌查询与 --sql-file 路线对齐——
    n_rows 记真实行数（fetchall 全部）、完整结果写 <outdir>/query_results/<qid>.csv、rows 预览仍只留前 200 行。"""
    con = sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"), uri=True)
    con.row_factory = sqlite3.Row
    tables, qres = {}, {}
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for nm in names:
            cur = con.execute('SELECT * FROM "%s"' % nm.replace('"', '""'))
            fields = [d[0] for d in cur.description]
            tables[nm] = {"fields": fields, "rows": [dict(zip(fields, [r[i] for i in range(len(fields))])) for r in cur.fetchall()]}
        for qid, sql in (queries or {}).items():
            try:
                cur = con.execute(sql)
                fields = [d[0] for d in cur.description] if cur.description else []
                all_rows = [list(r) for r in cur.fetchall()]
                rec = {"sql": sql, "fields": fields, "columns": fields, "ok": True,
                       "n_rows": len(all_rows), "head": all_rows[:8],
                       "rows": [dict(zip(fields, r)) for r in all_rows[:200]], "file": None}
                if outdir:
                    try:
                        qdir = os.path.join(outdir, "query_results")
                        os.makedirs(qdir, exist_ok=True)
                        safe = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", str(qid)) or "q"
                        fp = os.path.join(qdir, safe + ".csv")
                        with open(fp, "w", newline="", encoding="utf-8") as f:
                            w = csv.writer(f)
                            w.writerow(fields)
                            for r in all_rows:
                                w.writerow(r)
                        rec["file"] = fp
                    except Exception as e:  # noqa: BLE001
                        rec["file_error"] = "%s: %s" % (type(e).__name__, e)
                qres[qid] = rec
            except Exception as e:  # noqa: BLE001
                qres[qid] = {"sql": sql, "ok": False, "error": "%s: %s" % (type(e).__name__, e), "n_rows": 0, "rows": []}
    finally:
        con.close()
    return tables, qres


# ------------------------------------------------------------------ v3：无表头列名线索（.names/README/数据字典/case.columns）
_SYNTH_COL_RE = re.compile(r"^col\d+$")


def is_synth_fields(fields):
    """字段名是否“无表头默认名”（col1..colN，或把首/末列命名为 class / species）。"""
    fs = [str(f) for f in (fields or [])]
    if not fs:
        return False
    if not all(_SYNTH_COL_RE.match(f) or f in ("species", "class") for f in fs):
        return False
    return sum(1 for f in fs if _SYNTH_COL_RE.match(f)) >= max(1, len(fs) - 2)


def _clean_col_name(s):
    s = re.sub(r"^\s*[-*]?\s*\d+\s*[\.\)]\s*", "", str(s or "")).strip()
    s = s.strip("`*_ ").strip()
    if ":" in s or "：" in s:
        s = re.split(r"[:：]", s)[0].strip()
    return s


def _hints_from_names_file(path, ncols):
    """解析 UCI 风格 .names / README：编号属性行（须在 Attribute/Columns/Variables/字段 等小节内）或“列名: 说明”行。"""
    try:
        txt = open(path, encoding="utf-8", errors="replace").read()
    except Exception:  # noqa: BLE001
        return []
    lines = [l.rstrip() for l in txt.splitlines()]
    head_re = re.compile(r"(attribute|columns?|variables?|fields?|features?|列名|字段|变量)", re.I)
    num_names, in_sec = [], False
    for l in lines:
        ls = l.strip()
        if (ls and len(ls) <= 60 and head_re.search(ls)
                and (ls.endswith(":") or ls.endswith("：") or ls.startswith("#") or (ls.startswith("**") and ls.endswith("**")))):
            in_sec = True
            continue
        m = re.match(r"^\s*(\d+)\s*[\.\)]\s+(.+?)\s*$", l)
        if m and in_sec:
            nm = _clean_col_name(m.group(2))
            if nm and len(nm) <= 48 and not re.search(r"[，。；,;]", nm):
                num_names.append((int(m.group(1)), nm))
        elif ls and not re.match(r"^\s*\d+\s*[\.\)]", l) and in_sec and not ls.startswith(("-", "–", "*")):
            if len(num_names) and not head_re.search(ls):
                in_sec = False
    if num_names:
        seq = [nm for _, nm in sorted(num_names, key=lambda x: x[0])][:ncols]
        if len(seq) == ncols and len(set(seq)) == ncols:
            return seq
    col_names = []
    for l in lines:
        m = re.match(r"^\s*[-*]?\s*([^:：`]{1,40})[:：]\s*\S", l)
        if m:
            nm = _clean_col_name(m.group(1))
            if nm and len(nm) <= 40 and nm not in col_names:
                col_names.append(nm)
    if len(col_names) == ncols:
        return col_names
    return []


def _hints_from_json(path, ncols):
    try:
        d = json.load(open(path, encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return []
    if not isinstance(d, dict):
        return []
    cand = None
    for k in ("columns", "fields", "column_names", "schema"):
        if isinstance(d.get(k), (dict, list)):
            cand = d[k]
            break
    if cand is None:
        if len(d) == ncols and any(isinstance(v, str) for v in d.values()):
            cand = list(d.keys())
    if isinstance(cand, dict):
        cand = list(cand.keys())
    if isinstance(cand, list):
        out = []
        for it in cand:
            nm = (it.get("name") or it.get("column") or it.get("field")) if isinstance(it, dict) else it
            if isinstance(nm, str):
                out.append(_clean_col_name(nm))
        if len(out) == ncols and all(out) and len(set(out)) == ncols:
            return out
    return []


def header_hints(indir, data_path, case, ncols=None):
    """无表头文件的列名线索（优先 case.json 的 columns/column_names/fields/header/列名；其次同目录 .names/.columns/.fields、readme、数据字典 json）。只在数量与列数严格匹配时采用，否则返回 [] 用默认名。"""
    if isinstance(case, dict):
        for k in ("columns", "column_names", "fields", "header", "列名"):
            v = case.get(k)
            if isinstance(v, list) and v:
                names = [_clean_col_name(x.get("name") if isinstance(x, dict) else x) for x in v]
                if ncols and len(names) == ncols and all(names) and len(set(names)) == len(names):
                    return names
    if not ncols:
        return []
    stem = os.path.splitext(data_path)[0]
    cands = [stem + s for s in (".names", ".columns", ".fields")]
    for base in (os.path.dirname(data_path), indir):
        try:
            for fn in sorted(os.listdir(base)):
                fl = fn.lower()
                p = os.path.join(base, fn)
                if fl.endswith((".names", ".columns", ".fields")):
                    cands.append(p)
                elif fl.startswith("readme") and fl.endswith((".md", ".txt")):
                    cands.append(p)
                elif fl.endswith(".json") and any(w in fl for w in ("dictionary", "columns", "fields", "schema", "字典", "字段")):
                    cands.append(p)
        except Exception:  # noqa: BLE001
            pass
    seen = set()
    for p in cands:
        ap = os.path.abspath(p)
        if ap in seen or not os.path.exists(p) or ap == os.path.abspath(data_path):
            continue
        seen.add(ap)
        h = _hints_from_json(p, ncols) if p.lower().endswith(".json") else _hints_from_names_file(p, ncols)
        if h:
            return h
    return []


def find_data_files(indir):
    """在输入目录里找数据文件（csv/tsv/json/sqlite/db），返回列表。"""
    hits = []
    for root, dirs, files in os.walk(indir):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for fn in sorted(files):
            ext = os.path.splitext(fn)[1].lower()
            if ext in (".csv", ".tsv", ".txt", ".data", ".json", ".db", ".sqlite", ".sqlite3"):
                hits.append(os.path.join(root, fn))
    return hits


def case_queries(case):
    """从 case.json 里找 SQL 查询（字典 {id: sql} 或 [{id,sql}]）。"""
    out = {}
    if not isinstance(case, dict):
        return out
    cand = case.get("queries") or case.get("sql") or case.get("sql_queries")
    if isinstance(cand, dict):
        for k, v in cand.items():
            if isinstance(v, str):
                out[str(k)] = v
            elif isinstance(v, dict) and isinstance(v.get("sql"), str):
                out[str(v.get("id") or k)] = v["sql"]
    elif isinstance(cand, list):
        for i, v in enumerate(cand):
            if isinstance(v, dict) and isinstance(v.get("sql"), str):
                out[str(v.get("id") or ("q%d" % (i + 1)))] = v["sql"]
            elif isinstance(v, str):
                out["q%d" % (i + 1)] = v
    return out


# ------------------------------------------------------------------ 画像
_GROUP_NAME_RE = re.compile(
    r"(^|[\s_\-\.])(class|cls|label|labels|species|variety|category|categories|cat|group|groups|cluster|grade|level|treatment|cohort)"
    r"($|[\s_\-\.0-9])|类别|分类|分组|组别|品种|类别编码|标签", re.I)


def _is_int_coded(vals):
    """近整数、不同取值 2–12 个、且取值不是 0..n 连续整数时视为“整数编码类别”。"""
    nums = [to_float(v) for v in vals]
    nums = [x for x in nums if x is not None]
    if len(nums) < max(3, 0.5 * len(vals)):
        return False
    if any(abs(x - round(x)) > 1e-9 for x in nums[:500]):
        return False
    uniq = sorted(set(int(round(x)) for x in nums))
    return 2 <= len(uniq) <= 12


def infer_types(fields, rows, force_group=None):
    """每列类型。整数编码的类别列（列名含 class/label/species/类别/分组…，或 force_group 指定）判 categorical，不当连续数值。"""
    fg = set(x.strip() for x in (force_group or []) if x)
    types = {}
    for f in fields:
        vals = [r.get(f) for r in rows if not is_missing(r.get(f))]
        sample = vals[:500]
        nums = sum(1 for v in sample if to_float(v) is not None)
        if f in fg:
            types[f] = "categorical"
            continue
        if sample and nums >= 0.9 * len(sample):
            if _GROUP_NAME_RE.search(f) and _is_int_coded(vals):
                types[f] = "categorical"   # 例：Wine 的 class=1/2/3、Iris 的 species 编码 0/1/2
            else:
                types[f] = "numeric"
        else:
            uniq = len(set(str(v).strip() for v in vals))
            types[f] = "categorical" if (uniq <= 20 and uniq < max(2, 0.5 * len(vals))) else "text"
    return types


def quantile(sorted_vals, q):
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_vals[0])
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def num_stats(vals):
    vals = sorted(v for v in vals if v is not None)
    n = len(vals)
    if n == 0:
        return {"n": 0}
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / max(1, n - 1)
    sd = math.sqrt(var)
    sd0 = math.sqrt(sum((v - mean) ** 2 for v in vals) / n)
    skew = (sum(((v - mean) / sd0) ** 3 for v in vals) / n) if sd0 > 0 else 0.0
    return {"n": n, "mean": mean, "sd": sd, "min": vals[0], "q1": quantile(vals, 0.25), "median": quantile(vals, 0.5),
            "q3": quantile(vals, 0.75), "max": vals[-1], "skew": skew,
            "iqr": (quantile(vals, 0.75) - quantile(vals, 0.25))}


def profile(fields, rows, types):
    prof = {"n_rows": len(rows), "n_cols": len(fields), "columns": {}}
    for f in fields:
        vals = [r.get(f) for r in rows]
        miss = sum(1 for v in vals if is_missing(v))
        info = {"type": types[f], "missing": miss, "missing_rate": (miss / len(rows)) if rows else 0.0,
                "n_unique": len(set(str(v) for v in vals if not is_missing(v)))}
        if types[f] == "numeric":
            nums = [to_float(v) for v in vals if not is_missing(v)]
            nums = [x for x in nums if x is not None]
            s = num_stats(nums)
            info.update({k: s.get(k) for k in ("mean", "sd", "min", "q1", "median", "q3", "max", "skew", "iqr") if k in s})
        if types[f] in ("categorical", "text") and info["n_unique"] <= 30:
            cnt = {}
            for v in vals:
                if not is_missing(v):
                    k = str(v).strip()
                    cnt[k] = cnt.get(k, 0) + 1
            info["top"] = sorted(cnt.items(), key=lambda kv: -kv[1])[:12]
        prof["columns"][f] = info
    return prof


# ------------------------------------------------------------------ 清洗
def _as_bool(v, default=None):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "yes", "on", "1", "是", "开", "启用"):
            return True
        if s in ("false", "no", "off", "0", "否", "关", "禁用", "keep", "保留"):
            return False
    return default


def case_clean_spec(case):
    """读 case.json 的显式清洗规则，保守白名单映射到 R1–R6 参数（找不到用默认，不改默认行为）。
    spec：生效参数 + 每项 source（case/default）+ explicit（显式声明清单）+ unrecognized（未识别项，写 uncertainty 不崩）。"""
    spec = {"dedup": True, "missing_drop_threshold": 0.4, "missing_numeric": "median",
            "missing_categorical": "mode", "listwise": False, "outlier_k": 1.5,
            "outlier_action": "flag", "source": {}, "explicit": [], "unrecognized": []}

    def note(field, val, why=""):
        spec[field] = val
        spec["source"][field] = "case"
        spec["explicit"].append({"field": field, "value": val, "note": why})

    def parse_missing(d):
        if isinstance(d, str):
            d = {"strategy": d}
        if not isinstance(d, dict):
            return
        for tk in ("drop_threshold", "drop_threshold_rate", "col_drop_threshold", "column_drop_threshold", "threshold", "丢列阈值"):
            if tk in d and to_float(d[tk]) is not None:
                v = to_float(d[tk])
                if v > 1.0:
                    v = v / 100.0
                if 0 < v < 1:
                    note("missing_drop_threshold", round(v, 4), "missing.%s" % tk)
        im = d.get("impute") if isinstance(d.get("impute"), dict) else {}
        strat = ""
        for sk in ("strategy", "method", "handle", "policy", "策略", "方法"):
            if isinstance(d.get(sk), str) and d[sk].strip():
                strat = d[sk].strip().lower()
                break
        if strat:
            if any(w in strat for w in ("median", "中位")):
                note("missing_numeric", "median", "missing.strategy")
            elif any(w in strat for w in ("mean", "均值", "平均")):
                note("missing_numeric", "mean", "missing.strategy")
            elif any(w in strat for w in ("drop_row", "droprow", "dropna", "listwise", "complete", "删除行", "整行")):
                note("listwise", True, "missing.strategy")
            elif any(w in strat for w in ("mode", "众数")):
                note("missing_categorical", "mode", "missing.strategy")
            elif any(w in strat for w in ("none", "keep", "不填补", "不填", "保留")):
                note("missing_numeric", "none", "missing.strategy")
                note("missing_categorical", "none", "missing.strategy")
            else:
                spec["unrecognized"].append("missing.strategy=%s" % strat)
        for key, fld in (("numeric", "missing_numeric"), ("categorical", "missing_categorical")):
            v = im.get(key) if isinstance(im, dict) else None
            if isinstance(v, str):
                s = v.strip().lower()
                if fld == "missing_numeric":
                    if any(w in s for w in ("median", "中位")):
                        note(fld, "median", "missing.impute.numeric")
                    elif any(w in s for w in ("mean", "均值", "平均")):
                        note(fld, "mean", "missing.impute.numeric")
                    elif any(w in s for w in ("none", "keep", "不填", "保留")):
                        note(fld, "none", "missing.impute.numeric")
                    else:
                        spec["unrecognized"].append("missing.impute.numeric=%s" % v)
                else:
                    if any(w in s for w in ("mode", "众数")):
                        note(fld, "mode", "missing.impute.categorical")
                    elif any(w in s for w in ("none", "keep", "不填", "保留")):
                        note(fld, "none", "missing.impute.categorical")
                    else:
                        spec["unrecognized"].append("missing.impute.categorical=%s" % v)

    def parse_dedup(d):
        if isinstance(d, dict):
            if "enabled" in d:
                b = _as_bool(d.get("enabled"))
                if b is None:
                    spec["unrecognized"].append("dedup.enabled=%s" % d.get("enabled"))
                else:
                    note("dedup", b, "dedup.enabled")
            elif "keep_duplicates" in d:
                b = _as_bool(d.get("keep_duplicates"))
                if b is None:
                    spec["unrecognized"].append("dedup.keep_duplicates=%s" % d.get("keep_duplicates"))
                else:
                    note("dedup", not b, "dedup.keep_duplicates")
            elif "method" in d:
                m = str(d.get("method")).lower()
                if any(w in m for w in ("none", "keep", "不去重", "保留")):
                    note("dedup", False, "dedup.method")
                elif any(w in m for w in ("exact", "full", "row", "完全重复", "去重", "drop")):
                    note("dedup", True, "dedup.method")
                else:
                    spec["unrecognized"].append("dedup.method=%s" % d.get("method"))
            if d.get("keys"):
                spec["unrecognized"].append("dedup.keys=%s（本流程仅支持完全重复行去重）" % d.get("keys"))
        else:
            b = _as_bool(d)
            if b is None:
                spec["unrecognized"].append("dedup=%s" % d)
            else:
                note("dedup", b, "dedup")

    def parse_outliers(d):
        if isinstance(d, str):
            d = {"method": d}
        if not isinstance(d, dict):
            return
        m = str(d.get("method") or d.get("rule") or "").strip().lower()
        if m and not any(w in m for w in ("iqr", "tukey", "quartile", "四分位")):
            spec["unrecognized"].append("outliers.method=%s（仅支持 IQR 规则）" % d.get("method"))
        kk = None
        for kk_key in ("k", "iqr_k", "factor", "multiplier", "倍数"):
            if kk_key in d and to_float(d[kk_key]) is not None:
                kk = to_float(d[kk_key])
                break
        if kk is not None and kk > 0:
            note("outlier_k", float(kk), "outliers.k")
        act = str(d.get("action") or d.get("handle") or "").strip().lower()
        if act:
            if any(w in act for w in ("flag", "mark", "只标记", "标记")):
                note("outlier_action", "flag", "outliers.action")
            elif any(w in act for w in ("drop", "remove", "delete", "剔除", "删除")):
                note("outlier_action", "drop", "outliers.action")
            else:
                spec["unrecognized"].append("outliers.action=%s" % d.get("action"))

    if not isinstance(case, dict):
        return spec
    for key in ("cleaning_rules", "cleaning", "rules", "清洗规则", "清洗"):
        v = case.get(key)
        if isinstance(v, dict):
            if any(x in v for x in ("missing", "缺失", "outliers", "outlier", "异常值", "dedup", "去重")):
                parse_missing(v.get("missing", v.get("缺失")))
                parse_outliers(v.get("outliers", v.get("outlier", v.get("异常值"))))
                if "dedup" in v or "去重" in v:
                    parse_dedup(v.get("dedup", v.get("去重")))
            else:
                parse_missing(v)
            break
        if isinstance(v, list):
            for it in v:
                if not isinstance(it, dict):
                    continue
                nm = str(it.get("name") or it.get("rule") or it.get("id") or "").lower()
                if any(w in nm for w in ("missing", "impute", "缺失", "填补")):
                    parse_missing(it)
                elif any(w in nm for w in ("outlier", "iqr", "异常")):
                    parse_outliers(it)
                elif any(w in nm for w in ("dedup", "duplicate", "去重", "重复")):
                    parse_dedup(it)
            break
    for key in ("missing", "缺失"):
        if key in case:
            parse_missing(case[key])
    for key in ("outliers", "outlier", "异常值"):
        if key in case:
            parse_outliers(case[key])
    for key in ("dedup", "去重"):
        if key in case:
            parse_dedup(case[key])
    return spec


def rule_consistency(log_c, spec):
    """把 rules.json 声明的参数与 cleaning 实际执行动作逐项核对（全部一致 ok=true）。"""
    by = {e["rule"]: e for e in log_c}
    checks = []

    def add(rule, field, declared, applied, ok, source):
        checks.append({"rule": rule, "field": field, "declared": declared, "applied": applied,
                       "source": source, "match": bool(ok)})

    src = spec.get("source") or {}
    r2 = by.get("R2_dedup") or {}
    p2 = r2.get("params") or {}
    exp = bool(spec.get("dedup", True))
    dedup_ok = (bool(p2.get("dedup")) == exp) and (exp or r2.get("dropped", 0) == 0)
    add("R2_dedup", "dedup", exp, bool(p2.get("dedup")), dedup_ok, src.get("dedup", "default"))

    r5 = by.get("R5_missing") or {}
    p5 = r5.get("params") or {}
    thr = float(spec.get("missing_drop_threshold", 0.4))
    thr_ok = abs(float(p5.get("drop_threshold", -1.0)) - thr) < 1e-9
    drop_ok = True
    if not spec.get("listwise"):
        imp = r5.get("details") or {}
        for _col, d in imp.items():
            if d.get("action") == "drop_column" and not (float(d.get("rate", 0.0)) > thr + 1e-12):
                drop_ok = False
    if spec.get("listwise"):
        strat_ok = (bool(p5.get("listwise")) is True and p5.get("numeric") == "not_applied_listwise"
                    and p5.get("categorical") == "not_applied_listwise")
        declared5 = {"drop_threshold": thr, "listwise": True, "numeric": "listwise 覆盖（不填补）", "categorical": "listwise 覆盖（不填补）"}
    else:
        strat_ok = (p5.get("numeric") == spec["missing_numeric"] and p5.get("categorical") == spec["missing_categorical"]
                    and not p5.get("listwise"))
        declared5 = {"drop_threshold": thr, "numeric": spec["missing_numeric"], "categorical": spec["missing_categorical"], "listwise": False}
    add("R5_missing", "missing_strategy", declared5,
        {"drop_threshold": p5.get("drop_threshold"), "numeric": p5.get("numeric"), "categorical": p5.get("categorical"), "listwise": p5.get("listwise")},
        thr_ok and drop_ok and strat_ok,
        src.get("listwise") or src.get("missing_numeric") or src.get("missing_drop_threshold") or "default")

    r6 = by.get("R6_outlier") or {}
    p6 = r6.get("params") or {}
    kk = float(spec.get("outlier_k", 1.5))
    act = spec.get("outlier_action", "flag")
    k_ok = abs(float(p6.get("k", -1.0)) - kk) < 1e-9 and (p6.get("action") == act)
    add("R6_outlier", "outlier_rule", {"k": kk, "action": act}, {"k": p6.get("k"), "action": p6.get("action")},
        k_ok, src.get("outlier_k") or src.get("outlier_action") or "default")

    ok = all(c["match"] for c in checks) and not spec.get("unrecognized")
    return {"ok": bool(ok), "checks": checks, "explicit": spec.get("explicit", []),
            "unrecognized": spec.get("unrecognized", []),
            "defaults_used": [f for f in ("dedup", "missing_drop_threshold", "missing_numeric", "missing_categorical",
                                          "listwise", "outlier_k", "outlier_action") if f not in src]}


def clean_wording(spec):
    """按实际生效的清洗参数生成 uncertainty / 报告用的规则说明（不写死默认值；默认参数下与旧文案一致）。"""
    spec = spec or {}
    src = spec.get("source") or {}
    thr = float(spec.get("missing_drop_threshold", 0.4)) * 100
    num = spec.get("missing_numeric", "median")
    cat = spec.get("missing_categorical", "mode")
    kk = float(spec.get("outlier_k", 1.5))
    act = spec.get("outlier_action", "flag")
    if spec.get("listwise"):
        miss = ("缺失值处理：按%s显式规则整行删除含缺失的行（listwise / complete-case），未做任何填补"
                "（删除行数见 rules.json 的 R5_missing；整行删除会损失样本量并可能带来选择偏差）。"
                % ("case.json " if src.get("listwise") == "case" else ""))
    elif num == "none" and cat == "none":
        miss = ("缺失值处理：按%s显式规则保留缺失、不填补（统计用可用观测）；缺失 >%.0f%% 的列整列丢弃（丢列明细见 rules.json）。"
                % ("case.json " if (src.get("missing_numeric") == "case" or src.get("missing_categorical") == "case") else "", thr))
    else:
        parts = []
        if num == "median":
            parts.append("数值列中位数填补并加 flag_missing_* 标记列（会低估方差）")
        elif num == "mean":
            parts.append("数值列均值填补并加 flag_missing_* 标记列（会低估方差）")
        else:
            parts.append("数值列保留缺失不填补")
        parts.append("类别列众数填补" if cat == "mode" else "类别列保留缺失不填补")
        miss = ("缺失值处理：%s；缺失 >%.0f%% 的列整列丢弃。填补敏感性对照见报告 4.5 与 stats.json 的 sensitivity。"
                % ("，".join(parts), thr))
    if act == "flag":
        outlier = "异常值按 IQR k=%.1f 规则只标记（flag_outlier_*）不删除；是否剔除由分析者决定。" % kk
    else:
        outlier = "异常值按 IQR k=%.1f 规则显式剔除离群行（实际删除行数见 rules.json 的 R6_outlier）。" % kk
    return {"missing": miss, "outlier": outlier}


def clean_table(fields, rows, types, spec=None):
    """规则化清洗，全部留痕（每步规则、动作、前后行/列数）。v4：参数可由 case.json 显式规则覆盖（spec），每步记 source。
    返回 (fields, rows, types, log, imputed, outliers, dropped)。"""
    if spec is None:
        spec = case_clean_spec({})
    src = spec.get("source") or {}
    log = []
    fields = list(fields)
    types = dict(types)
    data = [dict(r) for r in rows]
    flag_cols = []

    # R1 去空白
    trimmed = 0
    for r in data:
        for f in fields:
            if isinstance(r.get(f), str) and r[f] != r[f].strip():
                r[f] = r[f].strip()
                trimmed += 1
    log.append({"rule": "R1_trim", "action": "字符串去首尾空白", "changed_cells": trimmed,
                "rows_before": len(rows), "rows_after": len(data), "source": "default", "params": {"trim": True}})

    # R2 去重（case.json 可显式关闭）
    seen, ded = set(), []
    if spec.get("dedup", True):
        for r in data:
            key = tuple("" if is_missing(r.get(f)) else str(r.get(f)).strip() for f in fields)
            if key in seen:
                continue
            seen.add(key)
            ded.append(r)
        r2_action = "完全重复行只保留首条"
    else:
        ded = list(data)
        r2_action = "显式规则：不去重（保留全部行）"
    log.append({"rule": "R2_dedup", "action": r2_action, "dropped": len(data) - len(ded),
                "rows_before": len(data), "rows_after": len(ded),
                "source": src.get("dedup", "default"), "params": {"dedup": bool(spec.get("dedup", True))}})
    data = ded

    # R3 数值列规整
    conv = 0
    for f in fields:
        if types.get(f) != "numeric":
            continue
        for r in data:
            v = r.get(f)
            if is_missing(v):
                r[f] = None
                continue
            x = to_float(v)
            if x is None:
                r[f] = None
            else:
                if not isinstance(v, float):
                    conv += 1
                r[f] = x
    log.append({"rule": "R3_coerce", "action": "数值列统一为浮点；缺失记号（NA/null/空/缺失）→ None",
                "converted_cells": conv, "source": "default", "params": {"coerce": True}})

    # R4 全缺失列丢弃
    dropped = []
    for f in list(fields):
        vals = [r.get(f) for r in data if not is_missing(r.get(f))]
        if not vals:
            dropped.append({"column": f, "reason": "整列为空"})
    thr = float(spec.get("missing_drop_threshold", 0.4))
    num_strategy = spec.get("missing_numeric", "median")
    cat_strategy = spec.get("missing_categorical", "mode")
    if spec.get("listwise"):
        # listwise 生效时数值/类别填补均不执行：params 里显式标明不适用（避免与 numeric=median 并存产生歧义）
        p5 = {"drop_threshold": thr, "numeric": "not_applied_listwise", "categorical": "not_applied_listwise", "listwise": True}
    else:
        p5 = {"drop_threshold": thr, "numeric": num_strategy, "categorical": cat_strategy, "listwise": False}
    s5 = src.get("listwise") or src.get("missing_numeric") or src.get("missing_categorical") or src.get("missing_drop_threshold") or "default"
    imputed = {}
    if spec.get("listwise"):
        # 显式 listwise/complete-case：含缺失的行整行删除，不填补
        keep_cols = [f for f in fields if not any(d["column"] == f for d in dropped)]
        nb5 = len(data)
        data = [r for r in data if not any(is_missing(r.get(f)) for f in keep_cols)]
        log.append({"rule": "R5_missing", "action": "显式规则：含缺失值的行整行删除（listwise），不填补",
                    "details": {}, "dropped_rows": nb5 - len(data), "rows_before": nb5, "rows_after": len(data),
                    "cols_before": len(fields), "cols_after": len(keep_cols),
                    "source": src.get("listwise", "case"), "params": p5})
    else:
        nrow = max(1, len(data))
        for f in list(fields):
            if any(d["column"] == f for d in dropped):
                continue
            miss = sum(1 for r in data if is_missing(r.get(f)))
            if miss == 0:
                continue
            rate = miss / nrow
            if rate > thr:
                dropped.append({"column": f, "reason": "缺失率 %.0f%% > %.0f%%" % (rate * 100, thr * 100)})
                imputed[f] = {"action": "drop_column", "missing": miss, "rate": rate}
                continue
            if types.get(f) == "numeric":
                vals = [x for x in (to_float(r.get(f)) for r in data) if x is not None]
                sv = sorted(vals)
                if num_strategy == "none" or not sv:
                    imputed[f] = {"action": "keep_missing", "missing": miss, "rate": rate}
                    continue
                if num_strategy == "mean":
                    fill = sum(sv) / len(sv)
                else:
                    fill = quantile(sv, 0.5)
                fc = "flag_missing_" + f
                nflag = 0
                for r in data:
                    r[fc] = 1 if is_missing(r.get(f)) else 0
                    nflag += r[fc]
                    if is_missing(r.get(f)):
                        r[f] = fill
                if nflag:
                    flag_cols.append(fc)
                imputed[f] = {"action": "%s_impute" % num_strategy, "missing": miss, "rate": rate, "value": fill}
            else:
                if cat_strategy == "none":
                    imputed[f] = {"action": "keep_missing", "missing": miss, "rate": rate}
                    continue
                cnt = {}
                for r in data:
                    if not is_missing(r.get(f)):
                        kk_ = str(r.get(f))
                        cnt[kk_] = cnt.get(kk_, 0) + 1
                fill = max(cnt.items(), key=lambda kv: kv[1])[0] if cnt else "缺失"
                for r in data:
                    if is_missing(r.get(f)):
                        r[f] = fill
                imputed[f] = {"action": "mode_impute", "missing": miss, "rate": rate, "value": fill}
        act_txt = ">%.0f%% 缺失丢列；数值列%s填补并加 0/1 标记列；类别列%s填补" % (
            thr * 100, {"median": "中位数", "mean": "均值", "none": "不填补"}.get(num_strategy, num_strategy),
            {"mode": "众数", "none": "不填补"}.get(cat_strategy, cat_strategy))
        log.append({"rule": "R5_missing", "action": act_txt, "details": imputed,
                    "rows_before": len(rows), "rows_after": len(data), "cols_before": len(fields),
                    "cols_after": len([f for f in fields if f not in {d["column"] for d in dropped}]),
                    "source": s5, "params": p5})
    for d in dropped:
        if d["column"] in fields:
            fields.remove(d["column"])
            types.pop(d["column"], None)

    # R6 异常值：IQR（k 可显式指定）只标记不删除 / 或显式剔除
    k_out = float(spec.get("outlier_k", 1.5))
    act_out = spec.get("outlier_action", "flag")
    outliers = {}
    out_ids = set()
    nb6 = len(data)
    for f in fields:
        if types.get(f) != "numeric":
            continue
        vals = sorted(r.get(f) for r in data if isinstance(r.get(f), float))
        if len(vals) < 4:
            continue
        q1, q3 = quantile(vals, 0.25), quantile(vals, 0.75)
        iqr = q3 - q1
        lo, hi = q1 - k_out * iqr, q3 + k_out * iqr
        nflag = 0
        fc = "flag_outlier_" + f
        for r in data:
            v = r.get(f)
            fl = 1 if (isinstance(v, (int, float)) and (v < lo or v > hi)) else 0
            r[fc] = fl
            nflag += fl
            if fl:
                out_ids.add(id(r))
        if nflag:
            flag_cols.append(fc)
        outliers[f] = {"lo": lo, "hi": hi, "n": nflag, "rate": nflag / max(1, nb6)}
    if act_out == "drop" and out_ids:
        data = [r for r in data if id(r) not in out_ids]
    log.append({"rule": "R6_outlier",
                "action": ("IQR(%.1f) 只标记不删除（flag_outlier_* 列）" % k_out) if act_out == "flag" else ("IQR(%.1f) 显式剔除离群行（删除 %d 行）" % (k_out, nb6 - len(data))),
                "details": outliers, "rows_before": nb6, "rows_after": len(data), "dropped_rows": nb6 - len(data),
                "source": src.get("outlier_k") or src.get("outlier_action") or "default",
                "params": {"k": k_out, "action": act_out}})

    fields = fields + flag_cols
    for fc in flag_cols:
        types[fc] = "flag"
    return fields, data, types, log, imputed, outliers, dropped


# ------------------------------------------------------------------ 线性代数（纯 Python，OLS 用）
def _mat_inv(A):
    n = len(A)
    M = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            return None
        M[col], M[piv] = M[piv], M[col]
        p = M[col][col]
        M[col] = [x / p for x in M[col]]
        for r in range(n):
            if r != col and M[r][col] != 0:
                f = M[r][col]
                M[r] = [a - f * b for a, b in zip(M[r], M[col])]
    return [row[n:] for row in M]


def ols(y, Xcols, names):
    """最小二乘：y ~ 1 + Xcols（Xcols 是列向量列表）。返回系数/标准误/t/p/R²。"""
    n = len(y)
    if n == 0 or not Xcols:
        return None
    cols = [[1.0] * n] + Xcols
    p = len(cols)
    if n <= p:
        return {"error": "样本量 %d 不足（参数 %d 个）" % (n, p), "n": n, "names": ["intercept"] + names}
    XtX = [[sum(cols[i][k] * cols[j][k] for k in range(n)) for j in range(p)] for i in range(p)]
    Xty = [sum(cols[i][k] * y[k] for k in range(n)) for i in range(p)]
    inv = _mat_inv(XtX)
    if inv is None:
        return {"error": "设计矩阵奇异（有共线列）", "n": n, "names": ["intercept"] + names}
    beta = [sum(inv[i][j] * Xty[j] for j in range(p)) for i in range(p)]
    fitted = [sum(beta[i] * cols[i][k] for i in range(p)) for k in range(n)]
    resid = [y[k] - fitted[k] for k in range(n)]
    rss = sum(r * r for r in resid)
    ybar = sum(y) / n
    tss = sum((v - ybar) ** 2 for v in y)
    r2 = 1 - rss / tss if tss > 0 else 0.0
    adj = 1 - (1 - r2) * (n - 1) / max(1, n - p)
    s2 = rss / (n - p)
    se = [math.sqrt(max(0.0, s2 * inv[i][i])) for i in range(p)]
    tvals = [(beta[i] / se[i]) if se[i] > 0 else float("nan") for i in range(p)]
    pvals = [t_sf2(tvals[i], n - p) for i in range(p)]
    fstat = ((tss - rss) / max(1, p - 1)) / s2 if (s2 > 0 and p > 1) else float("nan")
    fp = f_sf(fstat, p - 1, n - p) if not math.isnan(fstat) else float("nan")
    return {"names": ["intercept"] + list(names), "coef": beta, "se": se, "t": tvals, "p": pvals,
            "n": n, "r2": r2, "adj_r2": adj, "f": fstat, "f_p": fp, "resid_sd": math.sqrt(s2)}


# ------------------------------------------------------------------ 统计
def _ranks(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    r = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    if sxx <= 0 or syy <= 0:
        return None
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    if abs(r) >= 1.0:
        return {"r": r, "p": 0.0, "n": n}
    t = r * math.sqrt((n - 2) / (1 - r * r))
    return {"r": r, "p": t_sf2(t, n - 2), "n": n}


def spearman(x, y):
    if len(x) < 3:
        return None
    res = pearson(_ranks(x), _ranks(y))
    return res


def kruskal(groups):
    """groups: [[vals], ...] → H, p（含并列校正）。"""
    allv = [v for g in groups for v in g]
    N = len(allv)
    if N < 4 or len(groups) < 2:
        return None
    r = _ranks(allv)
    pos, rs = 0, []
    for g in groups:
        rs.append(sum(r[pos:pos + len(g)]))
        pos += len(g)
    H = 12.0 / (N * (N + 1)) * sum(ri * ri / len(g) for ri, g in zip(rs, groups)) - 3 * (N + 1)
    # 并列校正
    cnt = {}
    for v in allv:
        cnt[v] = cnt.get(v, 0) + 1
    tie = sum(c ** 3 - c for c in cnt.values())
    if tie:
        H /= (1 - tie / float(N ** 3 - N))
    return {"H": H, "p": chi2_sf(max(0.0, H), len(groups) - 1), "df": len(groups) - 1}


def anova(groups):
    allv = [v for g in groups for v in g]
    N, k = len(allv), len(groups)
    if N <= k or k < 2:
        return None
    grand = sum(allv) / N
    ssb = sum(len(g) * (sum(g) / len(g) - grand) ** 2 for g in groups if g)
    ssw = sum((v - sum(g) / len(g)) ** 2 for g in groups if g for v in g)
    if k - 1 <= 0 or N - k <= 0:
        return None
    msb, msw = ssb / (k - 1), ssw / (N - k)
    F = (msb / msw) if msw > 0 else float("inf")
    return {"F": F, "p": f_sf(F, k - 1, N - k), "df1": k - 1, "df2": N - k,
            "eta2": ssb / (ssb + ssw) if (ssb + ssw) > 0 else 0.0}


def welch(x, y):
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return None
    m1, m2 = sum(x) / n1, sum(y) / n2
    v1 = sum((a - m1) ** 2 for a in x) / (n1 - 1)
    v2 = sum((b - m2) ** 2 for b in y) / (n2 - 1)
    se = math.sqrt(v1 / n1 + v2 / n2)
    if se <= 0:
        return None
    t = (m1 - m2) / se
    df = (v1 / n1 + v2 / n2) ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2)) if n1 + n2 > 2 else 0.0
    d = (m1 - m2) / sp if sp > 0 else float("nan")
    return {"t": t, "df": df, "p": t_sf2(t, df), "diff": m1 - m2, "cohen_d": d}


def holm(pvals):
    """Holm–Bonferroni 逐步校正：返回与输入等长的校正后 p 列表（None 保持 None）。"""
    idx = [(i, p) for i, p in enumerate(pvals) if p is not None]
    out = [None] * len(pvals)
    m = len(idx)
    if not m:
        return out
    idx.sort(key=lambda z: z[1])
    run = 0.0
    for k, (i, p) in enumerate(idx):
        adj = min(1.0, (m - k) * p)
        run = max(run, adj)
        out[i] = run
    return out


def run_queries(db_path, queries, outdir, max_head=8):
    """在 SQLite 库上执行分析者写的查询 {qid: SQL}，每条结果写 <outdir>/query_results/<qid>.csv。"""
    res = {}
    qdir = os.path.join(outdir, "query_results")
    try:
        os.makedirs(qdir, exist_ok=True)
    except Exception:  # noqa: BLE001
        pass
    con = None
    try:
        con = sqlite3.connect(db_path)
    except Exception as e:  # noqa: BLE001
        for k, sql in queries.items():
            res[str(k)] = {"sql": sql, "ok": False, "error": "无法打开数据库 %s：%s" % (os.path.basename(db_path), e), "rows": [], "columns": []}
        return res
    for qid, sql in queries.items():
        qid = str(qid)
        rec = {"sql": sql, "ok": False, "columns": [], "rows": [], "n_rows": 0, "head": [], "file": None, "db": os.path.basename(db_path)}
        try:
            cur = con.execute(sql)
            cols = [d[0] for d in (cur.description or [])]
            rows = [list(r) for r in cur.fetchall()]
            rec.update({"ok": True, "columns": cols, "n_rows": len(rows), "head": rows[:max_head]})
            safe = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", qid) or "q"
            fp = os.path.join(qdir, safe + ".csv")
            with open(fp, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(cols)
                for r in rows:
                    w.writerow(r)
            rec["file"] = fp
            # 数值列摘要（均值/最小/最大），便于报告直接引用
            summ = {}
            for j, c in enumerate(cols):
                vals = [to_float(r[j]) for r in rows if j < len(r)]
                vals = [v for v in vals if v is not None]
                if vals:
                    summ[c] = {"n": len(vals), "mean": sum(vals) / len(vals), "min": min(vals), "max": max(vals)}
            rec["column_summary"] = summ
            rec["rows"] = rows[:50]
        except Exception as e:  # noqa: BLE001
            rec["error"] = "%s: %s" % (type(e).__name__, e)
        res[qid] = rec
    try:
        con.close()
    except Exception:  # noqa: BLE001
        pass
    return res


def complete_case_sensitivity(fields, rows_raw, types, stats):
    """缺失填补的敏感性对照：未填补的完整案例子集 vs 填补后（相关与回归系数）。无缺失列返回 None。"""
    miss_cols = []
    for f in fields:
        if types.get(f) == "numeric":
            if any(is_missing(r.get(f)) for r in rows_raw):
                miss_cols.append(f)
    if not miss_cols:
        return None
    sub = []
    for r in rows_raw:
        if any(is_missing(r.get(c)) for c in miss_cols):
            continue
        rr, ok = {}, True
        for f in fields:
            v = r.get(f)
            if types.get(f) == "numeric":
                fv = to_float(v)
                if fv is None:
                    ok = False
                    break
                rr[f] = fv
            else:
                rr[f] = v
        if ok:
            sub.append(rr)
    out = {"missing_columns": miss_cols, "n_complete": len(sub), "n_total": len(rows_raw),
           "correlations": [], "regression": None, "material_change": []}
    for c in (stats.get("correlations") or [])[:12]:
        xs, ys = [], []
        for r in sub:
            x, y = r.get(c["x"]), r.get(c["y"])
            if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                xs.append(x); ys.append(y)
        pr = pearson(xs, ys)
        if not pr:
            continue
        out["correlations"].append({"x": c["x"], "y": c["y"], "r_imputed": c["pearson"], "r_complete": pr["r"], "n_complete": pr["n"]})
        d = abs(pr["r"] - c["pearson"])
        flip = (pr["r"] * c["pearson"] < 0)
        if flip or d > 0.05:
            out["material_change"].append("相关 %s~%s：填补后 r=%s（n=%d） vs 完整案例 r=%s（n=%d）%s" % (
                c["x"], c["y"], fmt(c["pearson"]), c["n"], fmt(pr["r"]), pr["n"], "，方向相反" if flip else ""))
    reg = stats.get("regression")
    if reg and "coef" in reg:
        y = reg["y"]
        preds = reg["names"][1:]
        rows_ok = [r for r in sub if isinstance(r.get(y), (int, float)) and all(isinstance(r.get(p), (int, float)) for p in preds)]
        if len(rows_ok) > len(preds) + 2:
            res = _ols_safe([float(r[y]) for r in rows_ok], [[float(r[p]) for r in rows_ok] for p in preds], preds)
            if res and "coef" in res:
                coef_c = dict(zip(res["names"], res["coef"]))
                pairs = []
                for nm, co in zip(reg["names"], reg["coef"]):
                    cc = coef_c.get(nm)
                    pairs.append({"term": nm, "coef_imputed": co, "coef_complete": cc, "n_complete": res["n"]})
                    if cc is not None and co not in (0, None) and (co * cc < 0 or abs(cc - co) > 0.25 * abs(co)):
                        out["material_change"].append("回归系数 %s：填补后 %s vs 完整案例 %s（n %d → %d）" % (nm, fmt(co), fmt(cc), reg["n"], res["n"]))
                out["regression"] = {"y": y, "terms": pairs, "r2_imputed": reg["r2"], "r2_complete": res["r2"],
                                     "n_imputed": reg["n"], "n_complete": res["n"]}
    return out


def analyze(fields, data, types, targets=None, max_groups=60):
    """描述统计 + 相关 + 分组比较 + OLS。targets: case 指定的因变量列名（可空）。"""
    numeric = [f for f in fields if types.get(f) == "numeric"]
    cats = [f for f in fields if types.get(f) == "categorical"]
    flags = [f for f in fields if types.get(f) == "flag"]
    out = {"descriptive": {}, "correlations": [], "groups": [], "regression": None, "targets": [], "notes": []}
    for f in numeric:
        out["descriptive"][f] = num_stats([r.get(f) for r in data if isinstance(r.get(f), (int, float))])

    # 相关（Pearson + Spearman）
    for i in range(len(numeric)):
        for j in range(i + 1, len(numeric)):
            a, b = numeric[i], numeric[j]
            xs, ys = [], []
            for r in data:
                x, y = r.get(a), r.get(b)
                if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                    xs.append(x); ys.append(y)
            pr = pearson(xs, ys)
            sr = spearman(xs, ys)
            if pr:
                out["correlations"].append({"x": a, "y": b, "pearson": pr["r"], "pearson_p": pr["p"],
                                            "spearman": (sr or {}).get("r"), "spearman_p": (sr or {}).get("p"), "n": pr["n"]})
    out["correlations"].sort(key=lambda d: -abs(d["pearson"]))

    # 分组比较
    for c in cats:
        vals = sorted(set(str(r.get(c)) for r in data if not is_missing(r.get(c))))
        if not (2 <= len(vals) <= 12):
            continue
        for y in numeric:
            groups, names = [], []
            for v in vals:
                g = [r.get(y) for r in data if str(r.get(c)) == v and isinstance(r.get(y), (int, float))]
                if g:
                    groups.append(g); names.append(v)
            if len(groups) < 2:
                continue
            a = anova(groups)
            if not a:
                continue
            rec = {"group_by": c, "variable": y, "k": len(groups), "n": sum(len(g) for g in groups),
                   "group_stats": [{"name": nm, "n": len(g), "mean": sum(g) / len(g),
                                    "sd": (math.sqrt(sum((x - sum(g) / len(g)) ** 2 for x in g) / (len(g) - 1)) if len(g) > 1 else 0.0)}
                                   for nm, g in zip(names, groups)],
                   "anova_F": a["F"], "anova_p": a["p"], "eta2": a["eta2"]}
            kw = kruskal(groups)
            if kw:
                rec["kruskal_H"], rec["kruskal_p"] = kw["H"], kw["p"]
            if len(groups) == 2:
                wt = welch(groups[0], groups[1])
                if wt:
                    rec["welch_t"], rec["welch_df"], rec["welch_p"] = wt["t"], wt["df"], wt["p"]
                    rec["cohen_d"] = wt["cohen_d"]
            out["groups"].append(rec)
    # 方差齐性粗检：组间标准差最大/最小比
    for g in out["groups"]:
        sds = [d["sd"] for d in g["group_stats"] if d.get("sd")]
        if len(sds) >= 2:
            ratio = max(sds) / max(1e-12, min(sds))
            g["sd_ratio"] = ratio
            g["homogeneity"] = ("方差不齐（组间 SD 比 %.2f > 2 → 参考 Welch / Kruskal-Wallis p）" % ratio if ratio > 2
                                else "方差大致齐（组间 SD 比 %.2f）" % ratio)
    out["groups"].sort(key=lambda d: d["anova_p"])
    if len(out["groups"]) > max_groups:
        out["groups"] = out["groups"][:max_groups]
    # Holm–Bonferroni 校正（分组检验族内）
    adj = holm([g["anova_p"] for g in out["groups"]])
    for g, pa in zip(out["groups"], adj):
        g["anova_p_holm"] = pa
        g["sig_raw"] = bool(g["anova_p"] < 0.05)
        g["sig_holm"] = bool(pa is not None and pa < 0.05)
    # 多重比较提醒
    ntest = max(1, len(out["groups"]) + len(out["correlations"]))
    sig = sum(1 for g in out["groups"] if g["anova_p"] < 0.05)
    sig_h = sum(1 for g in out["groups"] if g.get("sig_holm"))
    out["n_tests"] = ntest
    out["notes"].append("共做 %d 个分组检验 + %d 个相关检验；分组检验未校正显著 %d 个，经 Holm 校正后仍显著 %d 个；相关检验只报原始 p（Bonferroni 阈值 0.05/%d=%.4g）"
                        % (len(out["groups"]), len(out["correlations"]), sig, sig_h, ntest, 0.05 / ntest))

    # 回归：targets 里第一个数值列（或 case 指定）；否则取与其它变量平均 |r| 最大的数值列
    tg = [t for t in (targets or []) if t in numeric]
    if not tg and numeric:
        best = None
        for f in numeric:
            rs = [abs(c["pearson"]) for c in out["correlations"] if f in (c["x"], c["y"])]
            score = sum(rs) / len(rs) if rs else 0
            if best is None or score > best[0]:
                best = (score, f)
        if best and best[0] > 0.05:
            tg = [best[1]]
    out["targets"] = tg
    if tg:
        y = tg[0]
        cand = [f for f in numeric if f != y]   # 回归只用实质数值变量，质量标记列（flag_*）不进模型
        preds = []
        for f in cand:
            vals = [r.get(f) for r in data if isinstance(r.get(f), (int, float))]
            if len(vals) >= 3 and max(vals) > min(vals):
                preds.append(f)
        rows_ok = [r for r in data if isinstance(r.get(y), (int, float)) and all(isinstance(r.get(p), (int, float)) for p in preds)]
        if rows_ok and preds:
            yv = [float(r[y]) for r in rows_ok]
            Xc = [[float(r[p]) for r in rows_ok] for p in preds]
            res = _ols_safe(yv, Xc, preds)
            if res:
                res["y"] = y
                out["regression"] = res
    return out


def _ols_safe(yv, Xc, names):
    """先直接拟合；奇异/共线时按 |r| 最大的一对逐步剔除一个自变量，再拟合。"""
    res = ols(yv, Xc, names)
    if res and "error" not in res:
        return res
    keep = list(range(len(names)))
    while len(keep) > 1:
        sub = [Xc[i] for i in keep]
        nm = [names[i] for i in keep]
        r = ols(yv, sub, nm)
        if r and "error" not in r:
            r["dropped_collinear"] = [names[i] for i in range(len(names)) if i not in keep]
            return r
        best = None
        for a in range(len(keep)):
            for b in range(a + 1, len(keep)):
                c = pearson(Xc[keep[a]], Xc[keep[b]])
                if c and (best is None or abs(c["r"]) > best[0]):
                    best = (abs(c["r"]), b)
        if best is None:
            break
        keep.pop(best[1])
    return res


# ------------------------------------------------------------------ SVG 图表（纯字符串生成，不依赖 matplotlib；原生 <text>，可编辑）
def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _nice_ticks(lo, hi, n=5):
    if hi <= lo:
        hi = lo + 1.0
    raw = (hi - lo) / float(n)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    start = math.ceil(lo / step) * step
    ticks = []
    v = start
    while v <= hi + 1e-9 * step and len(ticks) < 20:
        ticks.append(v)
        v += step
    return ticks


def _svg(w, h, title, body):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
            'font-family="Arial, Helvetica, sans-serif">\n' % (w, h, w, h)
            + '<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>\n' % (w, h)
            + '<text x="%.1f" y="22" font-size="15" text-anchor="middle" fill="#1a1a1a">%s</text>\n' % (w / 2.0, esc(title))
            + "\n".join(body) + "\n</svg>\n")


def _frame(o, ml, mt, pw, ph, xlo, xhi, ylo, yhi, xlabel, ylabel, xform=None, yform=None):
    xform = xform or (lambda v: fmt(v, 4))
    yform = yform or (lambda v: fmt(v, 4))
    o.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333333" stroke-width="1"/>' % (ml, mt + ph, ml + pw, mt + ph))
    o.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#333333" stroke-width="1"/>' % (ml, mt, ml, mt + ph))
    for t in _nice_ticks(xlo, xhi):
        px = ml + (t - xlo) / (xhi - xlo) * pw
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (px, mt + ph, px, mt + ph + 4))
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="middle" fill="#1a1a1a">%s</text>' % (px, mt + ph + 17, esc(xform(t))))
    for t in _nice_ticks(ylo, yhi):
        py = mt + (1 - (t - ylo) / (yhi - ylo)) * ph
        o.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (ml - 4, py, ml, py))
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="end" fill="#1a1a1a">%s</text>' % (ml - 7, py + 4, esc(yform(t))))
    if xlabel:
        o.append('<text x="%.1f" y="%d" font-size="12" text-anchor="middle" fill="#1a1a1a">%s</text>' % (ml + pw / 2.0, mt + ph + 36, esc(xlabel)))
    if ylabel:
        o.append('<text x="16" y="%.1f" font-size="12" text-anchor="middle" fill="#1a1a1a" transform="rotate(-90 16 %.1f)">%s</text>'
                 % (mt + ph / 2.0, mt + ph / 2.0, esc(ylabel)))


def chart_hist(values, title, xlabel, nbins=20, w=660, h=420):
    ml, mr, mt, mb = 66, 22, 44, 58
    pw, ph = w - ml - mr, h - mt - mb
    vals = [float(v) for v in values if isinstance(v, (int, float))]
    if not vals:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    lo, hi = min(vals), max(vals)
    if hi <= lo:
        hi = lo + 1.0
    counts = [0] * nbins
    for v in vals:
        counts[min(nbins - 1, int((v - lo) / (hi - lo) * nbins))] += 1
    ymax = max(counts) or 1
    o = []
    _frame(o, ml, mt, pw, ph, lo, hi, 0, ymax, xlabel, "频数")
    bw = pw / float(nbins)
    for i, c in enumerate(counts):
        if c <= 0:
            continue
        bh = c / float(ymax) * ph
        o.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="#4c72b0" stroke="#2b4a7a" stroke-width="0.5"/>'
                 % (ml + i * bw + 0.5, mt + ph - bh, max(1.0, bw - 1.0), bh))
    return _svg(w, h, title, o)


def chart_box(groups, title, ylabel, w=660, h=420):
    """groups: [(name, values)]"""
    ml, mr, mt, mb = 66, 22, 44, 64
    pw, ph = w - ml - mr, h - mt - mb
    allv = [float(v) for _, g in groups for v in g if isinstance(v, (int, float))]
    if not allv:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    lo, hi = min(allv), max(allv)
    pad = 0.05 * (hi - lo if hi > lo else 1.0)
    lo, hi = lo - pad, hi + pad
    o = []
    _frame(o, ml, mt, pw, ph, 0, len(groups), lo, hi, "", ylabel,
           xform=lambda v: "", yform=lambda v: fmt(v, 4))
    step = pw / float(len(groups))
    for i, (nm, g) in enumerate(groups):
        vals = sorted(float(v) for v in g if isinstance(v, (int, float)))
        if not vals:
            continue
        q1, med, q3 = quantile(vals, 0.25), quantile(vals, 0.5), quantile(vals, 0.75)
        iqr = q3 - q1
        low = min(v for v in vals if v >= q1 - 1.5 * iqr)
        high = max(v for v in vals if v <= q3 + 1.5 * iqr)

        def Y(v):
            return mt + (1 - (v - lo) / (hi - lo)) * ph
        cx = ml + step * (i + 0.5)
        bw = min(46.0, step * 0.5)
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (cx, Y(high), cx, Y(q3)))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (cx, Y(q1), cx, Y(low)))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (cx - bw / 4, Y(high), cx + bw / 4, Y(high)))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#333333" stroke-width="1"/>' % (cx - bw / 4, Y(low), cx + bw / 4, Y(low)))
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#9ecae1" stroke="#1f4e79" stroke-width="1"/>'
                 % (cx - bw / 2.0, Y(q3), bw, max(1.0, Y(q1) - Y(q3))))
        o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1f4e79" stroke-width="2"/>' % (cx - bw / 2.0, Y(med), cx + bw / 2.0, Y(med)))
        for v in vals:
            if v < low or v > high:
                o.append('<circle cx="%.1f" cy="%.1f" r="2.5" fill="#d62728"/>' % (cx, Y(v)))
        o.append('<text x="%.1f" y="%d" font-size="11" text-anchor="middle" fill="#1a1a1a">%s</text>' % (cx, mt + ph + 17, esc(str(nm)[:14])))
    return _svg(w, h, title, o)


def chart_bar(labels, counts, title, ylabel="计数", w=660, h=420):
    ml, mr, mt, mb = 66, 22, 44, 76
    pw, ph = w - ml - mr, h - mt - mb
    if not counts:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    ymax = max(counts) or 1
    o = []
    _frame(o, ml, mt, pw, ph, 0, len(labels), 0, ymax, "", ylabel, xform=lambda v: "")
    step = pw / float(len(labels))
    for i, (lb, c) in enumerate(zip(labels, counts)):
        bh = c / float(ymax) * ph
        cx = ml + step * (i + 0.5)
        bw = min(52.0, step * 0.62)
        o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#4c72b0" stroke="#2b4a7a" stroke-width="0.5"/>'
                 % (cx - bw / 2.0, mt + ph - bh, bw, max(1.0, bh)))
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="middle" fill="#1a1a1a">%d</text>' % (cx, mt + ph - bh - 4, c))
        o.append('<text x="%.1f" y="%d" font-size="11" text-anchor="middle" fill="#1a1a1a">%s</text>' % (cx, mt + ph + 17, esc(str(lb)[:14])))
    return _svg(w, h, title, o)


def chart_heatmap(labels, matrix, title, w=680, h=560):
    ml, mr, mt, mb = 96, 60, 48, 90
    n = len(labels)
    pw, ph = w - ml - mr, h - mt - mb
    if n == 0:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    cell = min(pw / float(n), ph / float(n))
    o = []
    for i in range(n):
        for j in range(n):
            v = matrix[i][j]
            if v is None:
                col = "#f0f0f0"
            elif v >= 0:
                k = min(1.0, v)
                col = "#%02x%02x%02x" % (int(255 - 90 * k), int(255 - 40 * k), int(255 - 10 * k))
            else:
                k = min(1.0, -v)
                col = "#%02x%02x%02x" % (int(255 - 10 * k), int(255 - 90 * k), int(255 - 90 * k))
            x = ml + j * cell
            y = mt + i * cell
            o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="#ffffff" stroke-width="1"/>' % (x, y, cell, cell, col))
            if n <= 12:
                o.append('<text x="%.1f" y="%.1f" font-size="10" text-anchor="middle" fill="#1a1a1a">%s</text>'
                         % (x + cell / 2.0, y + cell / 2.0 + 3.5, fmt(v, 2) if v is not None else "NA"))
    for j, lb in enumerate(labels):
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="end" fill="#1a1a1a">%s</text>' % (ml + j * cell + cell / 2.0, mt - 6, esc(str(lb)[:12])))
        o.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="end" fill="#1a1a1a">%s</text>' % (ml - 6, mt + j * cell + cell / 2.0 + 4, esc(str(lb)[:12])))
    return _svg(w, h, title, o)


def chart_scatter(xs, ys, title, xlabel, ylabel, w=660, h=440):
    ml, mr, mt, mb = 66, 22, 44, 58
    pw, ph = w - ml - mr, h - mt - mb
    pts = [(float(a), float(b)) for a, b in zip(xs, ys) if isinstance(a, (int, float)) and isinstance(b, (int, float))]
    if not pts:
        return _svg(w, h, title, ["<text x=\"20\" y=\"60\" font-size=\"12\">无数据</text>"])
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    if x1 <= x0:
        x1 = x0 + 1
    if y1 <= y0:
        y1 = y0 + 1
    o = []
    _frame(o, ml, mt, pw, ph, x0, x1, y0, y1, xlabel, ylabel)
    for a, b in pts:
        px = ml + (a - x0) / (x1 - x0) * pw
        py = mt + (1 - (b - y0) / (y1 - y0)) * ph
        o.append('<circle cx="%.1f" cy="%.1f" r="3" fill="#4c72b0" fill-opacity="0.75"/>' % (px, py))
    return _svg(w, h, title, o)


# ------------------------------------------------------------------ 结论（只用 stats 里的数字，报告与 result.json 同源）
def make_conclusions(stats, prof, log, dropped, outliers):
    out = []
    if stats.get("correlations"):
        c = stats["correlations"][0]
        out.append("最强线性相关：%s 与 %s，Pearson r=%s（p=%s，n=%d），Spearman ρ=%s。"
                   % (c["x"], c["y"], fmt(c["pearson"]), fmt(c["pearson_p"]), c["n"], fmt(c.get("spearman"))))
    else:
        out.append("数值列不足 2 列，未计算相关。")
    tgs = stats.get("targets") or []
    grps = stats.get("groups", [])
    sig = [g for g in grps if g.get("sig_holm")]
    raw_only = [g for g in grps if g.get("anova_p") is not None and g["anova_p"] < 0.05 and not g.get("sig_holm")]
    if tgs:
        sig.sort(key=lambda g: (0 if g["variable"] == tgs[0] else 1, g["anova_p"]))
    for g in sig[:3]:
        gs = sorted(g["group_stats"], key=lambda d: -d["mean"])
        extra = ""
        if "welch_p" in g:
            extra = "；两组 Welch t=%s、p=%s、Cohen d=%s" % (fmt(g["welch_t"]), fmt(g["welch_p"]), fmt(g.get("cohen_d")))
        if g.get("homogeneity"):
            extra += "；%s" % g["homogeneity"]
        out.append("分组差异（Holm 校正后仍显著）：%s 在 %s 各水平间差异显著（ANOVA F=%s，p=%s，Holm p=%s，η²=%s，k=%d，n=%d）；均值最高 %s=%s、最低 %s=%s%s。"
                   % (g["variable"], g["group_by"], fmt(g["anova_F"]), fmt(g["anova_p"]), fmt(g.get("anova_p_holm")), fmt(g["eta2"]),
                      g["k"], g["n"], gs[0]["name"], fmt(gs[0]["mean"]), gs[-1]["name"], fmt(gs[-1]["mean"]), extra))
    if raw_only:
        w = raw_only[0]
        out.append("另有 %d 组比较原始 p<0.05 但经 Holm 校正后不显著（最小原始 p=%s，来自 %s × %s），不作“显著差异”结论。"
                   % (len(raw_only), fmt(w["anova_p"]), w["variable"], w["group_by"]))
    if not sig and not raw_only and grps:
        g = grps[0]
        out.append("分组检验：共 %d 组比较，未校正 p<0.05 的有 0 组（最小 p=%s，来自 %s × %s）。"
                   % (len(grps), fmt(g["anova_p"]), g["variable"], g["group_by"]))
    reg = stats.get("regression")
    if reg and "coef" in reg:
        idx = sorted(range(1, len(reg["names"])),
                     key=lambda i: -abs(0.0 if math.isnan(reg["t"][i]) else reg["t"][i]))[:3]
        names = "、".join("%s(t=%s)" % (reg["names"][i], fmt(reg["t"][i])) for i in idx)
        out.append("回归（OLS）：因变量 %s，R²=%s（adj R²=%s），n=%d，整体 F=%s（p=%s）；|t| 最大的自变量：%s。"
                   % (reg.get("y"), fmt(reg["r2"]), fmt(reg["adj_r2"]), reg["n"], fmt(reg.get("f")), fmt(reg.get("f_p")), names))
    elif reg:
        out.append("回归未完成：%s" % reg.get("error", "未知原因"))
    if dropped:
        out.append("丢弃了 %d 列：%s。" % (len(dropped), "、".join("%s（%s）" % (d["column"], d["reason"]) for d in dropped)))
    outliers = {k: v for k, v in (outliers or {}).items() if v.get("n", 0) > 0}
    n_out = sum(v["n"] for v in outliers.values()) if outliers else 0
    if n_out:
        top = sorted(outliers.items(), key=lambda kv: -kv[1]["n"])[:3]
        _r6 = next((e for e in (log or []) if e.get("rule") == "R6_outlier"), {})
        _p6 = _r6.get("params") or {}
        _k6 = float(_p6.get("k", 1.5))
        _a6 = _p6.get("action", "flag")
        out.append("异常值（IQR k=%.1f 规则，%s）：标记 %d 个单元格，主要来自 %s。"
                   % (_k6, "仅标记未删除" if _a6 == "flag" else "已按显式规则剔除离群行", n_out,
                      "、".join("%s(%d)" % (k, v["n"]) for k, v in top)))
    out.append("统计口径：分组检验同时报原始 p 与 Holm 校正 p（是否显著按校正后判断），相关检验报原始 p（共 %d 个检验，Bonferroni 阈值 %s）；结论按证据强度理解。"
               % (stats.get("n_tests", 0), fmt(0.05 / max(1, stats.get("n_tests", 1)))))
    return out


def build_report(case_id, case, info):
    """把 info（run_analysis 汇总）渲染为中文 Markdown 报告。"""
    L = []
    A = L.append
    prof, stat, log = info["profile_before"], info["stats"], info["clean_log"]
    q = info.get("questions") or []
    A("# 数据分析报告：%s" % (case_id or "case"))
    A("")
    if case.get("title") or case.get("name"):
        A("**任务**：%s" % (case.get("title") or case.get("name")))
        A("")
    if q:
        A("**题目要求/问题**")
        for i, s in enumerate(q[:10], 1):
            A("%d. %s" % (i, s))
        A("")
    ans = info.get("answers") or []
    A("## 逐题结论与依据")
    A("")
    if ans:
        for i, a in enumerate(ans, 1):
            qid = a.get("question_id") or ("Q%d" % i)
            qt = a.get("question") or (q[i - 1] if i - 1 < len(q) else "")
            A("### %s｜%s" % (qid, qt))
            A("")
            A("- **结论**：%s" % (a.get("answer") or ""))
            kn = a.get("key_numbers")
            if kn:
                A("- **关键数值**：%s" % ("；".join(str(x) for x in (kn if isinstance(kn, (list, tuple)) else [kn]))))
            if a.get("method"):
                A("- **方法**：%s" % a["method"])
            src = a.get("sources")
            if src:
                A("- **来源**：%s" % ("；".join(str(x) for x in (src if isinstance(src, (list, tuple)) else [src]))))
            if a.get("uncertainty"):
                A("- **不确定/局限**：%s" % a["uncertainty"])
            A("")
    else:
        A("- 未提供 `answers.json`：本题逐题作答应由分析者写入 `/app/work/answers.json` 后用 `--answers` 重跑；以下为数字底座（画像/清洗/统计/图表）与规则留痕，供逐题引用。")
        A("")
    A("## 1. 摘要")
    A("")
    for c in info["conclusions"]:
        A("- " + c)
    A("")
    A("## 2. 数据与字段")
    A("")
    A("原始表：%d 行 × %d 列；清洗后：%d 行 × %d 列。" % (prof["n_rows"], prof["n_cols"], info["profile_after"]["n_rows"], info["profile_after"]["n_cols"]))
    A("")
    A("| 字段 | 类型 | 缺失 | 缺失率 | 唯一值 | 均值 | 标准差 | 最小 | 中位 | 最大 |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for f, d in prof["columns"].items():
        A("| %s | %s | %d | %s | %d | %s | %s | %s | %s | %s |" % (
            f, d["type"], d["missing"], fmt(d["missing_rate"]), d["n_unique"],
            fmt(d.get("mean")), fmt(d.get("sd")), fmt(d.get("min")), fmt(d.get("median")), fmt(d.get("max"))))
    A("")
    if info.get("queries"):
        A("### 数据库查询")
        A("")
        A("| 查询 | SQL | 状态 | 行数 |")
        A("|---|---|---|---|")
        for k, v in info["queries"].items():
            A("| %s | `%s` | %s | %s |" % (k, str(v.get("sql", ""))[:80].replace("|", "\\|"), "ok" if v.get("ok") else "失败", len(v.get("rows") or [])))
        A("")
        for k, v in info["queries"].items():
            if not v.get("ok"):
                A("- 查询 `%s` 失败：%s" % (k, v.get("error")))
        qhead = [(k, v) for k, v in info["queries"].items() if v.get("ok") and v.get("head")]
        for k, v in qhead:
            A("")
            A("查询 `%s` 前 %d 行（共 %d 行，完整结果 `%s`）：" % (k, len(v["head"]), v.get("n_rows", len(v.get("rows") or [])), v.get("file") or ""))
            A("")
            cols = v.get("columns") or []
            A("| " + " | ".join(str(c) for c in cols[:10]) + " |")
            A("|" + "---|" * len(cols[:10]))
            for r in v["head"][:6]:
                A("| " + " | ".join(str(x) for x in r[:10]) + " |")
            A("")
        if qhead:
            A("")
        if any(not v.get("ok") for v in info["queries"].values()):
            A("")
    A("## 3. 清洗规则与影响（每一步都留痕）")
    A("")
    A("| 规则 | 动作 | 影响 |")
    A("|---|---|---|")
    for e in log:
        if e["rule"] == "R1_trim":
            eff = "改动 %d 个单元格" % e["changed_cells"]
        elif e["rule"] == "R2_dedup":
            eff = "删除 %d 行（%d → %d）" % (e["dropped"], e["rows_before"], e["rows_after"])
        elif e["rule"] == "R3_coerce":
            eff = "转换 %d 个单元格" % e["converted_cells"]
        elif e["rule"] == "R5_missing":
            eff = "列 %d → %d；%s见 stats.json" % (e.get("cols_before", 0), e.get("cols_after", 0),
                                              ("删行 %d 行；" % e.get("dropped_rows", 0)) if e.get("dropped_rows") else "填补/丢列明细")
        elif e["rule"] == "R6_outlier":
            eff = "标记 %d 个单元格" % sum(v["n"] for v in e.get("details", {}).values())
        else:
            eff = ""
        A("| %s | %s | %s |" % (e["rule"], e["action"], eff))
    A("")
    if info.get("imputed"):
        A("缺失处理明细：")
        for f, d in info["imputed"].items():
            A("- `%s`：%s（缺失 %d 个，占 %s；%s）" % (f, d["action"], d["missing"], fmt(d["rate"]),
                                                   ("填补值 " + fmt(d.get("value"))) if "value" in d else "整列丢弃"))
        A("")
    A("## 4. 统计分析")
    A("")
    A("### 4.1 描述统计（清洗后）")
    A("")
    A("| 变量 | n | 均值 | 标准差 | 最小 | Q1 | 中位 | Q3 | 最大 | 偏度 |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for f, d in info["stats"]["descriptive"].items():
        if not d.get("n"):
            continue
        A("| %s | %d | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            f, d["n"], fmt(d["mean"]), fmt(d["sd"]), fmt(d["min"]), fmt(d["q1"]), fmt(d["median"]), fmt(d["q3"]), fmt(d["max"]), fmt(d["skew"])))
    A("")
    if info["stats"]["correlations"]:
        A("### 4.2 相关（按 |Pearson r| 降序，前 12 对）")
        A("")
        A("| 变量对 | Pearson r | p | Spearman ρ | n |")
        A("|---|---|---|---|---|")
        for c in info["stats"]["correlations"][:12]:
            A("| %s ~ %s | %s | %s | %s | %d |" % (c["x"], c["y"], fmt(c["pearson"]), fmt(c["pearson_p"]), fmt(c.get("spearman")), c["n"]))
        A("")
    if info["stats"]["groups"]:
        A("### 4.3 分组比较（ANOVA / Welch t / Kruskal-Wallis，按 p 升序，前 12 组）")
        A("")
        A("| 因变量 | 分组变量 | 组数 | ANOVA F | p | Holm p | 校正后显著 | η² | Welch p | Kruskal p | 各组均值 |")
        A("|---|---|---|---|---|---|---|---|---|---|---|")
        for g in info["stats"]["groups"][:12]:
            gs = "; ".join("%s=%s(n=%d)" % (d["name"], fmt(d["mean"]), d["n"]) for d in g["group_stats"][:8])
            A("| %s | %s | %d | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                g["variable"], g["group_by"], g["k"], fmt(g["anova_F"]), fmt(g["anova_p"]), fmt(g.get("anova_p_holm")),
                ("是" if g.get("sig_holm") else "否") if "anova_p_holm" in g else "—", fmt(g["eta2"]),
                fmt(g.get("welch_p")), fmt(g.get("kruskal_p")), gs[:140]))
        A("")
        A("注：`Holm p` 为同一族分组检验的 Holm–Bonferroni 校正值；是否“显著”按校正后判断。原始 p 与校正 p 同时列出，便于复核。")
        A("")
    reg = info["stats"].get("regression")
    if reg and "coef" in reg:
        A("### 4.4 多元线性回归（OLS）：%s ~ %s" % (reg.get("y"), " + ".join(reg["names"][1:])))
        A("")
        A("n=%d；R²=%s；adj R²=%s；F=%s（p=%s）；残差标准差=%s。" % (reg["n"], fmt(reg["r2"]), fmt(reg["adj_r2"]), fmt(reg.get("f")), fmt(reg.get("f_p")), fmt(reg.get("resid_sd"))))
        A("")
        A("| 项 | 系数 | 标准误 | t | p |")
        A("|---|---|---|---|---|")
        for i, nm in enumerate(reg["names"]):
            A("| %s | %s | %s | %s | %s |" % (nm, fmt(reg["coef"][i]), fmt(reg["se"][i]), fmt(reg["t"][i]), fmt(reg["p"][i])))
        A("")
    elif reg:
        A("### 4.4 回归")
        A("")
        A("未完成：%s" % reg.get("error"))
        A("")
    A("### 4.5 统计假设检查与缺失填补敏感性")
    A("")
    gs_ass = info["stats"].get("groups") or []
    if gs_ass:
        A("**方差齐性粗检（组间标准差最大/最小比）**：")
        A("")
        for g in gs_ass[:8]:
            if g.get("homogeneity"):
                A("- %s × %s：SD 比 %s → %s" % (g["variable"], g["group_by"], fmt(g.get("sd_ratio")), g["homogeneity"]))
        A("")
        A("**选择逻辑**：k=2 时同时给 ANOVA 与 Welch t（方差不齐看 Welch）；k>2 且 SD 比 >2 时以 Kruskal-Wallis 与 Welch 方向为准；"
          "各组样本量均 ≥10 时 ANOVA 对偏态较稳健，小样本/强偏态优先看 Kruskal-Wallis p。偏度见 4.1 表（|偏度|>1 视为强偏态）。")
        A("")
    sens = info.get("sensitivity")
    _sp = info.get("clean_spec") or {}
    if _sp.get("listwise"):
        A("**缺失处理（显式规则）**：含缺失的行整行删除（listwise），未做任何填补，因此不做「完整案例 vs 填补后」敏感性对照；"
          "清洗前 n=%s → 清洗后 n=%s（删除行数见 `rules.json` 的 `R5_missing`）。"
          % ((info.get("profile_before") or {}).get("n_rows"), (info.get("profile_after") or {}).get("n_rows")))
        A("")
    elif _sp.get("missing_numeric") == "none":
        A("**缺失处理（显式规则）**：保留缺失、不填补（统计基于可用观测）；不做填补敏感性对照。")
        A("")
    elif sens:
        _filltxt = {"mean": "均值填补后"}.get(_sp.get("missing_numeric", "median"), "中位数填补后")
        A("**缺失填补敏感性（未填补完整案例子集 vs %s）**：完整案例 n=%d / 原始 n=%d；含缺失的数值列：%s。"
          % (_filltxt, sens["n_complete"], sens["n_total"], "、".join(sens.get("missing_columns") or [])))
        A("")
        if sens.get("correlations"):
            A("| 变量对 | r（填补后） | r（完整案例） | n（完整案例） |")
            A("|---|---|---|---|")
            for c in sens["correlations"][:8]:
                A("| %s ~ %s | %s | %s | %d |" % (c["x"], c["y"], fmt(c["r_imputed"]), fmt(c["r_complete"]), c["n_complete"]))
            A("")
        rg = sens.get("regression")
        if rg:
            A("回归系数对照（因变量 %s；R² 填补后 %s vs 完整案例 %s；n %d vs %d）：" % (rg["y"], fmt(rg["r2_imputed"]), fmt(rg["r2_complete"]), rg["n_imputed"], rg["n_complete"]))
            A("")
            A("| 项 | 系数（填补后） | 系数（完整案例） |")
            A("|---|---|---|")
            for d in rg["terms"]:
                A("| %s | %s | %s |" % (d["term"], fmt(d["coef_imputed"]), fmt(d["coef_complete"])))
            A("")
        if sens.get("material_change"):
            A("**敏感性提示（≥1 处口径改变，已写入 uncertainty）**：")
            for m in sens["material_change"][:6]:
                A("- " + m)
            A("")
        else:
            A("对照结果未发现方向反转或 |Δr|>0.05、系数变化 >25% 的情形。")
            A("")
    else:
        A("数值列无缺失，不需要填补敏感性对照。")
        A("")
    A("## 5. 图表（为什么选这种图）")
    A("")
    A("| 图 | 文件 | 选图理由 |")
    A("|---|---|---|")
    for c in info["charts"]:
        A("| %s | `%s` | %s |" % (c["title"], c["rel"], c["why"]))
    A("")
    A("## 6. 局限与不确定性")
    A("")
    for u in info["uncertainty"]:
        A("- " + u)
    A("")
    A("## 7. 复现")
    A("")
    inv = info.get("invocation") or {}
    A("- 本次实际运行命令（绝对路径，可在任意工作目录重跑）：`%s`" % (inv.get("command") or "python3 <SKILL_DIR>/scripts/run_analysis.py --input /input --out /app/output --work /app/work"))
    A("- 默认命令（Skill 装在 `/skills/<skill-name>` 时）：`SKILL_DIR=$(dirname $(find /skills -name run_analysis.py 2>/dev/null | head -1))/..; python3 \"$SKILL_DIR/scripts/run_analysis.py\" --input /input --out /app/output --work /app/work`；规则固定、无随机数。")
    A("- 中间产物：`stats.json`（全部统计数字）、`clean_rows.csv`（清洗后数据 + 标记列）、`rules.json`（规则表）。")
    for d in info["data_files"]:
        A("- 输入 `%s`（sha256 前 16 位 `%s`，%d 行 %d 列）。" % (d["rel"], d["sha"], d["rows"], d["cols"]))
    A("- 依赖：Python 3 标准库；图表为 SVG（原生 `<text>` + 矢量图元，可编辑）。")
    A("")
    A("> 本报告数字由 `stats.json` 同源生成；`check_output.py` 会逐项核对报告数字与产物。")
    return "\n".join(L) + "\n"


def build_result(case_id, case, info, status="success"):
    art = info["artifacts"]
    res = {
        "case_id": case_id,
        "status": status,
        "task": case.get("title") or case.get("name") or "",
        "artifacts": art,
        "summary": (["%s：%s" % (a.get("question_id") or ("Q%d" % (i + 1)), a.get("answer")) for i, a in enumerate(info.get("answers") or [])]
                    + info["conclusions"]),
        "questions": info.get("questions") or [],
        "answers": info.get("answers") or [],
        "data_files": info["data_files"],
        "rows_raw": info["profile_before"]["n_rows"],
        "cols_raw": info["profile_before"]["n_cols"],
        "rows_clean": info["profile_after"]["n_rows"],
        "cols_clean": info["profile_after"]["n_cols"],
        "cleaning": [{"rule": e["rule"], "action": e["action"], "source": e.get("source", "default")} for e in info["clean_log"]],
        "stats_path": art.get("stats"),
        "charts": [{"file": c["file"], "rel": c["rel"], "title": c["title"]} for c in info["charts"]],
        "queries": {k: {"ok": bool(v.get("ok")), "rows": v.get("n_rows", len(v.get("rows") or [])), "error": v.get("error"), "file": v.get("file")}
                    for k, v in (info.get("queries") or {}).items()},
        "evidence": info["evidence"],
        "uncertainty": info["uncertainty"],
        "change_log": info["change_log"],
        "selfcheck": {"rule_consistency": info.get("rule_consistency")},
    }
    contract = case.get("output_contract")
    info["contract_notes"] = []
    if isinstance(contract, dict):
        for k, v in contract.items():
            if k not in res:
                res[k] = _contract_value(k, v, info)
                info["contract_notes"].append(k)
                if res[k] is None:
                    info["uncertainty"].append("output_contract 字段 `%s` 未识别（无对应产物），result.json 中置 null，不编造；相关数字见 report.md / stats.json" % k)
    elif isinstance(contract, list):
        for k in contract:
            kk = k if isinstance(k, str) else str(k)
            if kk not in res:
                res[kk] = _contract_value(kk, None, info)
                info["contract_notes"].append(kk)
                if res[kk] is None:
                    info["uncertainty"].append("output_contract 字段 `%s` 未识别（无对应产物），result.json 中置 null，不编造；相关数字见 report.md / stats.json" % kk)
    return res


def _contract_value(key, spec, info):
    """按 output_contract 的字段名猜一个真值（优先指到真实产物，不编造数字）。
    v3：判定顺序改为 query/sql → clean → report → chart/visual → stat/group/correl/regress/test/descript → 其余
    （修：cleaned_table 曾经因「table」排在「clean」前指到 stats.json；query_results 因「result」排在「query」前指到 stats.json；
    group_comparison / correlation_matrix / hypothesis_tests / visualizations 曾经置 null）。"""
    k = str(key).lower()
    art = info["artifacts"]
    if k == "required_files":
        outdir = os.path.dirname(art.get("report") or "")
        made = art.get("required_files") or {}
        vals = []
        for rel_name, p in sorted(made.items()):
            if p and os.path.exists(p):
                vals.append(os.path.relpath(p, outdir).replace("\\", "/") if outdir else rel_name)
        return vals
    if any(w in k for w in ("query", "sql", "查询")):
        return {q: {"ok": bool(v.get("ok")), "n_rows": v.get("n_rows", len(v.get("rows") or [])),
                    "file": v.get("file"), "error": v.get("error")}
                for q, v in (info.get("queries") or {}).items()}
    if any(w in k for w in ("clean", "清洗")):
        return art.get("clean_rows")
    if any(w in k for w in ("report", "markdown", "报告", "md")):
        return art.get("report")
    if any(w in k for w in ("chart", "figure", "plot", "visual", "图")):
        return [c["rel"] for c in info["charts"]]
    if any(w in k for w in ("quality", "质量")):
        return art.get("report")
    if any(w in k for w in ("stat", "metric", "result", "table", "group", "compar", "test", "hypoth", "correl",
                            "regress", "ols", "descript", "anova", "统计", "结果", "检验", "比较", "相关", "回归", "描述")):
        return art.get("stats")
    if any(w in k for w in ("log", "日志", "trace")):
        return art.get("run_log")
    if any(w in k for w in ("code", "script", "代码")):
        return "scripts/run_analysis.py"
    if any(w in k for w in ("summary", "conclusion", "结论", "摘要")):
        return info["conclusions"]
    if any(w in k for w in ("uncertain", "不确定", "limit")):
        return info["uncertainty"]
    if any(w in k for w in ("source", "来源", "evidence", "证据")):
        return info["evidence"]
    if any(w in k for w in ("answer", "作答", "qa", "response", "逐题")):
        return [{"question_id": a.get("question_id"), "answer": a.get("answer"), "key_numbers": a.get("key_numbers") or []}
                for a in (info.get("answers") or [])]
    return None


# ------------------------------------------------------------------ v2 追加：契约文件名与名称/别名归一化
def normalize_name(s):
    """列名归一化：小写、去下划线/空格/连字符/括号与单位。"""
    s = str(s or "").lower()
    s = re.sub(r"[\(（\[【].*?[\)）\]】]", "", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff%]+", "", s)
    return s


# 常见中英别名（用于把题目里的中文词对到英文列名）
ALIASES = {
    "抗压强度": ["compressivestrength", "strength", "compressive"],
    "强度": ["strength"],
    "密度": ["density"],
    "花萼长度": ["sepallength", "sepallengthcm"],
    "花萼宽度": ["sepalwidth", "sepalwidthcm"],
    "花瓣长度": ["petallength", "petallengthcm"],
    "花瓣宽度": ["petalwidth", "petalwidthcm"],
    "品种": ["species", "variety", "class"],
    "类别": ["class", "species", "variety", "category", "label"],
    "分组": ["class", "species", "group", "category"],
    "酒精度": ["alcohol"],
    "苹果酸": ["malicacid"],
    "灰分": ["ash"],
    "镁": ["magnesium", "mg"],
    "总酚": ["totalphenols", "phenols"],
    "黄酮": ["flavanoids"],
    "脯氨酸": ["proline"],
    "年龄": ["age"],
    "水": ["water"],
    "水泥": ["cement"],
    "龄期": ["age"],
}


def match_field(term, fields):
    """把题目里的词（中文/英文/带单位）对到列名；返回第一个匹配列或 None。"""
    nt = normalize_name(term)
    if not nt:
        return None
    for f in fields:
        if normalize_name(f) == nt:
            return f
    for f in fields:
        nf = normalize_name(f)
        if nt in nf or nf in nt:
            if len(nf) >= 3 or len(nt) <= 3:
                return f
    keys = [nt] + list(ALIASES.get(str(term).strip(), []))
    for k in keys:
        nk = normalize_name(k)
        if not nk:
            continue
        for f in fields:
            nf = normalize_name(f)
            if nk and (nk == nf or (len(nk) >= 4 and nk in nf)):
                return f
    return None


def copy_required_files(outdir, contract, artifacts, charts_rel):
    """case.output_contract 指定了非默认文件名（如 analysis_report.md / cleaned_data.csv）时，把真实产物复制过去并核存在。"""
    if not isinstance(contract, dict):
        return {}, []
    req = contract.get("required_files") or contract.get("files") or []
    if isinstance(req, str):
        req = [req]
    if not isinstance(req, list):
        return {}, []
    made, missing = {}, []
    src_map = {
        "report": artifacts.get("report"), "stats": artifacts.get("stats"), "clean": artifacts.get("clean_rows"),
        "rules": artifacts.get("rules"), "log": artifacts.get("run_log"), "result": artifacts.get("result_json"),
    }
    default_names = {"report.md", "stats.json", "clean_rows.csv", "rules.json", "run_log.txt", "result.json"}
    for name in req:
        if not isinstance(name, str):
            continue
        base = os.path.basename(name)
        if base in default_names and os.path.exists(os.path.join(outdir, base)):
            made[name] = os.path.join(outdir, base)
            continue
        nb = base.lower()
        src = None
        if any(w in nb for w in ("report", "报告", "summary", "md")):
            src = src_map["report"]
        elif any(w in nb for w in ("clean", "清洗", "tidy")):
            src = src_map["clean"]
        elif any(w in nb for w in ("stat", "metric", "result", "统计", "指标")):
            src = src_map["stats"]
        elif any(w in nb for w in ("rule", "规则")):
            src = src_map["rules"]
        elif any(w in nb for w in ("log", "日志")):
            src = src_map["log"]
        elif any(w in nb for w in ("chart", "figure", "图")):
            src = None
        if src and os.path.exists(src):
            dst = os.path.join(outdir, base)
            if os.path.abspath(src) != os.path.abspath(dst):
                with open(src, "rb") as fi, open(dst, "wb") as fo:
                    fo.write(fi.read())
            made[name] = dst
        else:
            if any(w in nb for w in ("chart", "figure", "图")) and charts_rel:
                dst = os.path.join(outdir, "charts")
                made[name] = dst if os.path.isdir(dst) else None
                if not made[name]:
                    missing.append(name)
            else:
                missing.append(name)
    return made, missing
