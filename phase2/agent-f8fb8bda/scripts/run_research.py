#!/usr/bin/env python3
"""run_research.py — 深度研究（证据综合）一条命令入口

用法：
  python scripts/run_research.py                        # 默认 --input /input --out /app/output --work /app/work
  python scripts/run_research.py --input D:\\case --out D:\\out --work D:\\work [--topk 3] [--question "..."]

流程：读 case/问题 → 问题拆解（子问题+依赖）→ 检索计划 → 逐子问题检索（可复跑检索日志）
→ 证据矩阵（逐字引文+定位+方向+事实/推断+范围/局限）→ 覆盖矩阵 → 冲突比较 → 研究空白 → 结论 → 报告 + result.json。
先写骨架 result.json（status=partial），再增量覆盖为最终结果；任何异常保留已完成产物并 exit 0。
"""
import argparse
import csv
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import research_kit as K  # noqa: E402


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def _skeleton(case_id, case):
    res = {"case_id": case_id, "status": "partial", "artifacts": {}, "uncertainty": ["流程进行中：这是运行开始时写出的骨架 result.json，完成后面上的字段会被覆盖"],
           "change_log": [{"step": "skeleton", "what": "运行开始即写出骨架 result.json"}], "summary": [], "subquestions": [],
           "evidence_matrix": [], "conclusions": [], "gaps": [], "conflicts": [], "search_log": []}
    for k in K.contract_keys(case):
        if k not in res:
            res[k] = "运行中（骨架占位，完成后覆盖）"
    return res


