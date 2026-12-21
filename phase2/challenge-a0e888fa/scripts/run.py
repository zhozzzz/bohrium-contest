#!/usr/bin/env python3
"""run.py — 零参数一条命令：找数据 → 起草 rules.json（默认规则 + 列启发式）→ clean → verify_clean → result.json。

用法（最简）:
  python scripts/run.py                                 # 自动找 /input 下的 csv/tsv
  python scripts/run.py --input /input --out /app/output --work /app/work
  python scripts/run.py --data raw.csv --rules my_rules.json     # 用自己写好的规则
产物（/app/output）: cleaned.csv、cleaning_log.json、row_changes.csv、dq_report.json/.md、manifest.json、clean_check.json、result.json
自动起草的规则（写 /app/work/rules.json，可改后再跑）:
  * 基础：assets/default_rules.json（缺失记号、未检出记号、哨兵值 -999/-9999/9999/-99、低检出限按缺失）
  * dedup_key：列名像 id/编号/样本/样品/sample 的第一列（没有就不设，仍去全行重复）
  * units：某列同时出现两种以上质量浓度单位（mg/L、μg/L、g/L、ng/mL…）时，取出现最多的为单位 target，并按换算因子建表
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dataio  # noqa: E402
import cleanlib  # noqa: E402

ID_RE = re.compile(r"(^|[_ ])(id|no\.?|编号|序号|样本|样品|sample)", re.I)
CANON = {  # 质量浓度换算到 mg/L 的因子；同一族才建 units 表
    "mg/l": 1.0, "g/l": 1000.0, "μg/l": 1e-3, "ug/l": 1e-3, "µg/l": 1e-3, "mcg/l": 1e-3,
    "ng/ml": 1e-3, "ng/l": 1e-6, "μg/ml": 1.0, "ug/ml": 1.0, "µg/ml": 1.0, "mg/ml": 1000.0, "g/ml": 1e6,
}


def run(cmd):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable] + cmd, capture_output=True, env=env)
    sys.stdout.write((p.stdout or b"").decode("utf-8", "replace"))
    if p.returncode != 0:
        sys.stderr.write((p.stderr or b"").decode("utf-8", "replace")[-2000:])
    return p.returncode


def find(pattern, root):
    if not root or not os.path.isdir(root):
        return None
    hits = sorted(glob.glob(os.path.join(root, pattern)) + glob.glob(os.path.join(root, "*", pattern)) +
                  glob.glob(os.path.join(root, "*", "*", pattern)))
    return hits[0] if hits else None


def draft_rules(data):
    base = json.load(open(os.path.join(HERE, "..", "assets", "default_rules.json"), encoding="utf-8-sig"))
    tab = dataio.load_table(data)
    cols, rows = tab["columns"], tab["rows"]
    notes = []
    for c in cols:
        if ID_RE.search(c) and c not in base["dedup_key"]:
            base["dedup_key"] = [c]
            notes.append("dedup_key=%s" % c)
            break
    for c in cols:
        units = {}
        for r in rows:
            v = r.get(c, "")
            if not str(v).strip():
                continue
            _n, u = cleanlib.parse_number(v)
            if u:
                units[u] = units.get(u, 0) + 1
        if len(units) < 2:
            continue
        if all(u.lower() in CANON for u in units):
            target = max(units, key=lambda u: units[u])
            base["units"][c] = {"target": target,
                                "factors": {u: round(CANON[u.lower()] / CANON[target.lower()], 9) for u in units}}
            notes.append("units[%s]: %s -> %s" % (c, sorted(units), target))
    return base, notes, cols


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--data", default="")
    ap.add_argument("--rules", default="")
    ap.add_argument("--key", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    data = args.data or find("*.csv", args.input) or find("*.tsv", args.input)
    if not data or not os.path.exists(data):
        print("NO_DATA: 没找到数据文件（可传 --data）")
        sys.exit(3)
    case = args.case or (os.path.join(args.input, "case.json") if os.path.exists(os.path.join(args.input, "case.json")) else "")
    os.makedirs(args.work, exist_ok=True)

    rules = args.rules
    if not rules:
        rules = os.path.join(args.work, "rules.json")
        if not os.path.exists(rules):
            base, notes, cols = draft_rules(data)
            json.dump(base, open(rules, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print("draft_rules: cols=%d dedup_key=%s units=%s" % (len(cols), base.get("dedup_key"), list(base.get("units", {}))))
            for n in notes:
                print("  -", n)
            print("  -> 规则写在 %s（可改后再跑同一条命令）" % rules)

    c = run([os.path.join(HERE, "run_all.py"), "--data", data, "--out", args.out, "--work", args.work,
             "--rules", rules] + (["--key", args.key] if args.key else []) + (["--case", case] if case else []))
    print("run: data=%s rules=%s -> %s (rc=%d)" % (os.path.basename(data), os.path.basename(rules), args.out, c))
    sys.exit(c)


if __name__ == "__main__":
    main()
