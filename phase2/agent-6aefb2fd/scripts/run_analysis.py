#!/usr/bin/env python3
"""run_analysis.py — 多步骤数据分析一条命令入口（v2）

用法（Skill 装在 /skills/<name> 时用绝对路径，见 SKILL.md 顶部）：
  python3 <SKILL_DIR>/scripts/run_analysis.py                              # 默认 --input /input --out /app/output --work /app/work
  python3 <SKILL_DIR>/scripts/run_analysis.py --input D:\\case --out D:\\out --work D:\\work
      [--target 列名1,列名2] [--group-by 分组列名] [--sql-file /app/work/queries.json]
      [--answers /app/work/answers.json] [--no-charts]

五段：导入（csv/tsv/json/sqlite + 分析者写的 SQL）→ 画像 → 规则化清洗（留痕）→ 统计（描述/相关/分组检验+Holm/OLS/缺失敏感性）
→ 图表（SVG）+ 报告（逐题结论在最前）+ result.json。
任何异常都写出已完成的产物与 result.json（status=partial），并以 0 退出（异常信息写进 uncertainty / run_log）。
--target / --group-by / --sql-file / --answers 都是“窄覆盖”：优先用你指定的，未指定的自动识别。
"""
import argparse
import csv
import json
import os
import platform
import shutil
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


def _split(s):
    return [x.strip() for x in str(s or "").replace("，", ",").split(",") if x.strip()]


def _case_targets(case, fields, questions):
    """case 指定的因变量 + 题目文字里提到的列（列名归一化/别名匹配）。"""
    out = []
    for k in ("target", "targets", "dependent", "dependent_variable", "y", "label", "response", "因变量", "目标", "目标变量"):
        v = case.get(k)
        vals = _split(v) if isinstance(v, str) else (v if isinstance(v, list) else [])
        for x in vals:
            if not isinstance(x, str):
                continue
            m = x if x in fields else K.match_field(x, fields)
            if m and m not in out:
                out.append(m)
    # 题目文字里点名提到目标词（如 “抗压强度 compressive strength”）
    txt = " ".join(str(q) for q in questions)
    for f in fields:
        if len(f) >= 3 and f in txt and f not in out:
            out.append(f)
    if not out and txt:
        for term in K.ALIASES:
            if term in txt:
                m = K.match_field(term, fields)
                if m and m not in out:
                    out.append(m)
    return out


def _case_group_cols(case, fields):
    out = []
    for k in ("group_by", "groupby", "group", "groups", "group_col", "grouping", "分组", "分组变量", "类别变量", "类别列"):
        v = case.get(k)
        vals = _split(v) if isinstance(v, str) else (v if isinstance(v, list) else [])
        for x in vals:
            if not isinstance(x, str):
                continue
            m = x if x in fields else K.match_field(x, fields)
            if m and m not in out:
                out.append(m)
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
    return out[:12]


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
        if ext in (".csv", ".tsv", ".txt", ".data"):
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


