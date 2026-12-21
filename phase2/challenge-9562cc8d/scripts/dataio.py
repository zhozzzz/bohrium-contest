#!/usr/bin/env python3
"""dataio.py — 读表工具（CSV/TSV/SQLite），给同目录脚本复用。

支持：
  * .csv/.tsv/.txt：自动嗅探分隔符（, ; tab |），utf-8-sig 读入（容忍 BOM）
  * .db/.sqlite/.sqlite3：列出所有表，默认取第一张（或 --table 指定）
返回 {"columns": [...], "rows": [{col: val}], "tables": [...], "table": name|None, "path": ...}
"""
import csv
import os
import sqlite3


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
        return {"columns": cols, "rows": rows, "tables": tabs, "table": t, "path": path}
    with open(path, newline="", encoding="utf-8-sig") as f:
        sample = f.read(8192)
        f.seek(0)
        delim = sniff_delimiter(sample) if sample.count(",") == 0 and ("\t" in sample or ";" in sample or "|" in sample) else ","
        rd = csv.DictReader(f, delimiter=delim)
        rows = [dict(r) for r in rd]
        cols = rd.fieldnames or []
    return {"columns": cols, "rows": rows, "tables": [], "table": None, "path": path}


def to_float(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    if s == "" or s.lower() in ("na", "n/a", "nan", "null", "none", "-"):
        return None
    try:
        return float(s)
    except Exception:  # noqa: BLE001
        return None


def is_missing(v):
    if v is None:
        return True
    return str(v).strip().lower() in ("", "na", "n/a", "nan", "null", "none", "-")
