#!/usr/bin/env python3
"""run.py — v3 一条命令（revision2 安全版）。

Step 0: 读 case.json / task.md / 数据字典 / cleaning workorder / 分指标 unit-QC；
        按 materials / workorder / 字典字段匹配选目标表；绝不静默拿第一个 CSV。
再:     只把有来源的规则写进 rules.json（默认关闭 IQR/自动去重/填补）→
        clean.py → verify_clean.py → run_all.py 写真实的 result.json。

用法（最简）:
  python scripts/run.py
  python scripts/run.py --input /input --out /app/output --work /app/work
  python scripts/run.py --data raw.csv --rules my_rules.json

退出码: 0 success；3 找不到可用数据表/输入缺失；6 partial（结果已落盘）。
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import case_rules  # noqa: E402
import dataio  # noqa: E402


def _read_json(path):
    try:
        return json.loads(dataio.read_text(path)[0].lstrip("\ufeff"))
    except Exception:  # noqa: BLE001
        return {}


def _write_skeleton(out_dir, preflight, case, rules_path=None, stage="preflight"):
    os.makedirs(out_dir, exist_ok=True)
    case_id = preflight.get("case_id")
    if case_id is None and isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id")
    sources = dict(preflight.get("sources") or {})
    if rules_path and os.path.isfile(rules_path):
        sources["rules"] = {"path": os.path.abspath(rules_path),
                            "sha256": case_rules._sha256_file(rules_path)}
    skeleton = {
        "case_id": case_id,
        "status": "partial",
        "stage": stage,
        "selected_table": preflight.get("selected_table"),
        "artifacts": {},
        "uncertainty": preflight.get("uncertainty") or [],
        "sources": sources,
        "output_contract": (case or {}).get("output_contract") if isinstance(case, dict) else None,
        "change_log": ["skeleton written by run.py v3 (partial; safe fallback)"],
    }
    tmp = os.path.join(out_dir, "result.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(skeleton, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(out_dir, "result.json"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--data", default="")
    ap.add_argument("--rules", default="")
    ap.add_argument("--key", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--task", default="")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    input_dir = os.path.abspath(args.input)
    case_path = args.case or (os.path.join(input_dir, "case.json") if os.path.isfile(os.path.join(input_dir, "case.json")) else None)
    task_path = args.task or (os.path.join(input_dir, "task.md") if os.path.isfile(os.path.join(input_dir, "task.md")) else None)

    try:
        pre = case_rules.build(input_dir, case_path=case_path, task_path=task_path,
                               explicit_rules_path=args.rules or None)
    except Exception as e:  # noqa: BLE001
        pre = {"rules": {}, "selected_table": None,
               "preflight": {"case_id": None, "selected_table": None,
                             "uncertainty": [{"category": "run_failed", "detail": "preflight failed: %s" % e}],
                             "force_partial": True,
                             "sources": {}},
               "force_partial": True}
    case = _read_json(case_path) if case_path and os.path.isfile(case_path) else {}
    preflight = pre.get("preflight") or {}
    selected = os.path.abspath(args.data) if args.data else pre.get("selected_table")

    if args.data:
        selected = os.path.abspath(args.data)
        if not os.path.exists(selected):
            preflight.setdefault("selection", {})["method"] = "cli --data (manual override)"
            preflight.setdefault("uncertainty", []).append(
                {"category": "material_missing", "detail": "cli --data 不存在: %s" % selected})
            preflight["force_partial"] = True
        elif pre.get("selected_table") and os.path.abspath(pre.get("selected_table")) == selected:
            preflight.setdefault("selection", {})["method"] = "cli --data (matches preflight selection)"
        else:
            preflight.setdefault("selection", {})["method"] = "cli --data (manual override)"
            preflight.setdefault("uncertainty", []).append(
                {"category": "cannot_judge", "detail": "目标表由 cli --data 手动指定，未使用自动选表结果。"})
            preflight["force_partial"] = True
    if not selected or not os.path.exists(selected):
        preflight.setdefault("uncertainty", []).append(
            {"category": "material_missing", "detail": "未找到可用的目标数据表；不外推、不拿字典表硬洗。"})
        preflight["force_partial"] = True
        preflight["selected_table"] = None
        _write_skeleton(args.out, preflight, case, stage="no_data_table")
        json.dump(preflight, open(os.path.join(args.work, "preflight.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("NO_DATA_TABLE: 未找到可用数据表（候选见 preflight.json）；已写 partial 骨架。")
        sys.exit(3)

    preflight["selected_table"] = selected
    # 规则：显式 --rules > 复用 work/rules.json > preflight 自动起草
    rules_path = args.rules
    if not rules_path:
        rules_path = os.path.join(args.work, "rules.json")
        if not os.path.exists(rules_path):
            with open(rules_path, "w", encoding="utf-8") as f:
                json.dump(pre.get("rules") or {}, f, ensure_ascii=False, indent=1)
            print("rules: 由 case/字典/workorder 起草 -> %s" % rules_path)
            print("       dedup_enabled=%s dedup_key=%s outlier_iqr_k=%s impute=%s" % (
                (pre.get("rules") or {}).get("dedup_enabled"),
                (pre.get("rules") or {}).get("dedup_key"),
                (pre.get("rules") or {}).get("outlier_iqr_k"),
                (pre.get("rules") or {}).get("impute_policy")))
        else:
            print("rules: 复用 %s（已存在；如要按新 case 重起草请删除它）" % rules_path)
    if args.key:
        # --key 是显式用户命令；写进本次使用的 rules 副本，避免改 --rules 原文件
        with open(rules_path, encoding="utf-8-sig") as f:
            rr = json.load(f)
        rr["dedup_key"] = [x.strip() for x in args.key.split(",") if x.strip()]
        rr["dedup_enabled"] = True
        rr.setdefault("rule_sources", {})["dedup"] = "cli --key (manual override)"
        key_rules = os.path.join(args.work, "rules_with_key.json")
        with open(key_rules, "w", encoding="utf-8") as f:
            json.dump(rr, f, ensure_ascii=False, indent=1)
        rules_path = key_rules

    # 安全骨架：clean/run_all 异常时至少这个 partial result 在
    _write_skeleton(args.out, preflight, case, rules_path=rules_path, stage="preflight")
    json.dump(preflight, open(os.path.join(args.work, "preflight.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    cmd = [os.path.join(HERE, "run_all.py"), "--data", selected, "--out", args.out,
           "--work", args.work, "--rules", rules_path]
    if args.key:
        cmd += ["--key", args.key]
    if case_path and os.path.isfile(case_path):
        cmd += ["--case", case_path]
    cmd += ["--preflight", os.path.join(args.work, "preflight.json")]
    print("run: data=%s rules=%s method=%s" % (os.path.basename(selected), os.path.basename(rules_path),
                                               (preflight.get("selection") or {}).get("method")))
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable] + cmd, env=env)
    if p.returncode != 0:
        # 若 run_all 已写更完整 partial result，保留它；否则骨架仍在
        if not os.path.exists(os.path.join(args.out, "result.json")):
            _write_skeleton(args.out, preflight, case, rules_path=rules_path, stage="run_failed")
        print("run: partial/failed rc=%d；result 已落盘（status 见 result.json）。" % p.returncode)
    sys.exit(p.returncode)


if __name__ == "__main__":
    main()