def run(args):
    indir, outdir, workdir = os.path.abspath(args.input), os.path.abspath(args.out), os.path.abspath(args.work)
    for d in (outdir, workdir):
        os.makedirs(d, exist_ok=True)
    case, case_path = K.load_case(indir)
    case_id = str(case.get("case_id") or case.get("id") or os.path.basename(indir.rstrip("/\\")) or "case")
    res_path = os.path.join(outdir, "result.json")
    json.dump(_skeleton(case_id, case), open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    info = {"case_id": case_id, "question": "", "subquestions": [], "retrieval_plan": [], "search_log": [], "sources": [],
            "records": [], "source_failures": [], "evidence_matrix": [], "coverage": {}, "conflicts": [], "gaps": [],
            "conclusions": [], "summary": [], "artifacts": {}, "uncertainty": [], "change_log": []}
    un = info["uncertainty"]
    ch = info["change_log"]
    status = "success"
    try:
        ch.append({"step": "load", "what": "case.json：%s" % (case_path or "未找到（按目录内容继续）")})
        q = args.question or K.load_question(case, indir)
        info["question"] = q
        srcs, fails = K.load_sources(indir, case)
        info["sources"] = srcs
        info["source_failures"] = fails
        if not q:
            q = ("来源材料：%s" % (srcs[0].get("title") or srcs[0]["source_id"])) if srcs else ""
            un.append("输入未给出明确研究问题（case.json/task 都没有）：按来源首行标题生成模板式子问题，拆解粒度受限，需要人工替换为真实问题。")
        info["question"] = q
        recs = K.load_records(indir, case)
        if not recs:
            for s in srcs:
                recs.append({"record_id": "R%d" % (len(recs) + 1), "source_id": s["source_id"], "title": s.get("title", ""),
                             "year": s.get("year", ""), "population": "", "method": "", "condition": "", "outcome": "", "limitation": "", "quote": ""})
        info["records"] = recs
        ch.append({"step": "sources", "what": "读入 %d 个来源（%d 字符）、%d 条记录；失败 %d 个" % (
            len(srcs), sum(s["chars"] for s in srcs), len(recs), len(fails))})
        if not srcs:
            status = "partial"
            un.append("输入目录没有可读的来源材料（txt/md/html/pdf/json）：无法给出可回链证据，只能给出拆解与空矩阵。请确认来源放在 /input/sources 或 /input 下。")
        subqs = K.decompose(q, case, srcs)
        info["subquestions"] = subqs
        plan = K.plan_of(subqs)
        for p in plan:
            p["action"] = "在 %d 个来源中按检索词扫描全文，取 score ≥ 0.25×最高分的前 %d 个来源、每来源最匹配 1 句" % (len(srcs), args.topk)
        info["retrieval_plan"] = plan
        ch.append({"step": "decompose", "what": "拆出 %d 个子问题（含依赖）；检索计划 %d 步" % (len(subqs), len(plan))})

        if srcs:
            log, ev, cover = K.retrieve(subqs, srcs, recs, topk=args.topk)
            info["search_log"], info["evidence_matrix"], info["coverage"] = log, ev, cover
            info["conflicts"] = K.find_conflicts(subqs, ev, recs)
            info["gaps"] = K.gaps_from_coverage(subqs, ev, cover, info["conflicts"])
            info["conclusions"] = K.conclusions_of(subqs, ev, info["conflicts"], info["gaps"])
            ch.append({"step": "retrieve", "what": "证据 %d 条；冲突 %d 组；缺口 %d 项" % (len(ev), len(info["conflicts"]), len(info["gaps"]))})

        # 不确定性（写实）
        un.append("检索是词面匹配（拉丁词 + 中文 2–3 字切片），不是语义检索；同义表述、缩写、跨段论证可能漏检 —— 覆盖矩阵的 no-hit 只表示“这些检索词在给定来源中无命中”。")
        un.append("relation（supports/opposes/context）由极性词表启发式判定，type（fact/inference）按是否含数字/统计表述判定，均可能误判，需按引文人工复核。")
        un.append("不做外部联网检索：只用给定 %d 个来源，不补充材料之外的文献或数字（题面要求不抓来路不明文献、不补造引用）。" % len(srcs))
        un.append("覆盖仅限给定来源，不声称全局完整性或新颖性；研究空白由检索缺口推出，不代表领域内真实的空白分布。")
        if not recs or all(not any(r.get(k) for k in ("population", "method", "condition", "limitation")) for r in recs):
            un.append("输入未提供结构化记录字段（population/method/condition/limitation）或字段全空：冲突比较里的样本/方法/条件按“原文未写明”处理，不能判定哪方更可信。")
        for f in fails:
            un.append("来源 %s 读取失败（%s）：未纳入证据矩阵，覆盖矩阵中记为缺失来源。" % (f["path"], f["reason"]))

        # 落盘
        A = {}
        p_em = os.path.join(outdir, "evidence_matrix.csv")
        _write_csv(p_em, ["evidence_id", "subquestion_id", "source_id", "record_id", "locator", "quote", "relation", "type", "scope", "limits", "score"],
                   [[e["evidence_id"], e["subquestion_id"], e["source_id"], e["record_id"], e["locator"], e["quote"], e["relation"],
                     e["type"], e["scope"], e["limits"], e["_score"]] for e in info["evidence_matrix"]])
        A["evidence_matrix"] = p_em
        p_sl = os.path.join(outdir, "search_log.json")
        json.dump({"question": info["question"], "subquestions": info["subquestions"], "retrieval_plan": info["retrieval_plan"],
                   "log": info["search_log"], "sources": [{"source_id": s["source_id"], "chars": s["chars"], "sha": s["sha"]} for s in srcs],
                   "source_failures": fails}, open(p_sl, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        A["search_log"] = p_sl
        p_cov = os.path.join(outdir, "coverage_matrix.csv")
        sids = [s["source_id"] for s in srcs]
        _write_csv(p_cov, ["subquestion_id", "subquestion"] + sids + ["n_evidence", "n_sources_hit"],
                   [[sq["id"], sq["text"]] + [str(sum(1 for e in info["evidence_matrix"] if e["subquestion_id"] == sq["id"] and e["source_id"] == sid)) for sid in sids] +
                    [sum(1 for e in info["evidence_matrix"] if e["subquestion_id"] == sq["id"]),
                     len({e["source_id"] for e in info["evidence_matrix"] if e["subquestion_id"] == sq["id"]})] for sq in subqs])
        A["coverage_matrix"] = p_cov
        A["report"] = os.path.join(outdir, "report.md")
        A["result_json"] = res_path
        info["artifacts"] = A

        info["summary"] = ["%d 个来源 / %d 条记录；%d 个子问题；证据 %d 条；冲突 %d 组；缺口 %d 项" % (
            len(srcs), len(recs), len(subqs), len(info["evidence_matrix"]), len(info["conflicts"]), len(info["gaps"]))] + \
            ["%s：%s（证据 %s）" % (c["subquestion_id"], c["strength"], ", ".join(c["evidence_ids"]) or "无") for c in info["conclusions"]]
        ch.append({"step": "write", "what": "写出 report.md / evidence_matrix.csv / search_log.json / coverage_matrix.csv / result.json"})

        open(A["report"], "w", encoding="utf-8").write(K.build_report(case_id, case, info))
        res = K.build_result(case_id, case, info, status=status)
        res = K.merge_contract(res, case, info)
        json.dump(res, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("run_research: status=%s | sources=%d records=%d | subq=%d | evidence=%d conflicts=%d gaps=%d | %s"
              % (status, len(srcs), len(recs), len(subqs), len(info["evidence_matrix"]), len(info["conflicts"]), len(info["gaps"]), A["report"]))
        for s in info["summary"]:
            print("  - " + s)
        return 0
    except Exception as e:  # noqa: BLE001
        un.append("流程中断：%s: %s（已保留中断前产物，status=partial）" % (type(e).__name__, e))
        ch.append({"step": "error", "what": "%s: %s / %s" % (type(e).__name__, e, traceback.format_exc()[-600:].replace("\n", " "))})
        try:
            A = info["artifacts"]
            if not A.get("report"):
                A["report"] = os.path.join(outdir, "report.md")
            open(A["report"], "w", encoding="utf-8").write(K.build_report(case_id, case, info))
            info["artifacts"] = A
            res = K.build_result(case_id, case, info, status="partial")
            res = K.merge_contract(res, case, info)
            json.dump(res, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e2:  # noqa: BLE001
            print("fallback 写入失败：%s" % e2)
        print("run_research: FAILED %s: %s -> partial 产物在 %s" % (type(e).__name__, e, outdir))
        return 0


def main():
    ap = argparse.ArgumentParser(description="深度研究：问题拆解→检索→证据矩阵→覆盖/冲突/空白→结论→报告")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--topk", type=int, default=3)
    ap.add_argument("--question", default="", help="覆盖 case.json/task 里的研究问题")
    args = ap.parse_args()
    sys.exit(run(args))


if __name__ == "__main__":
    main()
