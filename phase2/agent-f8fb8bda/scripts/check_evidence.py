#!/usr/bin/env python3
"""check_evidence.py — 证据回链与契约自查

用法：python scripts/check_evidence.py --out /app/output [--input /input] [--quiet]
核对：
  1) 每条 evidence.quote 归一化后能在其 source_id 的原文里逐字找到（backlink_rate 应为 1.0；截断引文按“…”前最长片段校验）
  2) 引文非空；relation ∈ {supports,opposes,context}；type ∈ {fact,inference}；locator 非空；subquestion_id 存在
  3) 每条结论都挂了有效证据 id（strength=none 的“无证据”结论除外）
  4) 冲突组双方 id 有效且方向对应；缺口≥1；覆盖矩阵行=子问题、列=来源
  5) 证据来源都在 sources 清单内（无凭空来源）；报告含 10 节且证据 id 全部出现在报告中
  6) result.json 的 output_contract 字段齐全、产物文件存在
退出码 0=PASS/PARTIAL，1=FAIL；结果写 <out>/check_report.json
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import research_kit as K  # noqa: E402


def norm(t):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", (t or "").lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    out, indir = args.out, args.input
    issues, notes = [], []
    fail = issues.append

    p_res = os.path.join(out, "result.json")
    if not os.path.exists(p_res):
        print("CHECK FAIL: 缺 result.json")
        return 1
    res = json.load(open(p_res, encoding="utf-8"))
    partial = res.get("status") == "partial"
    for k in ("case_id", "status", "artifacts", "uncertainty", "subquestions", "evidence_matrix", "conclusions"):
        if k not in res:
            fail("result.json 缺字段 %s" % k)
    art = res.get("artifacts") or {}
    for k in ("report", "evidence_matrix", "search_log", "coverage_matrix"):
        p = art.get(k)
        if not p or not os.path.exists(p) or os.path.getsize(p) == 0:
            (notes if partial else issues).append("产物缺失或为空：%s -> %s" % (k, p))

    case, _ = K.load_case(indir)
    if case.get("case_id") and str(case.get("case_id")) != str(res.get("case_id")):
        fail("case_id 不一致：result=%s case=%s" % (res.get("case_id"), case.get("case_id")))
    for k in K.contract_keys(case):
        if k not in res:
            fail("result.json 缺 output_contract 字段 %s" % k)

    # 读原文做回链
    srcs, _fails = K.load_sources(indir, case)
    srcmap = {s["source_id"]: norm(s["text"]) for s in srcs}
    ev = res.get("evidence_matrix") or []
    sub_ids = {s.get("id") for s in (res.get("subquestions") or []) if isinstance(s, dict)}
    src_ids = {s["source_id"] for s in srcs} if srcs else {e.get("source_id") for e in ev}
    bad_back = []
    ok_back = 0
    for e in ev:
        eid = e.get("evidence_id")
        for f in ("subquestion_id", "source_id", "locator", "quote", "relation", "type"):
            if not e.get(f):
                fail("%s 缺字段 %s" % (eid, f))
        if e.get("relation") not in ("supports", "opposes", "context"):
            fail("%s relation 非法：%s" % (eid, e.get("relation")))
        if e.get("type") not in ("fact", "inference"):
            fail("%s type 非法：%s" % (eid, e.get("type")))
        if sub_ids and e.get("subquestion_id") not in sub_ids:
            fail("%s subquestion_id 不存在：%s" % (eid, e.get("subquestion_id")))
        if srcs and e.get("source_id") not in src_ids:
            fail("%s source_id 不在来源清单：%s" % (eid, e.get("source_id")))
        q = (e.get("quote") or "").strip()
        if q.endswith("…"):
            q = q.rstrip("…").strip()
        cands = [q]
        if " … " in q:
            cands = [q.split(" … ")[0].strip(), q]
        body = srcmap.get(e.get("source_id"), "")
        if not srcs:
            continue
        hit = any(norm(c) and norm(c) in body for c in cands)
        if hit:
            ok_back += 1
        else:
            bad_back.append(eid)
    n_ev = len(ev)
    rate = (ok_back / n_ev) if n_ev else 1.0
    if bad_back:
        fail("引文回链失败 %d 条：%s" % (len(bad_back), ", ".join(bad_back[:12])))
    if ev and not srcs:
        notes.append("输入目录没有可读来源原文，跳过逐字回链（需人工核对）")

    # 结论 → 证据
    ev_ids = {e.get("evidence_id") for e in ev}
    miss = []
    for c in res.get("conclusions") or []:
        ids = c.get("evidence_ids") or []
        if c.get("strength") != "none" and not ids:
            miss.append(c.get("subquestion_id"))
        for i in ids:
            if i not in ev_ids:
                fail("结论 %s 引用了不存在的证据 id：%s" % (c.get("subquestion_id"), i))
    if miss:
        fail("这些结论没有挂证据：%s" % ", ".join(miss))
    if len(res.get("conclusions") or []) != len(res.get("subquestions") or []):
        notes.append("结论数 %d ≠ 子问题数 %d" % (len(res.get("conclusions") or []), len(res.get("subquestions") or [])))

    for c in res.get("conflicts") or []:
        for i in (c.get("supports") or []) + (c.get("opposes") or []):
            if i not in ev_ids:
                fail("冲突 %s 引用不存在的证据 id：%s" % (c.get("subquestion_id"), i))
        if not c.get("supports") or not c.get("opposes"):
            fail("冲突组 %s 只有单边证据" % c.get("subquestion_id"))
        for r in c.get("rows") or []:
            if r.get("evidence_id") not in ev_ids:
                fail("冲突比较表引用不存在的证据 id：%s" % r.get("evidence_id"))
    if not (res.get("gaps") or []):
        (notes if partial else issues).append("研究空白 gaps 为空（partial 时属预期；成功态必须由检索缺口推出）")
    cov = res.get("coverage") or {}
    for sid in sub_ids:
        if cov and sid not in cov:
            fail("覆盖矩阵缺子问题 %s" % sid)
    if srcs:
        for sq, row in cov.items():
            for s in srcs:
                if s["source_id"] not in row:
                    fail("覆盖矩阵 %s 缺来源列 %s" % (sq, s["source_id"]))
                    break

    # 报告
    rep = ""
    if art.get("report") and os.path.exists(art["report"]):
        rep = open(art["report"], encoding="utf-8").read()
    for sec in ("## 1. 研究问题与拆解", "## 2. 检索计划与可复跑检索记录", "## 3. 证据矩阵", "## 4. 覆盖矩阵与检索缺口",
                "## 5. 冲突证据比较", "## 6. 综合结论", "## 7. 研究空白", "## 8. 事实、推断与不确定", "## 9. 局限与不确定性", "## 10. 复现"):
        if sec not in rep and not partial:
            fail("report.md 缺章节 %s" % sec)
    missing_ids = [eid for eid in ev_ids if eid and ("| %s |" % eid) not in rep]
    if missing_ids and not partial:
        fail("报告证据矩阵表缺 %d 条证据 id：%s" % (len(missing_ids), ", ".join(missing_ids[:10])))
    urls = re.findall(r"https?://[^\s)>\]]+", rep)
    extra = [u for u in urls if u not in " ".join(s["text"] for s in srcs)]
    if extra:
        notes.append("报告出现材料之外的链接 %d 个（应为 0 或仅示例链接）：%s" % (len(extra), extra[:3]))

    out_obj = {"ok": not issues, "issues": issues, "notes": notes, "backlink_rate": round(rate, 4), "n_evidence": n_ev,
               "n_backlinked": ok_back, "backlink_failed": bad_back, "n_conclusions": len(res.get("conclusions") or []),
               "missing_citations": miss, "n_conflicts": len(res.get("conflicts") or []), "n_gaps": len(res.get("gaps") or [])}
    json.dump(out_obj, open(os.path.join(out, "check_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not args.quiet:
        for n in notes:
            print("  · " + n)
        for m in issues:
            print("  ✗ " + m)
        tag = "PASS" if not issues and not partial else ("PARTIAL" if not issues else "FAIL")
        print("CHECK %s（%d 问题）| 回链 %d/%d = %.3f | 结论 %d | 冲突 %d | 缺口 %d -> %s" % (
            tag, len(issues), ok_back, n_ev, rate, len(res.get("conclusions") or []), len(res.get("conflicts") or []),
            len(res.get("gaps") or []), os.path.join(out, "check_report.json")))
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
