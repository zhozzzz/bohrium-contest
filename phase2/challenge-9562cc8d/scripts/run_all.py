#!/usr/bin/env python3
"""run_all.py — 读 /input 自动发现数据/问题，跑：体检→选图→出图→复核→result/report。

用法:
  python scripts/run_all.py --input /input --out /app/output --work /app/work
  # 显式覆盖仍支持：--data --x --y --hue --table --case --question
"""
import argparse
import csv
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import input_resolver  # noqa: E402
import dataio  # noqa: E402


def run(cmd):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run([sys.executable] + cmd, capture_output=True, env=env)
    out = (p.stdout or b"").decode("utf-8", "replace")
    err = (p.stderr or b"").decode("utf-8", "replace")
    sys.stdout.write(out)
    if p.returncode != 0:
        sys.stderr.write(err[-3000:])
    return p.returncode, out, err


def _p(p):
    if p is None:
        return "NA"
    return ("%.2e" % p) if p < 0.001 else ("%.3f" % p)


def _answers(plan, meta):
    out = []
    for pm, p in zip(meta.get("panels") or [], plan.get("panels") or []):
        q = p.get("question") or p.get("title") or ""
        st = pm.get("stats") or {}
        corr = pm.get("correlation") or {}
        a = {"question_id": p.get("question_id") or pm.get("panel_id"),
             "panel": pm.get("panel_id"), "question": q, "chart": p.get("chart"),
             "source": "figure_meta.json.panels[%s]" % pm.get("panel_id")}
        if p.get("chart") in ("bar", "barh", "grouped_bar"):
            if st.get("p") is not None:
                a["answer"] = "%s：%s，p=%s；%s" % (
                    q, st.get("method"), _p(st.get("p")), "显著" if st.get("p") < 0.05 else "不显著")
                a["method"] = st.get("method")
                a["p"] = st.get("p")
                if st.get("posthoc"):
                    a["posthoc"] = st.get("posthoc")
                a["groups"] = st.get("groups")
            else:
                a["answer"] = "%s：%s" % (q, st.get("reason", "未做/无法做检验"))
                a["uncertainty"] = st.get("reason")
        elif p.get("chart") == "scatter":
            a["answer"] = "%s：Pearson r=%s（p=%s，n=%d）；Spearman ρ=%s" % (
                q, ("%.3f" % corr.get("pearson_r")) if corr.get("pearson_r") is not None else "NA",
                _p(corr.get("pearson_p")), corr.get("n") or 0,
                ("%.3f" % corr.get("spearman_rho")) if corr.get("spearman_rho") is not None else "NA")
            a["correlation"] = corr
        elif p.get("chart") == "line":
            a["answer"] = "%s：折线图显示各 x 的均值 ± SD（n 见点旁）；未做推断统计。" % q
        else:
            a["answer"] = "%s：直方图显示分布与样本量；未做推断统计。" % q
        out.append(a)
    return out


