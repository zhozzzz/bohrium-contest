#!/usr/bin/env python3
"""run_analysis.py — 多步骤数据分析一条命令入口

用法：
  python scripts/run_analysis.py                       # 默认 --input /input --out /app/output --work /app/work
  python scripts/run_analysis.py --input D:\\case --out D:\\out --work D:\\work [--target strength] [--no-charts]

做五段：导入（csv/tsv/json/sqlite）→ 画像 → 规则化清洗（留痕）→ 统计（描述/相关/分组检验/OLS）→ 图表（SVG）+ 报告 + result.json。
任何异常都写出已完成的产物与 result.json（status=partial），并以 0 退出（异常信息写进 uncertainty / run_log）。
"""
import argparse
import csv
import datetime
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analysis_kit as K  # noqa: E402


def _read_case(indir, log):
    cands = [os.path.join(indir, "case.json"), "/input/case.json"]
    for c in cands:
        if c and os.path.exists(c):
            try:
                d = json.load(open(c, encoding="utf-8-sig"))
                log.append("case.json: %s" % c)
                return d if isinstance(d, dict) else {"raw": d}, c
            except Exception as e:  # noqa: BLE001
                log.append("case.json 解析失败（%s）：%s" % (c, e))
    log.append("未找到 case.json，按纯数据分析流程继续")
    return {}, None


def _case_targets(case, fields, questions):
    out = []
    for k in ("target", "targets", "dependent", "dependent_variable", "y", "label", "response", "因变量", "目标"):
        v = case.get(k)
        if isinstance(v, str) and v in fields:
            out.append(v)
        elif isinstance(v, list):
            out.extend([x for x in v if isinstance(x, str) and x in fields])
    txt = " ".join(str(q) for q in questions)
    for f in fields:
        if len(f) >= 3 and f in txt and f not in out:
            out.append(f)
    return out


def _questions(case):
    out = []
    for k in ("questions", "question", "tasks", "prompts", "要求", "问题", "analysis_questions"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, str) and x.strip():
                    out.append(x.strip())
                elif isinstance(x, dict):
                    for kk in ("question", "text", "prompt", "q", "title", "ask"):
                        if isinstance(x.get(kk), str):
                            out.append(x[kk].strip())
                            break
    if not out and isinstance(case.get("task"), str):
        out.append(case["task"])
    return out[:10]


def _primary_data(indir, case, log):
    """返回 [(kind, path)]；优先 case 里点名的文件，其次扫描目录。"""
    hits = []
    for k in ("data", "data_file", "data_path", "dataset", "file", "files", "inputs", "path"):
        v = case.get(k)
        vals = v if isinstance(v, list) else [v]
        for it in vals:
            p = it.get("path") if isinstance(it, dict) else it
            if not isinstance(p, str):
                continue
            for cand in (p, os.path.join(indir, p), os.path.join(indir, os.path.basename(p))):
                if os.path.exists(cand) and cand not in hits:
                    hits.append(cand)
    for p in K.find_data_files(indir):
        base = os.path.basename(p).lower()
        if base in ("case.json", "task.md") or base.endswith(".json") and base in ("manifest.json",):
            continue
        if p not in hits:
            hits.append(p)
    out = []
    for p in hits:
        ext = os.path.splitext(p)[1].lower()
        if ext in (".csv", ".tsv", ".txt"):
            out.append(("table", p))
        elif ext in (".db", ".sqlite", ".sqlite3"):
            out.append(("sqlite", p))
        elif ext == ".json":
            out.append(("json", p))
    log.append("数据文件: %s" % ", ".join("%s(%s)" % (os.path.basename(p), k) for k, p in out))
    return out


def _rel(path, outdir):
    try:
        return os.path.relpath(path, outdir).replace("\\", "/")
    except Exception:  # noqa: BLE001
        return path


