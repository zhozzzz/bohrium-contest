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
  7) v3 契约：protocol.json 先于筛选（change_log 中 protocol 在 retrieve 之前）、screening_log 覆盖全部
     （子问题×来源）且每条证据都能追到 included 行、证据矩阵含纳排理由（criteria/inclusion_reason）、
     冲突含双方来源与字段差异、缺口带 basis.scope=given_sources_only、六要点索引齐全、
     不确定性四类（冲突/偏倚/空白/无法确定项）非空、bounded_proposal 含约束与不可声称项、报告无越界表述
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


def wsnorm(t):
    """空白归一（用于“原样子串”回链）：NBSP→空格、连字符变体→'-'、去行尾连字符断词、连续空白折叠。"""
    t = (t or "").replace("\u00a0", " ").replace("\u2011", "-").replace("\u2010", "-")
    t = re.sub(r"-\s*\n\s*", "", t)
    return re.sub(r"\s+", " ", t).strip()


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
    for k in ("protocol", "screening_log", "six_point_index", "uncertainty_categories", "bounded_proposal"):
        if k not in res:
            (notes if partial else issues).append("result.json 缺 v3 字段 %s" % k)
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
    raw_ok = 0
    raw_bad = []
    rawmap = {s["source_id"]: wsnorm(s["text"]) for s in srcs}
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
        hit_raw = any(wsnorm(c) and wsnorm(c) in rawmap.get(e.get("source_id"), "") for c in cands)
        if hit:
            ok_back += 1
            if hit_raw:
                raw_ok += 1
            else:
                raw_bad.append(eid)
        else:
            bad_back.append(eid)
    n_ev = len(ev)
    rate = (ok_back / n_ev) if n_ev else 1.0
    if bad_back:
        fail("引文回链失败 %d 条：%s" % (len(bad_back), ", ".join(bad_back[:12])))
    if raw_bad:
        notes.append("%d 条引文仅归一化后匹配（空白/连字符差异，原样子串未命中）：%s" % (len(raw_bad), ", ".join(raw_bad[:12])))
    raw_rate = (raw_ok / n_ev) if n_ev else 1.0
    n_iv_mismatch = 0
    for e in ev:
        if srcs and (not e.get("criteria") or not e.get("inclusion_reason")):
            fail("%s 缺纳排理由（criteria / inclusion_reason）" % e.get("evidence_id"))
        if srcs and "IC6" not in str(e.get("criteria") or ""):
            fail("%s 的 criteria 缺 IC6（干预主体一致性）" % e.get("evidence_id"))
        iv = e.get("intervention")
        if srcs and not isinstance(iv, dict):
            fail("%s 缺 intervention 字段（target/source/status）" % e.get("evidence_id"))
        elif isinstance(iv, dict) and iv.get("status") == "mismatch":
            n_iv_mismatch += 1
            if e.get("relation") != "context":
                fail("%s 干预主体不一致（IC6/EC6）却仍是 relation=%s：不得计入 supports/opposes/sources_support" % (e.get("evidence_id"), e.get("relation")))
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
    ev_by_id = {e.get("evidence_id"): e for e in ev}
    bad_concl = []
    for c in res.get("conclusions") or []:
        okc = True
        for i in (c.get("evidence_ids") or []):
            e = ev_by_id.get(i)
            if not e or (srcs and e.get("source_id") not in src_ids) or i in bad_back:
                okc = False
        if not okc:
            bad_concl.append(c.get("subquestion_id"))
    if bad_concl:
        fail("这些结论引用的证据未回链或来源不在给定清单：%s" % ", ".join(str(x) for x in bad_concl))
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
        for f in ("differences", "conflict_basis", "which_more_credible", "sources_support", "sources_oppose", "handling"):
            if f not in c:
                fail("冲突 %s 缺字段 %s（需并列双方来源、字段差异与哪方更可信）" % (c.get("subquestion_id"), f))
        if not c.get("explanation"):
            fail("冲突 %s 缺 explanation" % c.get("subquestion_id"))
        # v3.1 IC6：sources_support 中不得有“主干预与目标不一致”的来源
        ic_rows = (res.get("intervention_consistency") or {}).get("rows") or []
        bad_sup = sorted({sid for sid in (c.get("sources_support") or [])
                          if any(r.get("subquestion_id") == c.get("subquestion_id") and r.get("source_id") == sid and r.get("status") == "mismatch" for r in ic_rows)})
        if bad_sup:
            fail("冲突 %s 的 sources_support 含干预主体不一致来源：%s（IC6/EC6 违规，应降级为 context）" % (c.get("subquestion_id"), bad_sup))
        for i in (c.get("supports") or []):
            e = ev_by_id.get(i)
            if e and isinstance(e.get("intervention"), dict) and e["intervention"].get("status") == "mismatch":
                fail("冲突 %s 的 supports 含干预主体不一致证据 %s" % (c.get("subquestion_id"), i))
    if not (res.get("gaps") or []):
        (notes if partial else issues).append("研究空白 gaps 为空（partial 时属预期；成功态必须由检索缺口推出）")
    for i, g in enumerate(res.get("gaps") or []):
        b0 = g.get("basis")
        if not isinstance(b0, dict) or b0.get("scope") != "given_sources_only":
            fail("gaps[%d] 缺 basis.scope=given_sources_only（研究空白必须标明是给定来源内的检索缺口）" % i)
        if not g.get("what_would_resolve"):
            fail("gaps[%d] 缺 what_would_resolve（需何种材料/研究才能回答）" % i)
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

    # ---- v3：前瞻性协议、筛选记录、六要点、四类不确定性、有界方案
    prot = res.get("protocol") or {}
    prot_p = art.get("protocol") or os.path.join(out, "protocol.json")
    if not os.path.exists(prot_p) or os.path.getsize(prot_p) == 0:
        (notes if partial else issues).append("产物缺失或为空：protocol -> %s" % prot_p)
    else:
        try:
            prot = json.load(open(prot_p, encoding="utf-8")) or prot
        except Exception:  # noqa: BLE001
            fail("protocol.json 不是合法 JSON")
    for f in ("protocol_id", "inclusion_criteria", "exclusion_criteria", "stopping_rules", "decision_rules", "scope", "claims"):
        if not prot.get(f):
            fail("protocol 缺字段或为空：%s" % f)
    if prot.get("registered_before_screening") is not True:
        fail("protocol.registered_before_screening 不为 true（协议必须是前瞻性的）")
    steps = [c.get("step") for c in (res.get("change_log") or []) if isinstance(c, dict)]
    if "protocol" in steps and "retrieve" in steps and steps.index("protocol") > steps.index("retrieve"):
        fail("顺序错误：change_log 中 protocol 在 retrieve 之后（必须先落协议再筛选/检索）")
    if srcs and prot.get("scope", {}).get("sources_in_scope") and set(prot["scope"]["sources_in_scope"]) != {s["source_id"] for s in srcs}:
        fail("protocol.scope.sources_in_scope 与来源清单不一致")

    p_slog = art.get("screening_log") or os.path.join(out, "screening_log.json")
    scr = res.get("screening_log") or []
    if not scr and os.path.exists(p_slog):
        try:
            scr = (json.load(open(p_slog, encoding="utf-8")) or {}).get("rows") or []
        except Exception:  # noqa: BLE001
            fail("screening_log.json 不是合法 JSON")
    n_scr_inc = 0
    n_scr_ctx = 0
    if not scr:
        (notes if partial else issues).append("screening_log 为空：应在 protocol 之后记录每条（子问题×来源）的入选/排除决定")
    else:
        allowed_exc = {"NO_DISCRIMINATIVE_TERM", "BELOW_THRESHOLD", "TOPK_CAP", "NO_ELIGIBLE_SENTENCE",
                       "READ_FAILED", "DUPLICATE_SOURCE"}
        seen = set()
        inc_ids = {}
        ctx_ids = {}
        prot_id = prot.get("protocol_id")
        for r in scr:
            for f in ("protocol_id", "subquestion_id", "source_id", "decision", "reason_code"):
                if not r.get(f):
                    fail("screening_log 行缺字段 %s：%s" % (f, r))
            if prot_id and r.get("protocol_id") != prot_id:
                fail("screening_log 行的 protocol_id 与协议不一致：%s" % r.get("protocol_id"))
            if r.get("decision") not in ("included", "excluded", "context_only"):
                fail("screening_log decision 非法：%s" % r.get("decision"))
            if r.get("decision") == "included":
                n_scr_inc += 1
                if r.get("reason_code") != "SELECTED":
                    fail("included 行 reason_code 应为 SELECTED：%s" % r)
                inc_ids[r.get("evidence_id")] = r
            elif r.get("decision") == "context_only":
                n_scr_ctx += 1
                if r.get("reason_code") != "INTERVENTION_MISMATCH":
                    fail("context_only 行 reason_code 应为 INTERVENTION_MISMATCH：%s" % r)
                ctx_ids[r.get("evidence_id")] = r
            elif r.get("reason_code") not in allowed_exc:
                fail("excluded 行 reason_code 非法：%s" % r.get("reason_code"))
            seen.add((r.get("subquestion_id"), r.get("source_id")))
        if sub_ids and srcs:
            miss_cells = ["%s×%s" % (sid, s["source_id"]) for sid in sorted(sub_ids) for s in srcs if (sid, s["source_id"]) not in seen]
            if miss_cells:
                fail("screening_log 缺（子问题×来源）记录 %d 条：%s" % (len(miss_cells), ", ".join(miss_cells[:10])))
        for e in ev:
            r = inc_ids.get(e.get("evidence_id")) or ctx_ids.get(e.get("evidence_id"))
            if not r:
                fail("证据 %s 在 screening_log 中没有 included/context_only 记录（证据必须经协议筛选）" % e.get("evidence_id"))
            elif r.get("source_id") != e.get("source_id") or r.get("subquestion_id") != e.get("subquestion_id"):
                fail("证据 %s 与 screening_log 行的来源/子问题不一致" % e.get("evidence_id"))
        for eid, r in inc_ids.items():
            if eid not in ev_ids:
                fail("screening_log included 行指向不存在的证据 id：%s" % eid)
        for eid, r in ctx_ids.items():
            if eid not in ev_ids:
                fail("screening_log context_only 行指向不存在的证据 id：%s" % eid)

    six = res.get("six_point_index") or []
    need6 = {"问题拆解", "检索覆盖", "证据回链", "冲突证据", "综合结论", "研究空白"}
    names = {sp.get("point") for sp in six if isinstance(sp, dict)}
    if names != need6:
        fail("six_point_index 未对齐六要点：缺 %s；多 %s" % (sorted(need6 - names), sorted(names - need6)))
    for sp in six:
        for f in ("where_report", "where_result", "detail"):
            if not sp.get(f):
                fail("six_point_index[%s] 缺 %s" % (sp.get("point"), f))
        if not isinstance(sp.get("count"), int):
            fail("six_point_index[%s].count 应为整数" % sp.get("point"))

    uc = res.get("uncertainty_categories") or {}
    for key, cn in (("conflict", "冲突"), ("bias", "偏倚"), ("gap", "空白"), ("undetermined", "无法确定项")):
        if not isinstance(uc.get(key), list) or not uc.get(key):
            fail("uncertainty_categories.%s（%s）为空：四类不确定性都要有内容" % (key, cn))

    bp = res.get("bounded_proposal") or {}
    if not bp.get("bounded_recommendation"):
        fail("bounded_proposal 缺 bounded_recommendation")
    for f in ("constraints", "conditions", "what_can_be_stated", "what_cannot_be_stated", "requires_evidence", "claims_not_made"):
        if not isinstance(bp.get(f), list):
            fail("bounded_proposal 缺列表字段 %s" % f)
    for w in ("global completeness", "novelty", "completed experiments"):
        if w not in (bp.get("claims_not_made") or []):
            fail("bounded_proposal.claims_not_made 未包含 %s（不得声称全局完整性/新颖性/已完成实验）" % w)
    if not bp.get("constraints"):
        fail("bounded_proposal.constraints 为空（需写明证据范围等约束）")

    # 报告
    rep = ""
    if art.get("report") and os.path.exists(art["report"]):
        rep = open(art["report"], encoding="utf-8").read()
    for sec in ("## 0. 前瞻性协议", "## 1. 研究问题与拆解", "## 2. 检索计划与可复跑检索记录", "## 3. 证据矩阵", "## 4. 覆盖矩阵与检索缺口",
                "## 5. 冲突证据比较", "## 6. 综合结论", "### 6.1 受证据边界约束的方案与条件", "## 7. 研究空白", "## 8. 事实、推断与不确定", "## 9. 局限与不确定性", "## 10. 复现"):
        if sec not in rep and not partial:
            fail("report.md 缺章节 %s" % sec)
    for w in ("六要点与产物对照", "四类不确定性", "bounded proposal", "screening_log", "干预主体一致性（IC6 / EC6）"):
        if w not in rep and not partial:
            fail("report.md 缺关键内容：%s" % w)
    for pt in need6:
        if ("| %s |" % pt) not in rep and not partial:
            fail("report.md 的六要点对照表缺要点 %s" % pt)
    for w in ("全球最全", "全面覆盖", "首次证明", "创新性已证实", "领域空白已确认", "系统性涵盖所有", "所有相关文献"):
        if w in rep:
            fail("report.md 出现越界表述：%s（不得声称全局完整性/新颖性）" % w)
    missing_ids = [eid for eid in ev_ids if eid and ("| %s |" % eid) not in rep]
    if missing_ids and not partial:
        fail("报告证据矩阵表缺 %d 条证据 id：%s" % (len(missing_ids), ", ".join(missing_ids[:10])))
    urls = re.findall(r"https?://[^\s)>\]]+", rep)
    extra = [u for u in urls if u not in " ".join(s["text"] for s in srcs)]
    if extra:
        notes.append("报告出现材料之外的链接 %d 个（应为 0 或仅示例链接）：%s" % (len(extra), extra[:3]))

    out_obj = {"ok": not issues, "issues": issues, "notes": notes, "backlink_rate": round(rate, 4), "n_evidence": n_ev,
               "n_backlinked": ok_back, "backlink_failed": bad_back, "raw_backlink_rate": round(raw_rate, 4), "raw_not_hit": raw_bad,
               "n_conclusions": len(res.get("conclusions") or []), "missing_citations": miss, "bad_conclusions": bad_concl,
               "n_conflicts": len(res.get("conflicts") or []), "n_gaps": len(res.get("gaps") or []),
               "n_screening_rows": len(scr), "n_screening_included": n_scr_inc, "n_screening_context_only": n_scr_ctx,
               "n_intervention_mismatch": len([r for r in ((res.get("intervention_consistency") or {}).get("rows") or []) if r.get("status") == "mismatch"]),
               "six_points": sorted(names), "protocol_id": prot.get("protocol_id"),
               "uncertainty_categories": sorted((uc or {}).keys()),
               "bounded_proposal_constraints": len((bp or {}).get("constraints") or [])}
    json.dump(out_obj, open(os.path.join(out, "check_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not args.quiet:
        for n in notes:
            print("  · " + n)
        for m in issues:
            print("  ✗ " + m)
        tag = "PASS" if not issues and not partial else ("PARTIAL" if not issues else "FAIL")
        print("CHECK %s（%d 问题）| 回链 %d/%d = %.3f（原样子串 %.3f）| 结论 %d | 冲突 %d | 缺口 %d | 筛选 %d 行（included %d / context_only %d）| IC6 mismatch %d | 六要点 %d/6 -> %s" % (
            tag, len(issues), ok_back, n_ev, rate, raw_rate, len(res.get("conclusions") or []), len(res.get("conflicts") or []),
            len(res.get("gaps") or []), len(scr), n_scr_inc, n_scr_ctx,
            len([r for r in ((res.get("intervention_consistency") or {}).get("rows") or []) if r.get("status") == "mismatch"]),
            len(names & need6), os.path.join(out, "check_report.json")))
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