def _load_json_any(path):
    try:
        return json.load(open(path, encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001
        return None


def _sql_queries(path, log):
    """读分析者写的 queries.json：[{id, sql}] 或 {id: sql} 或 {id: {sql: ...}}。"""
    d = _load_json_any(path)
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, str):
                out[str(k)] = v
            elif isinstance(v, dict) and isinstance(v.get("sql"), str):
                out[str(v.get("id") or k)] = v["sql"]
            elif isinstance(v, list):
                for i, it in enumerate(v):
                    if isinstance(it, dict) and isinstance(it.get("sql"), str):
                        out[str(it.get("id") or ("%s_%d" % (k, i + 1)))] = it["sql"]
    elif isinstance(d, list):
        for i, v in enumerate(d):
            if isinstance(v, dict) and isinstance(v.get("sql"), str):
                out[str(v.get("id") or ("q%d" % (i + 1)))] = v["sql"]
            elif isinstance(v, str):
                out["q%d" % (i + 1)] = v
    log.append("--sql-file %s：%d 条查询" % (path, len(out)))
    return out


def _load_answers(args, outdir, workdir, case, log):
    cands = []
    if args.answers:
        cands.append(args.answers)
    cands += [os.path.join(workdir, "answers.json"), os.path.join(outdir, "answers.json"), os.path.join(outdir, "answers", "answers.json")]
    for c in cands:
        if c and os.path.exists(c):
            d = _load_json_any(c)
            if isinstance(d, dict):
                d = d.get("answers") or d.get("items") or []
            if isinstance(d, list) and d:
                items = []
                for i, a in enumerate(d):
                    if not isinstance(a, dict):
                        continue
                    items.append({
                        "question_id": str(a.get("question_id") or a.get("id") or ("Q%d" % (i + 1))),
                        "question": a.get("question") or a.get("q") or "",
                        "answer": str(a.get("answer") or a.get("conclusion") or "").strip(),
                        "key_numbers": a.get("key_numbers") or a.get("numbers") or [],
                        "method": a.get("method") or "",
                        "sources": a.get("sources") or a.get("evidence") or [],
                        "uncertainty": a.get("uncertainty") or a.get("limitation") or "",
                    })
                items = [x for x in items if x["answer"]]
                if items:
                    log.append("answers: %s（%d 条）" % (c, len(items)))
                    return items, c
    return [], None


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
            "conclusions": [], "answers": [], "sensitivity": None,
            "invocation": {"command": "python3 %s %s" % (os.path.abspath(__file__), " ".join(sys.argv[1:])), "argv": list(sys.argv)}}
    status = "success"
    try:
        files = _primary_data(indir, case, log)
        tables = []
        sqlite_paths = []
        for kind, path in files:
            try:
                if kind == "table":
                    flds, rows = K.read_csv(path)
                    if K.is_synth_fields(flds):
                        log.append("无表头数据 %s：保留首行（%d 行），默认列名 %s" % (os.path.basename(path), len(rows), ", ".join(flds)))
                        hints = K.header_hints(indir, path, case, ncols=len(flds))
                        if hints and len(hints) == len(flds):
                            # v3.1：改列名的同时必须重建 rows 的 key（否则后续按新列名取值全是空）
                            old_flds = list(flds)
                            flds = list(hints)
                            rows = [{nk: r0.get(ok, "") for nk, ok in zip(flds, old_flds)} for r0 in rows]
                            log.append("无表头列名采用材料线索（并同步行键）：%s" % ", ".join(hints))
                        elif hints:
                            log.append("列名线索数（%d）≠ 列数（%d）：放弃采用，保留默认名" % (len(hints), len(flds)))
                elif kind == "json":
                    flds, rows = K.read_json_table(path)
                else:
                    sqlite_paths.append(path)
                    tbs, qres = K.read_sqlite(path, K.case_queries(case), outdir=outdir)
                    for qid, v in qres.items():
                        v.setdefault("n_rows", len(v.get("rows") or []))
                        info["queries"].update({qid: v})
                    for nm, tb in tbs.items():
                        tables.append({"name": "%s:%s" % (os.path.basename(path), nm), "fields": tb["fields"], "rows": tb["rows"], "kind": "sqlite"})
                    continue
                if flds:
                    tables.append({"name": os.path.basename(path), "fields": flds, "rows": rows, "kind": kind, "path": path})
            except Exception as e:  # noqa: BLE001
                un.append("读取 %s 失败：%s: %s" % (os.path.basename(path), type(e).__name__, e))
                log.append("读取失败 %s: %s" % (path, e))
        # 分析者写的 SQL（--sql-file 或 work/queries.json）
        sqlf = args.sql_file or (os.path.join(workdir, "queries.json") if os.path.exists(os.path.join(workdir, "queries.json")) else "")
        if sqlf and os.path.exists(sqlf) and sqlite_paths:
            try:
                qs = _sql_queries(sqlf, log)
                if qs:
                    qr = K.run_queries(sqlite_paths[0], qs, outdir)
                    for qid, v in qr.items():
                        info["queries"][qid] = v
                    ok = sum(1 for v in qr.values() if v.get("ok"))
                    log.append("执行 SQL %d 条（成功 %d）于 %s" % (len(qr), ok, os.path.basename(sqlite_paths[0])))
            except Exception as e:  # noqa: BLE001
                un.append("--sql-file 执行失败：%s: %s" % (type(e).__name__, e))
        elif sqlf and os.path.exists(sqlf) and not sqlite_paths:
            un.append("给了 --sql-file 但输入里没有 SQLite 库，SQL 未执行")
        # v4：--analysis-csv 把行级明细 CSV（如 query_results/<明细查询>.csv）作为主分析表纳入画像/相关/分组检验/OLS
        if args.analysis_csv:
            ap0 = args.analysis_csv
            cands = [ap0, os.path.join(workdir, ap0), os.path.join(outdir, ap0),
                     os.path.join(outdir, "query_results", os.path.basename(ap0))]
            found = next((c for c in cands if c and os.path.exists(c)), "")
            if found:
                try:
                    af, arows = K.read_csv(found)
                    if af:
                        tables.append({"name": os.path.basename(found), "fields": af, "rows": arows,
                                       "kind": "analysis_csv", "path": found, "pinned": True})
                        log.append("分析者指定 --analysis-csv %s：%d 行 × %d 列，作为主分析表进入画像/相关/分组检验/OLS（列：%s）" % (
                            os.path.basename(found), len(arows), len(af), ", ".join(str(x) for x in af[:14])))
                        info["analysis_csv"] = os.path.basename(found)
                    else:
                        un.append("--analysis-csv 指定的文件没有可读表头/数据：%s" % os.path.basename(found))
                except Exception as e:  # noqa: BLE001
                    un.append("--analysis-csv 读取失败：%s: %s" % (os.path.basename(found), e))
            else:
                un.append("--analysis-csv 指定的文件不存在：%s（可给绝对路径，或相对 --out/--work 的路径）" % ap0)
        # 选主表：--analysis-csv 指定的优先；否则行数最多的表
        tables.sort(key=lambda t: (0 if t.get("pinned") else 1, -len(t["rows"])))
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
        group_cols = _case_group_cols(case, fields)
        for g in _split(args.group_by):
            m = g if g in fields else K.match_field(g, fields)
            if m and m not in group_cols:
                group_cols.insert(0, m)
            elif not m:
                un.append("--group-by 指定的 `%s` 不在字段里（字段：%s）" % (g, ", ".join(fields[:20])))
        types = K.infer_types(fields, rows, force_group=group_cols)
        prof = K.profile(fields, rows, types)
        info["profile_before"] = prof
        main_path = main.get("path") or next((p for _k, p in files if os.path.basename(p) == main["name"]), "")
        info["data_files"].append({"rel": main["name"], "rows": len(rows), "cols": len(fields),
                                   "sha": K.sha256_file(main_path) if main_path and os.path.exists(main_path) else "NA"})
        targets = _case_targets(case, fields, questions)
        for tg in _split(args.target):
            m = tg if tg in fields else K.match_field(tg, fields)
            if m:
                targets = [m] + [t for t in targets if t != m]
            else:
                un.append("--target 指定的 `%s` 不在字段里（字段：%s）" % (tg, ", ".join(fields[:20])))
        info["targets_requested"] = targets
        log.append("主表 %s：%d 行 × %d 列；分组列 %s；目标列 %s；类型 %s" % (
            main["name"], len(rows), len(fields), group_cols or "（自动）", targets or "（自动）", json.dumps(types, ensure_ascii=False)))

        clean_spec = K.case_clean_spec(case)
        cfields, crows, ctypes, log_c, imputed, outliers, dropped = K.clean_table(fields, rows, types, spec=clean_spec)
        rc = K.rule_consistency(log_c, clean_spec)
        info.update({"clean_log": log_c, "imputed": imputed, "outliers": outliers, "dropped": dropped,
                     "clean_spec": clean_spec, "rule_consistency": rc})
        if clean_spec.get("explicit"):
            log.append("清洗规则（case.json 显式）：%s" % "; ".join("%s=%s" % (x["field"], x["value"]) for x in clean_spec["explicit"]))
        log.append("清洗规则来源：case 显式 %d 项，默认 %d 项；rule_consistency.ok=%s" % (
            len(clean_spec.get("explicit") or []), len(rc.get("defaults_used") or []), rc.get("ok")))
        for u0 in clean_spec.get("unrecognized") or []:
            un.append("case.json 清洗规则有未识别项（已忽略并用默认参数）：%s" % u0)
        info["profile_after"] = K.profile(cfields, crows, ctypes)
        log += ["清洗：%s" % e["rule"] for e in log_c]
        # v3.1 清洗塌缩兜底闸：空表 / 有效列 0 / 输入 ≥50 行但清洗后掉到 <20% → 强制 partial + uncertainty
        n_in, n_out, m_in, m_out = len(rows), len(crows), len(fields), len(cfields)
        log.append("清洗后：%d 行 × %d 列（清洗前 %d × %d）" % (n_out, m_out, n_in, m_in))
        if n_out == 0 or m_out == 0 or (n_in >= 50 and n_out < 0.2 * n_in):
            status = "partial"
            un.append("清洗后行/列异常塌缩（清洗前行数 %d → 后 %d，列数 %d → %d）：请检查列名/类型识别与清洗规则（R2_dedup 是否把非完全重复行当重复、R5 是否把整列当缺失丢弃）；已写出中断前产物，不得当成功结果使用" % (n_in, n_out, m_in, m_out))
        stats = K.analyze(cfields, crows, ctypes, targets=targets)
        try:
            sens = K.complete_case_sensitivity(fields, rows, types, stats)
        except Exception as e:  # noqa: BLE001
            sens = None
            un.append("缺失敏感性对照未完成：%s: %s" % (type(e).__name__, e))
        info["sensitivity"] = sens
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

        # 逐题作答（Agent 写的 answers.json）
        answers, ans_path = _load_answers(args, outdir, workdir, case, log)
        info["answers"] = answers
        if answers:
            chlog.append({"step": "answers", "what": "逐题作答 %d 条（%s）" % (len(answers), ans_path)})
        else:
            un.append("未找到 answers.json（--answers / <work>/answers.json）：报告与 result.json 的逐题作答为空，只有数字底座；请按 SKILL.md 第 3 步写 answers.json 后用 --answers 重跑。")
            if questions:
                status = "partial"  # v3.2：有 questions 但还没有非空 answers → 底座写 partial（作答应由 Agent 亲手写）

        # 不确定性条目
        _cw = K.clean_wording(info.get("clean_spec") or {})
        un.append(_cw["missing"])
        un.append(_cw["outlier"])
        un.append("分组检验同时给原始 p 与 Holm–Bonferroni 校正 p（是否显著按校正后判断）；相关检验只报原始 p（未做多重比较校正）；相关不等于因果。")
        if stats.get("regression"):
            un.append("回归为 OLS（因变量 = %s，自动挑选或 case 指定），未做共线性诊断/残差正态检验；系数解释需谨慎。" % stats["regression"].get("y"))
        if info["queries"]:
            bad = [k for k, v in info["queries"].items() if not v.get("ok")]
            if bad:
                un.append("有 %d 条 SQL 查询失败：%s（详见 stats.json 的 queries）" % (len(bad), ", ".join(bad)))
        if len(tables) > 1:
            un.append("检测到 %d 张表，主分析用行数最多的 %s；跨表关系请用 --sql-file 写 JOIN 查询（结果在 query_results/ 与 stats.json.queries）。" % (len(tables), main["name"]))
        if sens and sens.get("material_change"):
            un.append("缺失填补敏感性：完整案例 vs 填补后有 %d 处口径变化 → %s" % (len(sens["material_change"]), "；".join(sens["material_change"][:3])))

        # 落盘
        stats_out = {"case_id": case_id, "tables": info.get("tables"), "profile_raw": K.profile(fields, rows, types) | {"columns": prof["columns"]},
                     "profile_clean": info["profile_after"], "cleaning": log_c, "imputed": imputed, "outliers": outliers,
                     "dropped": dropped, "stats": stats, "queries": info["queries"], "sensitivity": sens,
                     "targets_requested": targets, "group_cols": group_cols}
        p_stats = os.path.join(outdir, "stats.json")
        json.dump(stats_out, open(p_stats, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        p_clean = os.path.join(outdir, "clean_rows.csv")
        _write_csv(p_clean, cfields, crows)
        p_rules = os.path.join(outdir, "rules.json")
        json.dump({"rules": [{"id": e["rule"], "action": e["action"], "source": e.get("source", "default"),
                              "params": e.get("params", {})} for e in log_c],
                   "declared_from_case": clean_spec.get("explicit", []),
                   "unrecognized_case_rules": clean_spec.get("unrecognized", []),
                   "effective_params": {k: clean_spec[k] for k in ("dedup", "missing_drop_threshold", "missing_numeric",
                                                                   "missing_categorical", "listwise", "outlier_k", "outlier_action")} if "clean_spec" in info else {},
                   "rule_consistency": info.get("rule_consistency"),
                   "applied": [{"rule": e["rule"], "detail": {k: v for k, v in e.items() if k not in ("rule", "action", "source", "params")}} for e in log_c]},
                  open(p_rules, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        p_log = os.path.join(outdir, "run_log.txt")
        open(p_log, "w", encoding="utf-8").write("\n".join(log) + "\n")

        info["artifacts"] = {
            "report": os.path.join(outdir, "report.md"), "stats": p_stats, "clean_rows": p_clean, "rules": p_rules,
            "run_log": p_log, "result_json": os.path.join(outdir, "result.json"),
            "charts": [c["file"] for c in info["charts"]],
        }
        qfiles = [v.get("file") for v in info["queries"].values() if v.get("file")]
        if qfiles:
            info["artifacts"]["query_results"] = qfiles
        info["evidence"] = {
            "data": info["data_files"], "rules": _rel(p_rules, outdir), "stats": _rel(p_stats, outdir),
            "clean_rows": _rel(p_clean, outdir), "run_log": _rel(p_log, outdir),
            "code": "scripts/run_analysis.py", "kit_sha256": K.sha256_file(os.path.join(HERE, "analysis_kit.py")),
            "run_script_sha256": K.sha256_file(os.path.join(HERE, "run_analysis.py")),
            "answers_file": ans_path or None,
            "queries": {q: (v.get("file") or "") for q, v in info["queries"].items()},
        }
        # v4：实际执行的脚本快照到 <out>/code/ + result.json.reproduce（可复跑命令行/Python 版本/依赖/脚本 sha256）
        try:
            code_dir = os.path.join(outdir, "code")
            os.makedirs(code_dir, exist_ok=True)
            cfiles = []
            for fn in sorted(os.listdir(HERE)):
                if fn.endswith(".py"):
                    dst = os.path.join(code_dir, fn)
                    shutil.copyfile(os.path.join(HERE, fn), dst)
                    cfiles.append(dst)
            info["artifacts"]["code_dir"] = code_dir
            info["artifacts"]["code_files"] = cfiles
            info["reproduce"] = {
                "command": "python3 code/run_analysis.py --input /input --out /app/output --work /app/work [--answers /app/work/answers.json] [--analysis-csv /app/output/query_results/<明细查询>.csv]",
                "python_version": platform.python_version(),
                "package_version": "data-analysis-flow v4（多步骤数据分析：规则一致性审计 + 明细进检验 + 代码快照）",
                "dependencies": "Python 3 标准库（csv/json/re/argparse/sqlite3/hashlib/platform/shutil），无第三方依赖",
                "scripts": {os.path.basename(x): K.sha256_file(x) for x in cfiles},
                "argv": info["invocation"]["argv"],
                "outputs": {"report": "report.md", "stats": "stats.json", "clean_rows": "clean_rows.csv", "rules": "rules.json",
                            "run_log": "run_log.txt", "result": "result.json", "charts": "charts/*.svg", "code": "code/*.py"},
            }
            info["evidence"]["code_dir"] = _rel(code_dir, outdir)
            info["evidence"]["code_files"] = [os.path.basename(x) for x in cfiles]
            log.append("代码快照：%d 个脚本 -> %s；reproduce（命令行/Python 版本/依赖/脚本 sha256）写入 result.json" % (len(cfiles), code_dir))
        except Exception as e:  # noqa: BLE001
            un.append("代码快照失败：%s: %s" % (type(e).__name__, e))
        chlog += [{"step": "load", "what": "读入 %d 张表，主表 %s；SQL 查询 %d 条" % (len(tables), main["name"], len(info["queries"]))},
                  {"step": "profile", "what": "画像 %d 列（缺失/唯一值/分布）" % len(fields)},
                  {"step": "clean", "what": "按 R1–R6 规则清洗并留痕（rules.json / stats.json）"},
                  {"step": "stats", "what": "描述统计 %d 列；相关 %d 对；分组检验 %d 组（Holm 校正）；回归 %s；缺失敏感性 %s" % (
                      len(stats["descriptive"]), len(stats["correlations"]), len(stats["groups"]),
                      "OLS(%s)" % (stats["regression"].get("y") if stats.get("regression") else ""),
                      ("有（变化 %d 处）" % len(sens.get("material_change") or [])) if sens else "无缺失/跳过")},
                  {"step": "charts", "what": "SVG 图表 %d 张" % len(info["charts"])}]

        # 报告（先于契约文件名复制，供 report 类文件复制）
        rep = K.build_report(case_id, case, info)
        p_rep = os.path.join(outdir, "report.md")
        open(p_rep, "w", encoding="utf-8").write(rep)
        # 契约指定文件名（如 analysis_report.md / cleaned_data.csv）
        try:
            made, missing = K.copy_required_files(outdir, case.get("output_contract"), info["artifacts"], [c["rel"] for c in info["charts"]])
            if made:
                info["artifacts"]["required_files"] = made
                log.append("契约文件名：" + ", ".join("%s <- %s" % (k, os.path.basename(v or "")) for k, v in made.items()))
            if missing:
                un.append("output_contract 指定文件 %s 无对应产物可复制（result.artifacts 中未列出）" % ", ".join(missing))
        except Exception as e:  # noqa: BLE001
            un.append("契约文件名复制失败：%s: %s" % (type(e).__name__, e))
        res = K.build_result(case_id, case, info, status=status)
        # v3.2：顶层也原样保留 case.output_contract 原对象（build_result 的 key→真值映射仍在顶层）
        if isinstance(case.get("output_contract"), (dict, list)):
            res["output_contract"] = case.get("output_contract")
        if info.get("reproduce"):
            res["reproduce"] = info["reproduce"]
        if info.get("analysis_csv"):
            res["analysis_csv"] = info.get("analysis_csv")
        if info.get("contract_notes"):
            res["output_contract_notes"] = info["contract_notes"]
        json.dump(res, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
        print("run_analysis: status=%s | rows %d→%d cols %d→%d | corr %d | groups %d | charts %d | answers %d | 报告 %s"
              % (status, len(rows), len(crows), len(fields), len(cfields), len(stats["correlations"]), len(stats["groups"]),
                 len(info["charts"]), len(info["answers"]), p_rep))
        for c in info["conclusions"][:6]:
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
            try:
                _coded = os.path.join(outdir, "code")
                os.makedirs(_coded, exist_ok=True)
                _cf = []
                for _fn in sorted(os.listdir(HERE)):
                    if _fn.endswith(".py"):
                        shutil.copyfile(os.path.join(HERE, _fn), os.path.join(_coded, _fn))
                        _cf.append(os.path.join(_coded, _fn))
                info["artifacts"]["code_dir"] = _coded
                info["artifacts"]["code_files"] = _cf
                info["reproduce"] = {"command": "python3 code/run_analysis.py --input /input --out /app/output --work /app/work",
                                     "python_version": platform.python_version(),
                                     "package_version": "data-analysis-flow v4",
                                     "dependencies": "Python 3 标准库",
                                     "scripts": {os.path.basename(x): K.sha256_file(x) for x in _cf},
                                     "argv": info.get("invocation", {}).get("argv")}
            except Exception:  # noqa: BLE001
                pass
            _res_fb = K.build_result(case_id, case, info, status="partial")
            if isinstance(case.get("output_contract"), (dict, list)):
                _res_fb["output_contract"] = case.get("output_contract")
            if info.get("reproduce"):
                _res_fb["reproduce"] = info["reproduce"]
            json.dump(_res_fb, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1, default=str)
        except Exception as e2:  # noqa: BLE001
            print("fallback 写入也失败：%s" % e2)
        print("run_analysis: FAILED %s: %s -> partial 产物在 %s" % (type(e).__name__, e, outdir))
        return 0


def main():
    ap = argparse.ArgumentParser(description="多步骤科研数据分析（导入→画像→清洗→统计→图表→逐题报告）v2")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--target", default="", help="因变量列名，可逗号分隔多个（默认从 case.json / 题目文字识别，再不行自动挑）")
    ap.add_argument("--group-by", default="", help="强制分组列（整数编码的 class/label/species/类别 等），可逗号分隔")
    ap.add_argument("--sql-file", default="", help="分析者写的 SQL 查询 JSON（{id: SQL} 或 [{id, sql}]），结果写 <out>/query_results/<id>.csv")
    ap.add_argument("--answers", default="", help="逐题作答 JSON（[{question_id, question, answer, key_numbers, method, sources, uncertainty}]）")
    ap.add_argument("--analysis-csv", default="", help="行级明细 CSV（如 query_results/<明细查询>.csv）：作为主分析表进入画像/相关/分组检验/OLS")
    ap.add_argument("--no-charts", action="store_true")
    args = ap.parse_args()
    sys.exit(run(args))


if __name__ == "__main__":
    main()