def _write_csv(path, fields, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for r in rows:
            w.writerow([r.get(k, "") for k in fields])


def run(args):
    outdir, workdir, indir = os.path.abspath(args.out), os.path.abspath(args.work), os.path.abspath(args.input)
    for d in (outdir, workdir, os.path.join(outdir, "charts")):
        os.makedirs(d, exist_ok=True)
    log, un, chlog = [], [], []
    case, case_path = _read_case(indir, log)
    case_id = case.get("case_id") or case.get("id") or os.path.basename(indir.rstrip("/\\")) or "case"
    questions = _questions(case)
    info = {"profile_before": {"n_rows": 0, "n_cols": 0, "columns": {}}, "profile_after": {"n_rows": 0, "n_cols": 0, "columns": {}},
            "stats": {"descriptive": {}, "correlations": [], "groups": [], "regression": None, "targets": [], "notes": []},
            "clean_log": [], "imputed": {}, "outliers": {}, "dropped": [], "charts": [], "data_files": [],
            "questions": questions, "queries": {}, "artifacts": {}, "evidence": {}, "uncertainty": un, "change_log": chlog,
            "conclusions": []}
    status = "success"
    try:
        files = _primary_data(indir, case, log)
        tables = []
        for kind, path in files:
            try:
                if kind == "table":
                    flds, rows = K.read_csv(path)
                elif kind == "json":
                    flds, rows = K.read_json_table(path)
                else:
                    tbs, qres = K.read_sqlite(path, K.case_queries(case))
                    info["queries"].update(qres)
                    for nm, tb in tbs.items():
                        tables.append({"name": "%s:%s" % (os.path.basename(path), nm), "fields": tb["fields"], "rows": tb["rows"], "kind": "sqlite"})
                    continue
                if flds:
                    tables.append({"name": os.path.basename(path), "fields": flds, "rows": rows, "kind": kind})
            except Exception as e:  # noqa: BLE001
                un.append("读取 %s 失败：%s: %s" % (os.path.basename(path), type(e).__name__, e))
                log.append("读取失败 %s: %s" % (path, e))
        # 选主表：行数最多的表
        tables.sort(key=lambda t: -len(t["rows"]))
        info["tables"] = [{"name": t["name"], "rows": len(t["rows"]), "cols": len(t["fields"])} for t in tables]
        if not tables:
            status = "partial"
            un.append("输入目录中没有可读的表格文件（csv/tsv/json/sqlite）——需要人工确认数据位置")
            raise RuntimeError("no table found")
        main = tables[0]
        fields, rows = main["fields"], main["rows"]
        if len(rows) == 0:
            status = "partial"
            un.append("主表 %s 只有表头、0 行数据：只能给出字段画像，无法做统计/作图（请检查数据是否被截断或筛选过）。" % main["name"])
        types = K.infer_types(fields, rows)
        prof = K.profile(fields, rows, types)
        info["profile_before"] = prof
        info["data_files"].append({"rel": main["name"], "rows": len(rows), "cols": len(fields),
                                   "sha": K.sha256_file([p for k, p in files if os.path.basename(p) == main["name"]][0])
                                   if any(os.path.basename(p) == main["name"] for _, p in files) else "NA"})
        targets = _case_targets(case, fields, questions)
        if args.target:
            targets = [args.target] + [t for t in targets if t != args.target]
        log.append("主表 %s：%d 行 × %d 列；类型 %s" % (main["name"], len(rows), len(fields), json.dumps(types, ensure_ascii=False)))

        cfields, crows, ctypes, log_c, imputed, outliers, dropped = K.clean_table(fields, rows, types)
        info.update({"clean_log": log_c, "imputed": imputed, "outliers": outliers, "dropped": dropped})
        info["profile_after"] = K.profile(cfields, crows, ctypes)
        log += ["清洗：%s" % e["rule"] for e in log_c]
        stats = K.analyze(cfields, crows, ctypes, targets=targets)
        info["stats"] = stats
        info["conclusions"] = K.make_conclusions(stats, info["profile_after"], log_c, dropped, outliers)

        # 图
        numeric = [f for f in cfields if ctypes.get(f) == "numeric"]
        cats = [f for f in cfields if ctypes.get(f) == "categorical"]
        tgt = stats["targets"][0] if stats["targets"] else (numeric[0] if numeric else None)
        if not args.no_charts:
            if tgt:
                svg = K.chart_hist([r.get(tgt) for r in crows], "分布：%s" % tgt, tgt)
                p = os.path.join(outdir, "charts", "01_hist_%s.svg" % tgt.replace(" ", "_"))
                open(p, "w", encoding="utf-8").write(svg)
                info["charts"].append({"title": "分布：%s" % tgt, "file": p, "rel": _rel(p, outdir), "why": "连续变量看分布形状/偏度/多峰，直方图最直接"})
                if cats:
                    best = stats["groups"][0]["group_by"] if stats["groups"] else cats[0]
                    vals = sorted(set(str(r.get(best)) for r in crows))[:12]
                    groups = [(v, [r.get(tgt) for r in crows if str(r.get(best)) == v]) for v in vals]
                    svg = K.chart_box(groups, "%s 按 %s 分组" % (tgt, best), tgt)
                    p = os.path.join(outdir, "charts", "02_box_%s_by_%s.svg" % (tgt.replace(" ", "_"), best.replace(" ", "_")))
                    open(p, "w", encoding="utf-8").write(svg)
                    info["charts"].append({"title": "%s 按 %s 分组" % (tgt, best), "file": p, "rel": _rel(p, outdir),
                                           "why": "组间比较：箱线图同时给出中位数、离散度与离群点"})
            if cats:
                c0 = cats[0]
                cnt = {}
                for r in crows:
                    k = str(r.get(c0))
                    cnt[k] = cnt.get(k, 0) + 1
                top = sorted(cnt.items(), key=lambda kv: -kv[1])[:12]
                svg = K.chart_bar([k for k, _ in top], [v for _, v in top], "类别频数：%s" % c0)
                p = os.path.join(outdir, "charts", "03_bar_%s.svg" % c0.replace(" ", "_"))
                open(p, "w", encoding="utf-8").write(svg)
                info["charts"].append({"title": "类别频数：%s" % c0, "file": p, "rel": _rel(p, outdir), "why": "类别变量看各水平样本量是否均衡（条形图）"})
            if len(numeric) >= 2:
                sub = numeric[:12]
                mat = [[1.0 if i == j else None for j in range(len(sub))] for i in range(len(sub))]
                for c in stats["correlations"]:
                    if c["x"] in sub and c["y"] in sub:
                        i, j = sub.index(c["x"]), sub.index(c["y"])
                        mat[i][j] = mat[j][i] = c["pearson"]
                svg = K.chart_heatmap(sub, mat, "相关系数热力图（Pearson）")
                p = os.path.join(outdir, "charts", "04_corr_heatmap.svg")
                open(p, "w", encoding="utf-8").write(svg)
                info["charts"].append({"title": "相关热力图", "file": p, "rel": _rel(p, outdir), "why": "多变量相关结构一眼看全（热力图），再对最强的一对画散点"})
                c = stats["correlations"][0] if stats["correlations"] else None
                if c:
                    svg = K.chart_scatter([r.get(c["x"]) for r in crows], [r.get(c["y"]) for r in crows], "散点：%s ~ %s" % (c["y"], c["x"]), c["x"], c["y"])
                    p = os.path.join(outdir, "charts", "05_scatter.svg")
                    open(p, "w", encoding="utf-8").write(svg)
                    info["charts"].append({"title": "散点：%s ~ %s" % (c["y"], c["x"]), "file": p, "rel": _rel(p, outdir), "why": "最强相关对看线性/非线性与异常点（散点图）"})

        # 不确定性条目
        un.append("缺失值处理：数值列中位数填补并加 flag_missing_* 标记列（会低估方差），类别列众数填补；缺失 >40% 的列整列丢弃。")
        un.append("异常值按 IQR 1.5 规则只标记（flag_outlier_*）不删除；是否剔除由分析者决定。")
        un.append("统计检验 p 值为未校正原始值（见 stats.json 的 n_tests 与 Bonferroni 阈值）；相关不等于因果。")
        if stats.get("regression"):
            un.append("回归为 OLS（因变量 = %s，自动挑选或 case 指定），未做共线性诊断/残差正态检验；系数解释需谨慎。" % stats["regression"].get("y"))
        if info["queries"]:
            bad = [k for k, v in info["queries"].items() if not v.get("ok")]
            if bad:
                un.append("有 %d 条 SQL 查询失败：%s（详见 stats.json 的 queries）" % (len(bad), ", ".join(bad)))
        if len(tables) > 1:
            un.append("检测到 %d 张表，主分析用行数最多的 %s；其它表只做画像（见 stats.json 的 tables），未做自动 join。" % (len(tables), main["name"]))

        # 落盘
        stats_out = {"case_id": case_id, "tables": info.get("tables"), "profile_raw": K.profile(fields, rows, types) | {"columns": prof["columns"]},
                     "profile_clean": info["profile_after"], "cleaning": log_c, "imputed": imputed, "outliers": outliers,
                     "dropped": dropped, "stats": stats, "queries": info["queries"]}
        p_stats = os.path.join(outdir, "stats.json")
        json.dump(stats_out, open(p_stats, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        p_clean = os.path.join(outdir, "clean_rows.csv")
        _write_csv(p_clean, cfields, crows)
        p_rules = os.path.join(outdir, "rules.json")
        json.dump({"rules": [{"id": e["rule"], "action": e["action"]} for e in log_c],
                   "applied": [{"rule": e["rule"], "detail": {k: v for k, v in e.items() if k not in ("rule", "action")}} for e in log_c]},
                  open(p_rules, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        p_log = os.path.join(outdir, "run_log.txt")
        open(p_log, "w", encoding="utf-8").write("\n".join(log) + "\n")

        info["artifacts"] = {
            "report": os.path.join(outdir, "report.md"), "stats": p_stats, "clean_rows": p_clean, "rules": p_rules,
            "run_log": p_log, "result_json": os.path.join(outdir, "result.json"),
            "charts": [c["file"] for c in info["charts"]],
        }
        info["evidence"] = {
            "data": info["data_files"], "rules": _rel(p_rules, outdir), "stats": _rel(p_stats, outdir),
            "clean_rows": _rel(p_clean, outdir), "run_log": _rel(p_log, outdir),
            "code": "scripts/run_analysis.py", "kit_sha256": K.sha256_file(os.path.join(HERE, "analysis_kit.py")),
            "run_script_sha256": K.sha256_file(os.path.join(HERE, "run_analysis.py")),
        }
        chlog += [{"step": "load", "what": "读入 %d 张表，主表 %s" % (len(tables), main["name"])},
                  {"step": "profile", "what": "画像 %d 列（缺失/唯一值/分布）" % len(fields)},
                  {"step": "clean", "what": "按 R1–R6 规则清洗并留痕（rules.json / stats.json）"},
                  {"step": "stats", "what": "描述统计 %d 列；相关 %d 对；分组检验 %d 组；回归 %s" % (
                      len(stats["descriptive"]), len(stats["correlations"]), len(stats["groups"]),
                      "OLS(%s)" % (stats["regression"].get("y") if stats.get("regression") else ""))},
                  {"step": "charts", "what": "SVG 图表 %d 张" % len(info["charts"])}]

        rep = K.build_report(case_id, case, info)
        p_rep = os.path.join(outdir, "report.md")
        open(p_rep, "w", encoding="utf-8").write(rep)
        res = K.build_result(case_id, case, info, status=status)
        if info.get("contract_notes"):
            res["output_contract_notes"] = info["contract_notes"]
        json.dump(res, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        print("run_analysis: status=%s | rows %d→%d cols %d→%d | corr %d | groups %d | charts %d | 报告 %s"
              % (status, len(rows), len(crows), len(fields), len(cfields), len(stats["correlations"]), len(stats["groups"]),
                 len(info["charts"]), p_rep))
        for c in info["conclusions"]:
            print("  - " + c)
        return 0
    except Exception as e:  # noqa: BLE001
        tb = traceback.format_exc()
        log.append("ERROR %s: %s\n%s" % (type(e).__name__, e, tb[-1500:]))
        un.append("流程中断：%s: %s（已写出中断前的产物，status=partial）" % (type(e).__name__, e))
        try:
            p_log = os.path.join(outdir, "run_log.txt")
            open(p_log, "w", encoding="utf-8").write("\n".join(log) + "\n")
            info["artifacts"].setdefault("run_log", p_log)
            info["evidence"].setdefault("run_log", "run_log.txt")
            info["uncertainty"] = un
            info["change_log"] = chlog + [{"step": "error", "what": "%s: %s" % (type(e).__name__, e)}]
            info.setdefault("conclusions", [])
            p_rep = os.path.join(outdir, "report.md")
            open(p_rep, "w", encoding="utf-8").write(K.build_report(case_id, case, info))
            info["artifacts"]["report"] = p_rep
            json.dump(K.build_result(case_id, case, info, status="partial"), open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1, default=str)
        except Exception as e2:  # noqa: BLE001
            print("fallback 写入也失败：%s" % e2)
        print("run_analysis: FAILED %s: %s -> partial 产物在 %s" % (type(e).__name__, e, outdir))
        return 0


def main():
    ap = argparse.ArgumentParser(description="多步骤科研数据分析（导入→画像→清洗→统计→图表→报告）")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--target", default="", help="指定因变量列名（默认从 case.json/questions 识别，再不行自动挑）")
    ap.add_argument("--no-charts", action="store_true")
    args = ap.parse_args()
    sys.exit(run(args))


if __name__ == "__main__":
    main()
