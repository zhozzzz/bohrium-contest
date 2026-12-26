#!/usr/bin/env python3
"""check_output.py — 产物自查：数字同源、契约字段、图表与产物完整。

用法：python scripts/check_output.py --out /app/output [--input /input]
退出码 0=全部通过；1=有 FAIL（逐条打印），并把结果写 <out>/check_report.json。
"""
import argparse
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analysis_kit as K  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    out = args.out
    issues, notes = [], []

    def fail(msg):
        issues.append(msg)

    p_res = os.path.join(out, "result.json")
    if not os.path.exists(p_res):
        fail("缺 result.json")
        print("CHECK FAIL: 缺 result.json")
        return 1
    res = json.load(open(p_res, encoding="utf-8"))
    for k in ("case_id", "status", "artifacts", "uncertainty", "summary"):
        if k not in res:
            fail("result.json 缺字段 %s" % k)
    if res.get("status") not in ("success", "partial"):
        fail("status 非法：%s" % res.get("status"))

    partial = res.get("status") == "partial"
    art = res.get("artifacts") or {}
    for k in ("report", "stats", "clean_rows", "rules", "run_log"):
        p = art.get(k)
        if not p or not os.path.exists(p) or os.path.getsize(p) == 0:
            if partial:
                notes.append("partial：缺产物 %s（已在 uncertainty 说明）" % k)
            else:
                fail("产物缺失或为空：%s -> %s" % (k, p))
    rep = open(art["report"], encoding="utf-8").read() if art.get("report") and os.path.exists(art["report"]) else ""
    rep = rep or (open(os.path.join(out, "report.md"), encoding="utf-8").read() if os.path.exists(os.path.join(out, "report.md")) else "")
    for sec in ("## 1. 摘要", "## 2. 数据与字段", "## 3. 清洗规则与影响", "## 4. 统计分析", "## 5. 图表", "## 6. 局限与不确定性", "## 7. 复现"):
        if sec not in rep:
            fail("report.md 缺章节 %s" % sec)
    st = json.load(open(art["stats"], encoding="utf-8")) if art.get("stats") and os.path.exists(art["stats"]) else {}
    stats = (st or {}).get("stats") or {}

    # 数字同源：报告里必须能找到 stats 里的关键数字（同一格式化函数）
    nums = []
    nums.append(("原始行数", res.get("rows_raw"), str(res.get("rows_raw"))))
    nums.append(("原始列数", res.get("cols_raw"), str(res.get("cols_raw"))))
    nums.append(("清洗后行数", res.get("rows_clean"), str(res.get("rows_clean"))))
    cors = stats.get("correlations") or []
    if cors:
        nums.append(("最强相关 r", cors[0]["pearson"], K.fmt(cors[0]["pearson"])))
        nums.append(("最强相关 p", cors[0]["pearson_p"], K.fmt(cors[0]["pearson_p"])))
    grs = stats.get("groups") or []
    if grs:
        nums.append(("最小分组 p", grs[0]["anova_p"], K.fmt(grs[0]["anova_p"])))
    reg = stats.get("regression") or {}
    if reg.get("r2") is not None:
        nums.append(("回归 R²", reg["r2"], K.fmt(reg["r2"])))
        nums.append(("回归 adj R²", reg.get("adj_r2"), K.fmt(reg.get("adj_r2"))))
    checked = 0
    for name, val, tok in nums:
        if val is None:
            continue
        checked += 1
        if tok not in rep and ("%g" % val if isinstance(val, (int, float)) else str(val)) not in rep:
            fail("报告里找不到 %s = %s（数字不同源？）" % (name, tok))
    notes.append("数字同源核对 %d 项" % checked)

    # 清洗后数据行数一致
    try:
        if not (art.get("clean_rows") and os.path.exists(art["clean_rows"])):
            raise FileNotFoundError("clean_rows 缺省")
        rows = list(csv.reader(open(art["clean_rows"], encoding="utf-8")))
        if len(rows) - 1 != res.get("rows_clean"):
            fail("clean_rows.csv 行数 %d ≠ result.rows_clean %s" % (len(rows) - 1, res.get("rows_clean")))
        if rows[0] != st.get("profile_clean", {}).get("columns", {}) and False:
            pass
    except Exception as e:  # noqa: BLE001
        if partial:
            notes.append("partial：clean_rows 不可用（%s）" % e)
        else:
            fail("clean_rows.csv 读不了：%s" % e)

    # 图表
    # v4：代码快照与 reproduce（存在时必须真实）
    if art.get("code_dir"):
        if not os.path.isdir(art["code_dir"]):
            fail("artifacts.code_dir 不存在：%s" % art["code_dir"])
        for fn in ("run_analysis.py", "analysis_kit.py"):
            if not os.path.exists(os.path.join(art["code_dir"], fn)):
                fail("代码快照缺 %s（应复制到 output/code/）" % fn)
        for x in art.get("code_files") or []:
            if not os.path.exists(x):
                fail("artifacts.code_files 里的文件不存在：%s" % x)
    if not res.get("reproduce"):
        notes.append("result.json 未带 reproduce（可复跑命令/Python 版本）；v4 包应写入")
    for c in res.get("charts") or []:
        p = c.get("file")
        if not p or not os.path.exists(p) or os.path.getsize(p) < 200:
            fail("图表缺失或过小：%s" % p)
            continue
        svg = open(p, encoding="utf-8", errors="replace").read()
        if "<image" in svg or "base64" in svg:
            fail("图表 %s 含位图" % p)
        if "<text" not in svg:
            fail("图表 %s 没有 <text>（文字不可编辑）" % p)
    if not (res.get("charts") or []):
        notes.append("没有图表（可能 --no-charts 或无数值列）")

    # case/output_contract
    case = {}
    for c in (os.path.join(args.input, "case.json"), "/input/case.json"):
        if os.path.exists(c):
            try:
                case = json.load(open(c, encoding="utf-8-sig"))
                break
            except Exception:  # noqa: BLE001
                pass
    if case.get("case_id") and res.get("case_id") != case.get("case_id"):
        fail("case_id 不一致：result=%s case=%s" % (res.get("case_id"), case.get("case_id")))
    contract = case.get("output_contract")
    keys = list(contract.keys()) if isinstance(contract, dict) else (list(contract) if isinstance(contract, list) else [])
    for k in keys:
        kk = k if isinstance(k, str) else str(k)
        if kk not in res:
            fail("result.json 缺 output_contract 字段 %s" % kk)
            continue
        v = res.get(kk)
        if isinstance(v, str) and any(w in v for w in ("见 report", "见report", "说明", "路径字符串", "TODO", "见 stats")):
            fail("契约字段 %s 的值像说明文字而不是真实产物/数值：%r" % (kk, v[:60]))
    # v3.2：case.json 有 output_contract 时，result.json 顶层必须原样保留该对象（字典/列表完全相等）
    if contract and "output_contract" in case:
        if res.get("output_contract") != contract:
            fail("result.json 顶层 output_contract 与 case.json 原对象不一致（应原样保留，不做映射/改写）")

    # v2：逐题作答与报告逐题章（硬检查）
    answers = res.get("answers") or []
    _qs0 = res.get("questions") or []
    if not answers:
        # v3.3：有 questions 且有统计数据产物（数据可分析）→ 未作答硬 FAIL（第 6 步闸门）；无数据/空表边界仍按原 partial 放行
        if _qs0 and art.get("stats") and os.path.exists(art.get("stats")):
            fail("有 questions 但 answers 为空：请先写 answers.json 并用 --answers 重跑")
        elif partial:
            notes.append("partial：无逐题作答 answers（已在 uncertainty 说明）")
        else:
            fail("result.json.answers 为空：需先用 /app/work/answers.json 写逐题作答并用 --answers 重跑")
    else:
        seen = set()
        for i, a in enumerate(answers):
            qid = str(a.get("question_id") or "")
            if not qid:
                fail("answers[%d] 缺 question_id" % i)
            seen.add(qid)
            if not str(a.get("answer") or "").strip():
                fail("answers[%s] 的 answer 为空" % (qid or i))
            if not a.get("sources"):
                notes.append("answers[%s] 未写 sources（来源定位）" % (qid or i))
        qs = res.get("questions") or []
        if qs and len(entries_missing := [q for q in qs if not any(q[:12] in str(a.get("question") or "") or str(a.get("question") or "")[:12] in q for a in answers)]) > len(qs) // 2:
            notes.append("有 %d/%d 个题目问题在 answers 里找不到对应（请核对 question_id）" % (len(entries_missing), len(qs)))
        if "## 逐题结论与依据" not in rep:
            fail("report.md 缺「## 逐题结论与依据」章节")
        else:
            for a in answers:
                qid = str(a.get("question_id") or "")
                if qid and ("### %s｜" % qid) not in rep:
                    fail("report.md 逐题章缺 %s 的条目" % qid)
        notes.append("逐题作答 %d 条，question_id：%s" % (len(answers), ", ".join(sorted(seen))[:120]))

    # v2：契约指定文件名必须真实存在
    if isinstance(contract, dict):
        req = contract.get("required_files") or contract.get("files") or []
        if isinstance(req, str):
            req = [req]
        made = (art.get("required_files") or {})
        for name in (req if isinstance(req, list) else []):
            if not isinstance(name, str):
                continue
            p = made.get(name) or os.path.join(out, os.path.basename(name))
            if not (p and os.path.exists(p)) and name not in ('report.md', 'stats.json', 'clean_rows.csv', 'rules.json', 'run_log.txt'):
                if partial:
                    notes.append("partial：契约文件 %s 未产出" % name)
                else:
                    fail("output_contract 指定文件 %s 不存在" % name)

    # v2：SQL 查询结果文件存在（若有查询）
    qres = res.get("queries") or {}
    for qid, qv in qres.items():
        if isinstance(qv, dict) and qv.get("ok") and qv.get("file"):
            if not os.path.exists(qv["file"]):
                fail("查询 %s 的结果文件不存在：%s" % (qid, qv["file"]))
    has_sens = "### 4.5 统计假设检查与缺失填补敏感性" in rep
    if not has_sens:
        fail("report.md 缺「### 4.5 统计假设检查与缺失填补敏感性」小节")
    if stats.get("groups"):
        g0 = stats["groups"][0]
        if g0.get("anova_p_holm") is not None and ("Holm" not in rep or K.fmt(g0["anova_p_holm"]) not in rep):
            fail("报告里找不到 Holm 校正 p（%s）" % K.fmt(g0["anova_p_holm"]))

    out_obj = {"ok": not issues, "issues": issues, "notes": notes, "checked_numbers": checked,
               "contract_keys": keys, "n_artifacts": len(art)}
    json.dump(out_obj, open(os.path.join(out, "check_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not args.quiet:
        for n in notes:
            print("  · " + n)
        for m in issues:
            print("  ✗ " + m)
        tag = "PASS" if not issues and not partial else ("PARTIAL" if not issues else "FAIL")
        print("CHECK %s（%d 项问题）-> %s" % (tag, len(issues), os.path.join(out, "check_report.json")))
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