def _report(case, plan, meta, answers, check, cap, profile_data=None, clean_n=None):
    lines = ["# 科研数据可视化报告（本地运行）", ""]
    lines.append("- case_id: %s" % (case.get("case_id") or case.get("id") or plan.get("case_id")))
    lines.append("- 数据: %s%s" % (plan.get("data_file") or plan.get("dataset"), (" / table " + str(plan.get("table"))) if plan.get("table") else ""))
    lines.append("- 面板数: %d" % len(plan.get("panels") or []))
    lines.append("- 自检: %s" % ("PASS" if check.get("ok") else "FAIL"))
    lines.append("")
    lines.append("## 逐题结论与依据")
    lines.append("")
    for a in answers:
        lines.append("### %s（面板 %s）" % (a.get("question_id"), a.get("panel")))
        lines.append("")
        lines.append(a.get("answer", ""))
        lines.append("")
        lines.append("- 来源: `%s`" % a.get("source"))
        if a.get("method"):
            lines.append("- 检验方法: %s" % a.get("method"))
        if a.get("p") is not None:
            lines.append("- p 值: %s" % _p(a.get("p")))
        lines.append("")
    lines.append("## 图注")
    lines.append("")
    lines.append("```text")
    lines.append(cap.strip())
    lines.append("```")
    lines.append("")
    lines.append("## 方法与异常说明")
    lines.append("")
    if isinstance(profile_data, dict):
        for prof in profile_data.get("profiles", []):
            conv = ["%s=%d" % (c["name"], c.get("numeric_converted", 0))
                    for c in prof.get("columns", []) if c.get("dtype") == "numeric"]
            miss_cols = ["%s(%d)" % (c["name"], c.get("missing", 0))
                         for c in prof.get("columns", []) if c.get("missing")]
            lines.append("- **数据体检**: %s 行=%d，重复行=%d（保留未自动去重）；数值转换: %s；缺失: %s。" % (
                os.path.basename(prof.get("path", "")), prof.get("n_rows", 0), prof.get("duplicate_rows", 0),
                "、".join(conv) if conv else "无", "、".join(miss_cols) if miss_cols else "无"))
    if clean_n is not None:
        lines.append("- **作图用干净表**: `clean_rows.csv` 保留 %d 行（重复行按原数据保留；仅去掉所有作图列含缺失的行；缺失/重复口径见 profile.json）。" % clean_n)
    lines.append("")
    anomalies = []
    if isinstance(profile_data, dict):
        for prof in profile_data.get("profiles", []):
            anomalies += prof.get("anomalies", [])
    if anomalies:
        for a in anomalies:
            lines.append("- **物理异常**: %s 有 %s 个负值（min=%s），已保留原值、未删除/未改值；%s。" % (
                a.get("column"), a.get("count"), a.get("min"), a.get("note", "")))
    else:
        lines.append("- 未检测到物理异常；缺失/重复见 `profile.json`（保留原值，不擅自删改）。")
    lines.append("- 数据来源与列选择见 `profile.json` / `data_dictionary.md` / `chart_plan.json`。")
    lines.append("- 误差线为 SD；显著性：* p<0.05, ** p<0.01, *** p<0.001, ns；两两比较用 Holm 校正。")
    lines.append("- 图件 300 dpi PNG + 矢量 PDF；Okabe-Ito 色盲友好；面板编号 A/B/C。")
    lines.append("- 数值回算见 `figure_meta.json` 与 `figure_check.json`。")
    lines.append("")
    lines.append("## 自查")
    lines.append("")
    lines.append("- figure_check.json: %s" % ("PASS" if check.get("ok") else "FAIL"))
    for w in check.get("warnings", [])[:20]:
        lines.append("- warning: %s" % w)
    lines.append("")
    return "\n".join(lines) + "\n"


def _planned_paths(args, plan_path=None):
    out, work, stem = args.out, args.work, args.stem
    return {"figure_png": os.path.join(out, stem + ".png"),
            "figure_pdf": os.path.join(out, stem + ".pdf"),
            "caption": os.path.join(out, "figure_caption.txt"),
            "meta": os.path.join(out, "figure_meta.json"),
            "figure_check": os.path.join(out, "figure_check.json"),
            "report": os.path.join(out, "report.md"),
            "result": os.path.join(out, "result.json"),
            "profile": os.path.join(work, "profile.json"),
            "data_dictionary": os.path.join(work, "data_dictionary.md"),
            "chart_plan": plan_path or os.path.join(work, "chart_plan.json"),
            "clean_rows": os.path.join(out, "clean_rows.csv")}


