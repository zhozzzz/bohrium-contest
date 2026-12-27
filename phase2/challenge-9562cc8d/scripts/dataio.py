#!/usr/bin/env python3
"""dataio.py — 读表工具（CSV/TSV/无表头 .data/SQLite），供同目录脚本复用。

关键行为：
  * 无表头 .data/.csv：首行全数值/多数数值时按数据处理，不静默吃掉首行；
    名字优先取 case 的 columns/column_names、同 stem 的 .names，再退化为 col1..colk。
  * SQLite：列出全部表及行数；可执行 case 的 query/sql 或 queries；--table 覆盖。
  * 返回 tables/table_counts/table_columns/table_selection/query/headerless 等元数据。
"""
import csv
import json
import os
import re
import sqlite3


def sniff_delimiter(sample):
    for d in (",", "\t", ";", "|"):
        if sample.count(d) > 0:
            try:
                return csv.Sniffer().sniff(sample, delimiters=d).delimiter
            except Exception:  # noqa: BLE001
                continue
    return ","


def is_number(v):
    if v is None:
        return False
    s = str(v).strip().replace(",", "")
    if s == "" or s.lower() in ("na", "n/a", "nan", "null", "none", "-", "?"):
        return False
    try:
        float(s)
        return True
    except Exception:  # noqa: BLE001
        return False


