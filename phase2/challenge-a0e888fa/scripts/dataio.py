#!/usr/bin/env python3
"""dataio.py — 读表工具（CSV/TSV/SQLite），给同目录脚本复用。

* .csv/.tsv/.txt：自动嗅探分隔符（, ; tab |），编码按 utf-8-sig → gbk → latin-1 回退
* .db/.sqlite/.sqlite3：列出所有表，默认取第一张（或 table 指定）
返回 {"columns": [...], "rows": [{col: val}], "tables": [...], "table": name|None, "path":..., "encoding":...}
"""
import csv
import io
import os
import sqlite3

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "--", "未检测", "nd", "missing", "unknown"}


def read_text(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace"), "latin-1"


def sniff_delimiter(sample):
    for d in (",", "\t", ";", "|"):
        if sample.count(d) > 0:
            try:
                return csv.Sniffer().sniff(sample, delimiters=d).delimiter
            except Exception:  # noqa: BLE001
                continue
    return ","


def load_table(path, table=None):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".db", ".sqlite", ".sqlite3"):
        con = sqlite3.connect(path)
        tabs = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        t = table or (tabs[0] if tabs else None)
        if t is None:
            con.close()
            raise ValueError("sqlite: no tables in %s" % path)
        cur = con.execute('select * from "%s"' % t.replace('"', '""'))
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, list(r))) for r in cur.fetchall()]
        con.close()
        return {"columns": cols, "rows": rows, "tables": tabs, "table": t, "path": path, "encoding": "sqlite"}
    txt, enc = read_text(path)
    sample = txt[:8192]
    delim = sniff_delimiter(sample) if (sample.count(",") == 0 and ("\t" in sample or ";" in sample or "|" in sample)) else ","
    rd = csv.DictReader(io.StringIO(txt), delimiter=delim)
    rows = [dict(r) for r in rd]
    cols = rd.fieldnames or []
    return {"columns": cols, "rows": rows, "tables": [], "table": None, "path": path, "encoding": enc}


def to_float(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    if s == "" or s.lower() in MISSING_TOKENS:
        return None
    try:
        return float(s)
    except Exception:  # noqa: BLE001
        return None


def is_missing(v):
    if v is None:
        return True
    return str(v).strip().lower() in MISSING_TOKENS