def _contract(res, case, paths, answers, allow_future=False):
    oc = case.get("output_contract")
    notes = []
    def pv(p):
        return p if (allow_future or os.path.exists(p)) else None
    figs = [p for p in (paths["figure_png"], paths["figure_pdf"]) if allow_future or os.path.exists(p)]
    mapping = {
        "figure": pv(paths["figure_png"]), "figure_png": pv(paths["figure_png"]),
        "png": pv(paths["figure_png"]), "image": pv(paths["figure_png"]),
        "chart": pv(paths["figure_png"]), "figures": figs,
        "figure_pdf": pv(paths["figure_pdf"]), "pdf": pv(paths["figure_pdf"]),
        "caption": pv(paths["caption"]), "figure_caption": pv(paths["caption"]),
        "meta": pv(paths["meta"]), "figure_meta": pv(paths["meta"]),
        "figure_check": pv(paths["figure_check"]), "check": pv(paths["figure_check"]),
        "report": pv(paths["report"]), "markdown": pv(paths["report"]), "summary": pv(paths["report"]),
        "profile": pv(paths["profile"]), "data_dictionary": pv(paths["data_dictionary"]),
        "chart_plan": pv(paths["chart_plan"]), "plan": pv(paths["chart_plan"]),
        "result": pv(paths["result"]), "answers": answers,
        "cleaned_table": pv(paths["clean_rows"]), "clean_rows": pv(paths["clean_rows"]),
        "clean_table": pv(paths["clean_rows"]), "clean": pv(paths["clean_rows"]),
    }
    if isinstance(oc, dict):
        res["output_contract"] = oc
        field_keys = []
        fields = oc.get("fields")
        if isinstance(fields, dict):
            field_keys += [k for k in fields.keys() if k != "required_files"]
        elif isinstance(fields, list):
            field_keys += [str(k) for k in fields]
        field_keys += [k for k in oc.keys() if k not in ("required_files", "fields")]
        seen_keys = set()
        for k in field_keys:
            if k in seen_keys:
                continue
            seen_keys.add(k)
            if k in mapping:
                res[k] = mapping[k]
            else:
                res[k] = None
                notes.append("unmapped output_contract key: %s (may be a description string)" % k)
        # 兼容嵌套 fields：既保留原对象，也给出一份解析后的 fields 映射。
        if isinstance(fields, dict):
            res["fields"] = {k: res.get(k) for k in fields.keys() if k != "required_files"}
        elif isinstance(fields, list):
            res["fields"] = {k: res.get(k) for k in field_keys}
    res["output_contract_notes"] = notes
    req = oc.get("required_files") if isinstance(oc, dict) else None
    if isinstance(req, list):
        res["required_files"] = req
        missing = []
        known = {
            "figure.png": paths["figure_png"], "figure.pdf": paths["figure_pdf"],
            "figure_caption.txt": paths["caption"], "figure_meta.json": paths["meta"],
            "figure_check.json": paths["figure_check"], "result.json": paths["result"],
            "report.md": paths["report"], "chart_plan.json": paths["chart_plan"],
            "profile.json": paths["profile"], "data_dictionary.md": paths["data_dictionary"],
            "clean_rows.csv": paths["clean_rows"],
        }
        for name in req:
            if name == "result.json":
                continue
            if name in known and not os.path.exists(known[name]):
                missing.append(name)
        res["missing_required_files"] = missing