def _case_dict(case):
    if isinstance(case, dict):
        return case
    if isinstance(case, str) and os.path.exists(case):
        try:
            return json.load(open(case, encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _case_columns(case):
    c = _case_dict(case)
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
            # QQ 风格的 {col: {type: ...}}，保序
            return list(v.keys()) if all(isinstance(x, str) for x in v.keys()) else []
    return []


def parse_names_file(path):
    """从 UCI .names / 字典文本中抽取列名（支持 '1. name' / '1) name'）。"""
    if not path or not os.path.exists(path):
        return []
    names = []
    lines = open(path, encoding="utf-8-sig", errors="replace").read().splitlines()
    # 优先取缩进的编号属性行（UCI .names 的 Attribute Information 段）；
    # 避免把 "1. Title of Database"、"2. Sources" 等章节编号当列名。
    indented = [ln for ln in lines if re.match(r"^\s+\d+\s*[.)]", ln)]
    source = indented if indented else lines
    for line in source:
        m = re.match(r"^\s*\d+\s*[.)]\s*(.+?)\s*$", line)
        if not m:
            continue
        name = m.group(1).strip().strip('"\'')
        if name.lower().startswith(("title of database", "sources", "past usage", "relevant information",
                                     "number of instances", "number of attributes", "for each attribute",
                                     "missing attribute values", "class distribution")):
            continue
        # 只保留像属性名的行，跳过过长的说明句
        if len(name) > 90 or name.endswith(":"):
            continue
        if name.lower().startswith("class"):
            name = "class"
        if name:
            names.append(name)
    # 去重保序（有的 .names 会在说明里重复）
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def _sidecar_candidates(path, case):
    c = _case_dict(case)
    out = []
    for key in ("names_file", "dictionary_file", "readme_file"):
        v = c.get(key)
        if v:
            out.append(v if os.path.isabs(v) else os.path.join(os.path.dirname(path), v))
    stem = os.path.splitext(path)[0]
    out += [stem + ".names", stem + ".names.txt", stem + ".dictionary", stem + ".README"]
    return [p for p in out if os.path.exists(p)]


def _headerless_names(path, ncols, case, first_row):
    """无表头时的列名：case columns > .names > colN。"""
    cols = _case_columns(case)
    if len(cols) == ncols:
        return cols, "case.columns"
    if len(cols) > ncols:
        return cols[:ncols], "case.columns(truncated)"
    for np in _sidecar_candidates(path, case):
        names = parse_names_file(np)
        if len(names) == ncols:
            return names, "sidecar:" + os.path.basename(np)
        if len(names) == ncols - 1 and all(is_number(x) for x in first_row[:1]) and len({str(x) for x in first_row[:1]}) <= 5:
            # UCI Wine：.names 列 13 个化学属性，.data 首列是 class
            return ["class"] + names, "sidecar:" + os.path.basename(np) + "+class"
    return ["col%d" % (i + 1) for i in range(ncols)], "generated:colN"


def _read_delimited(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        sample = f.read(16384)
        f.seek(0)
        delim = sniff_delimiter(sample)
        rows = [r for r in csv.reader(f, delimiter=delim)]
    rows = [r for r in rows if any(str(x).strip() != "" for x in r)]
    return rows, delim


def load_table(path, table=None, case=None, query=None, names_file=None):
    """统一读表入口。返回兼容旧字段的 dict，并附来源/选择元数据。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".db", ".sqlite", ".sqlite3"):
        con = sqlite3.connect(path)
        tabs = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")]
        table_counts, table_columns = {}, {}
        for t in tabs:
            try:
                table_counts[t] = con.execute('select count(*) from "%s"' % t.replace('"', '""')).fetchone()[0]
                table_columns[t] = [d[1] for d in con.execute('pragma table_info("%s")' % t.replace('"', '""')).fetchall()]
            except Exception:  # noqa: BLE001
                table_counts[t] = None
                table_columns[t] = []
        c = _case_dict(case)
        q = query
        if not q:
            for key in ("query", "sql", "primary_query"):
                if isinstance(c.get(key), str) and c.get(key).strip():
                    q = c.get(key)
                    break
        if not q:
            qs = c.get("queries")
            if isinstance(qs, dict) and qs:
                q = next(iter(qs.values()))
            elif isinstance(qs, list) and qs:
                first = qs[0]
                q = first.get("sql") or first.get("query") if isinstance(first, dict) else str(first)
        if q:
            cur = con.execute(q)
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, list(r))) for r in cur.fetchall()]
            con.close()
            return {"columns": cols, "rows": rows, "tables": tabs, "table": None,
                    "path": path, "query": q, "table_counts": table_counts,
                    "table_columns": table_columns,
                    "table_selection": "case/--query",
                    "headerless": False, "header_source": "query"}
        t = table or c.get("table") or c.get("table_name")
        reason = "--table/case.table"
        if not t:
            if tabs:
                t = max(tabs, key=lambda x: (table_counts.get(x) or 0))
                reason = "largest table (case/--table absent)"
            else:
                con.close()
                raise ValueError("sqlite: no tables in %s" % path)
        cur = con.execute('select * from "%s"' % str(t).replace('"', '""'))
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, list(r))) for r in cur.fetchall()]
        con.close()
        return {"columns": cols, "rows": rows, "tables": tabs, "table": t,
                "path": path, "table_counts": table_counts, "table_columns": table_columns,
                "table_selection": reason, "headerless": False, "header_source": "sqlite"}

    rows, delim = _read_delimited(path)
    if not rows:
        return {"columns": [], "rows": [], "tables": [], "table": None, "path": path,
                "headerless": False, "header_source": "empty", "delimiter": delim}
    c = _case_dict(case)
    ncols = max(len(r) for r in rows if r)
    first = list(rows[0]) + [""] * (ncols - len(rows[0]))
    numeric = sum(1 for x in first if is_number(x))
    nonempty = sum(1 for x in first if str(x).strip() != "")
    header = None
    if isinstance(c.get("header"), bool):
        header = c["header"]
    elif isinstance(c.get("has_header"), bool):
        header = c["has_header"]
    if header is None:
        # 首行多列为数值 → 无表头；全非数值 → 有表头；混合但多数数值（如 Iris 末列 string）→ 无表头
        header = numeric < max(1, int(0.5 * nonempty))
    if header:
        columns = [str(x).strip() or "col%d" % (i + 1) for i, x in enumerate(first)]
        data_rows = rows[1:]
        headerless = False
        source = "header"
    else:
        columns, source = _headerless_names(path, ncols, case, first)
        data_rows = rows
        headerless = True
    # session names_file override for headerless
    if headerless and names_file:
        names = parse_names_file(names_file)
        if len(names) == ncols:
            columns, source = names, "names_file:" + os.path.basename(names_file)
    out_rows = []
    for r in data_rows:
        r = list(r) + [""] * (ncols - len(r))
        out_rows.append(dict(zip(columns, r[:ncols])))
    return {"columns": columns, "rows": out_rows, "tables": [], "table": None, "path": path,
            "headerless": headerless, "header_source": source, "delimiter": delim,
            "headers": first if header else []}


def to_float(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    # trailing percent is part of the display unit; numeric value stays 85.2 for "85.2%"
    if s.endswith("%") or s.endswith("％"):
        s = s[:-1].strip()
    if s == "" or s.lower() in ("na", "n/a", "nan", "null", "none", "-", "?"):
        return None
    try:
        return float(s)
    except Exception:  # noqa: BLE001
        return None


def is_missing(v):
    if v is None:
        return True
    return str(v).strip().lower() in ("", "na", "n/a", "nan", "null", "none", "-", "—", "–", "?")