def _write_skeleton(args, case):
    """一进 run_all 就写保底 result；后续异常会覆盖为失败 partial。"""
    os.makedirs(args.out, exist_ok=True)
    paths = _planned_paths(args, args.plan if args.plan else None)
    res = {"status": "partial", "case_id": case.get("case_id") or case.get("id"),
           "artifacts": paths, "answers": [], "selfcheck": {"figure_check": "NOT_RUN",
           "errors": [], "warnings": []}, "uncertainty": ["运行中，结果未最终生成"],
           "change_log": [{"step": "start", "what": "run_all started; partial skeleton written"}]}
    _contract(res, case, paths, [], allow_future=True)
    json.dump(res, open(paths["result"], "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _write_failure(args, case, reason):
    """保底：永不空 output 退出；写 partial result + report + 可用中间产物链接。"""
    if args is None:
        return
    os.makedirs(args.out, exist_ok=True)
    paths = _planned_paths(args, args.plan if args.plan else None)
    profile_data = {}
    if os.path.exists(paths["profile"]):
        try:
            profile_data = json.load(open(paths["profile"], encoding="utf-8"))
        except Exception:  # noqa: BLE001
            profile_data = {}
    intermediates = []
    for label, p in [("profile", paths["profile"]), ("data_dictionary", paths["data_dictionary"]),
                     ("chart_plan", paths["chart_plan"]), ("figure_check", paths["figure_check"]),
                     ("figure_png", paths["figure_png"]), ("figure_pdf", paths["figure_pdf"]),
                     ("clean_rows", paths["clean_rows"])]:
        if os.path.exists(p):
            intermediates.append("%s: %s" % (label, p))
    reason = str(reason).strip().replace("\r", " ")
    lines = ["# 科研数据可视化（partial：运行中断）", "",
             "- case_id: %s" % (case.get("case_id") or case.get("id")),
             "- status: partial",
             "- failure: %s" % reason,
             "",
             "## 已产出的中间结果",
             ""]
    if intermediates:
        lines += ["- " + x for x in intermediates]
    else:
        lines.append("- 尚未产出可用的图件；工作目录可能已有 profile/输入诊断。")
    lines += ["", "## 建议下一步", "",
              "- 读 `profile.json` 的 dtype/unit/missing 与 `question` 选列；若目标数值列被判为 text，确认是否含 `%`/单位/缺失占位或异常文本。",
              "- 用 `--x`/`--y`/`--hue` 明确指定；或修改 `chart_plan.json` 后用 `--plan` 重跑。",
              "- 检查 `required_files`/`output_contract`；不要在没有 `figure.png`/`report.md` 时声称成功。",
              "- 若确有无法解析的缺失/文本值，保留在 uncertainty，不要删除源数据。"]
    open(paths["report"], "w", encoding="utf-8").write("\n".join(lines) + "\n")
    res = {"status": "partial", "case_id": case.get("case_id") or case.get("id"),
           "artifacts": paths, "answers": [],
           "selfcheck": {"figure_check": "FAIL", "errors": [reason], "warnings": []},
           "uncertainty": ["运行未完成：%s" % reason,
                           "已保留可用中间产物；请按 report.md 的建议检查列类型/选列后重跑。",
                           "status=partial，未达到最终出图成功条件。"],
           "change_log": [{"step": "abort", "what": reason}],
           "stage_error": reason}
    _contract(res, case, paths, [], allow_future=False)
    json.dump(res, open(paths["result"], "w", encoding="utf-8"), ensure_ascii=False, indent=1)


RUN_CONTEXT = {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="")
    ap.add_argument("--data", default="")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--case", default="")
    ap.add_argument("--x", default="")
    ap.add_argument("--y", default="")
    ap.add_argument("--hue", default="")
    ap.add_argument("--question", default="")
    ap.add_argument("--table", default="")
    ap.add_argument("--plan", default="", help="复用/微调已有 chart_plan.json（跳过自动选图）")
    ap.add_argument("--stem", default="figure")
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    RUN_CONTEXT["args"] = args
    case, case_path = input_resolver.load_case(args.input, args.case or (os.path.join(args.input, "case.json") if args.input else ""))
    RUN_CONTEXT["case"] = case
    RUN_CONTEXT["case_path"] = case_path
    # 保底铁闸：任何后续失败前，output 至少已有合法 partial 骨架
    _write_skeleton(args, case)
    discovery = input_resolver.discover_data_files(args.input, case) if args.input else {}
    data = args.data or discovery.get("selected", "")
    if not data and args.plan and os.path.exists(args.plan):
        try:
            data = json.load(open(args.plan, encoding="utf-8")).get("dataset", "")
        except Exception:  # noqa: BLE001
            data = ""
    if not data:
        print("STOP: no input data; pass --input /input or --data path")
        raise RuntimeError("no input data; pass --input /input or --data path")
    log = []

    c, o, e = run([os.path.join(HERE, "data_profile.py"), "--data", data, "--out", args.work,
                   "--case", case_path] + (["--input", args.input] if args.input else []) +
                  (["--table", args.table] if args.table else []))
    log.append("data_profile rc=%d" % c)
    if c != 0:
        print("STOP: data_profile failed")
        raise RuntimeError("data_profile failed: " + ((e or o or "").strip().splitlines()[-1] if (e or o) else "rc=%d" % c))
    profile_data = {}
    if os.path.exists(os.path.join(args.work, "profile.json")):
        profile_data = json.load(open(os.path.join(args.work, "profile.json"), encoding="utf-8"))

    plan_path = os.path.join(args.work, "chart_plan.json")
    if args.plan and os.path.exists(args.plan):
        plan_path = os.path.abspath(args.plan)
        try:
            plan = json.load(open(plan_path, encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print("STOP: --plan parse failed:", e)
            raise RuntimeError("--plan parse failed: %s" % e)
        log.append("chart_plan reused: %s" % plan_path)
        if not case_path and plan.get("case_path"):
            case, case_path = input_resolver.load_case(case_path=plan["case_path"])
    else:
        c, o, e = run([os.path.join(HERE, "chart_advisor.py"), "--profile", os.path.join(args.work, "profile.json"),
                       "--out", plan_path, "--case", case_path] +
                      (["--input", args.input] if args.input else []) +
                      (["--x", args.x] if args.x else []) + (["--y", args.y] if args.y else []) +
                      (["--hue", args.hue] if args.hue else []) + (["--question", args.question] if args.question else []))
        log.append("chart_advisor rc=%d" % c)
        if c != 0:
            print("STOP: chart_advisor failed")
            raise RuntimeError("chart_advisor failed: " + ((e or o or "").strip().splitlines()[-1] if (e or o) else "rc=%d" % c))

    c, o, e = run([os.path.join(HERE, "make_figure.py"), "--plan", plan_path,
                   "--out-dir", args.out, "--stem", args.stem, "--data", data])
    log.append("make_figure rc=%d" % c)
    if c != 0:
        print("STOP: make_figure failed")
        raise RuntimeError("make_figure failed: " + ((e or o or "").strip().splitlines()[-1] if (e or o) else "rc=%d" % c))

    c, o, e = run([os.path.join(HERE, "figure_check.py"), "--plan", plan_path,
                   "--profile", os.path.join(args.work, "profile.json"),
                   "--meta", os.path.join(args.out, "figure_meta.json"),
                   "--caption", os.path.join(args.out, "figure_caption.txt"),
                   "--out", os.path.join(args.out, "figure_check.json")])
    log.append("figure_check rc=%d" % c)
    check = {}
    if os.path.exists(os.path.join(args.out, "figure_check.json")):
        check = json.load(open(os.path.join(args.out, "figure_check.json"), encoding="utf-8"))
    if not args.plan:
        plan = json.load(open(plan_path, encoding="utf-8"))
    meta = json.load(open(os.path.join(args.out, "figure_meta.json"), encoding="utf-8"))
    cap = open(os.path.join(args.out, "figure_caption.txt"), encoding="utf-8").read()
    # 供复核的干净表：保留所有源列，仅保留“所有用于作图的列均非缺失”的行
    try:
        src = dataio.load_table(data, plan.get("table"), case=case, query=plan.get("query"))
        used = set()
        for p in plan.get("panels") or []:
            for k in ("x", "y", "hue"):
                if p.get(k):
                    used.add(p[k])
        clean_rows = [r for r in src["rows"] if all(not dataio.is_missing(r.get(c)) for c in used)] if used else src["rows"]
        clean_path = os.path.join(args.out, "clean_rows.csv")
        with open(clean_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=src["columns"])
            w.writeheader()
            w.writerows(clean_rows)
    except Exception as e:  # noqa: BLE001
        clean_path = os.path.join(args.out, "clean_rows.csv")
        clean_rows = []
        log.append("clean_rows failed: %s" % e)
    answers = _answers(plan, meta)
    report = _report(case, plan, meta, answers, check, cap, profile_data, len(clean_rows))
    open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write(report)

    paths = {"figure_png": os.path.join(args.out, args.stem + ".png"),
             "figure_pdf": os.path.join(args.out, args.stem + ".pdf"),
             "caption": os.path.join(args.out, "figure_caption.txt"),
             "meta": os.path.join(args.out, "figure_meta.json"),
             "figure_check": os.path.join(args.out, "figure_check.json"),
             "report": os.path.join(args.out, "report.md"),
             "result": os.path.join(args.out, "result.json"),
             "profile": os.path.join(args.work, "profile.json"),
             "data_dictionary": os.path.join(args.work, "data_dictionary.md"),
             "chart_plan": plan_path, "clean_rows": clean_path}
    res = {"status": "success" if c == 0 else "partial", "case_id": case.get("case_id") or case.get("id"),
           "artifacts": paths, "answers": answers,
           "selfcheck": {"figure_check": "PASS" if check.get("ok") else "FAIL",
                         "errors": check.get("errors", []), "warnings": check.get("warnings", []),
                         "stats": check.get("stats", {})},
           "uncertainty": [],
           "change_log": log,
           "data": {"file": data, "table": plan.get("table"), "query": plan.get("query"),
                    "headerless": plan.get("headerless"), "table_selection": plan.get("table_selection"),
                    "n_panels": len(plan.get("panels") or []), "n_rows": plan.get("n_rows"),
                    "n_clean_rows": len(clean_rows), "anomalies": []},
           "sources": [{"ref": os.path.abspath(data), "locator": "input data", "supports": "all panels"}]}
    for prof in (profile_data.get("profiles", []) if isinstance(profile_data, dict) else []):
        res["data"]["anomalies"] += prof.get("anomalies", [])
    for a in res["data"]["anomalies"]:
        res["uncertainty"].append("physical anomaly kept as-is: %s (count=%s, min=%s)" % (
            a.get("column"), a.get("count"), a.get("min")))
    for p in plan.get("panels") or []:
        st = (next((x.get("stats") for x in (meta.get("panels") or []) if x.get("panel_id") == p.get("id")), None) or {})
        if st.get("method") == "not applicable":
            res["uncertainty"].append("panel %s: %s" % (p.get("id"), st.get("reason")))
    if plan.get("headerless"):
        res["uncertainty"].append("headerless input retained first row; column names from %s" % plan.get("header_source"))
    if plan.get("query"):
        res["uncertainty"].append("SQL query used: " + str(plan.get("query"))[:300])
    if plan.get("table_selection") and plan.get("table_selection") != "--table/case.table":
        res["uncertainty"].append("SQLite selection: %s" % plan.get("table_selection"))
    if check and not check.get("ok"):
        res["uncertainty"].append("figure_check errors; see figure_check.json")
        res["status"] = "partial"
    _contract(res, case, paths, answers)
    if res.get("missing_required_files"):
        res["status"] = "partial"
    if RUN_CONTEXT.get("case") is not case:
        RUN_CONTEXT["case"] = case
    json.dump(res, open(paths["result"], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("run_all: status=%s panels=%s -> %s" % (
        res["status"], [p.get("chart") for p in (plan.get("panels") or [])], paths["result"]))
    sys.exit(0 if res["status"] == "success" else 6)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001
        _write_failure(RUN_CONTEXT.get("args"), RUN_CONTEXT.get("case") or {}, exc)
        sys.exit(6)
