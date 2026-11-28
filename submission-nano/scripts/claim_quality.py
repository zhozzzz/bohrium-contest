#!/usr/bin/env python3
"""claim_quality.py — 断言质量机器校验：粒度/证据/主体/关系词表/来源链/去重。

用法: python3 claim_quality.py claims.json <材料文本或PDF抽取文本> --vocab references/relations.csv --source source.json --out report.json

claims.json 每条形如:
{"id","subject","predicate","object","qualifier"(条件/范围,可空),
 "assertion"(自然语言句),"evidence_quote"(原文逐字片段),
 "evidence_loc":{"page","block"|"section"},"evidence_type":"direct|indirect",
 "confidence":"high|medium|low","confidence_basis"}

检查（全部可解释，宁误报不瞒报）:
  granularity   断言句含并列连词接两个独立事实（并且/同时/此外/and also/both...and）→ 过宽;
  verbatim      evidence_quote 必须是材料文本的逐字子串（空白归一后），否则标"证据无法回查";
  sufficiency   主体(subject)与核心对象(object 前 40 字符)须出现在 evidence_quote 中;
  relation      predicate 必须在受控词表内（TSV 第一列），否则标"关系类型错误候选";
  provenance    来源链字段（source.title/year + 作者任一 + evidence_loc.page）齐全才 high;
  duplicate     归一化断言（去标点小写）重复 → 合并候选;
  qualifier_risk 断言含程度/范围词（全部/首次/显著/最优）而 qualifier 为空 → 提示补限定。
"""
import argparse
import json
import os
import re

CONJ_RE = re.compile(r"(并且|同时|此外|而且|另外|还|both\s+\w+\s+and|and\s+also|as well as|此外还)", re.I)
EXTREME_RE = re.compile(r"(全部|首次|显著|最优|最先进|state-of-the-art|first|all|always|never|significantly\s+better)", re.I)


def norm_ws(s):
    return " ".join((s or "").split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims_json")
    ap.add_argument("material_text")
    ap.add_argument("--vocab", required=True)
    ap.add_argument("--source", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    claims = json.load(open(args.claims_json, encoding="utf-8"))
    mat = open(args.material_text, encoding="utf-8", errors="replace").read() if os.path.exists(args.material_text) else ""
    mat_n = norm_ws(mat)
    vocab = set()
    for line in open(args.vocab, encoding="utf-8"):
        w = line.split(",")[0].strip()
        if w:
            vocab.add(w.lower())
    src = json.load(open(args.source, encoding="utf-8")) if args.source and os.path.exists(args.source) else {}

    issues, seen = [], {}
    for c in claims:
        cid = c.get("id", "?")
        # granularity
        a = c.get("assertion", "")
        m = CONJ_RE.search(a)
        if m and c.get("evidence_type") != "indirect":
            issues.append({"claim": cid, "kind": "granularity",
                           "detail": f"含并列连接「{m.group(0)}」，疑似塞入两条事实，应拆分"})
        # verbatim
        eq = norm_ws(c.get("evidence_quote", ""))
        if not eq:
            issues.append({"claim": cid, "kind": "verbatim", "detail": "证据片段为空"})
        elif norm_ws(eq) not in mat_n:
            issues.append({"claim": cid, "kind": "verbatim",
                           "detail": f"证据片段不是材料逐字子串（前50字：{eq[:50]}…），禁止改写原文"})
        # sufficiency
        subj = norm_ws(c.get("subject", ""))
        obj = norm_ws(c.get("object", ""))[:40]
        if eq and eq in mat_n:
            if subj and subj not in eq:
                issues.append({"claim": cid, "kind": "sufficiency",
                               "detail": f"主体「{subj}」不在证据片段中，证据可能不支撑该断言"})
            if obj and obj not in eq:
                issues.append({"claim": cid, "kind": "sufficiency",
                               "detail": f"对象「{obj}」不在证据片段中，核对主体是否混淆"})
        # relation vocab
        pred = (c.get("predicate") or "").lower()
        if pred and pred not in vocab:
            issues.append({"claim": cid, "kind": "relation",
                           "detail": f"关系「{c.get('predicate')}」不在受控词表，映射到最近词表项或新增需说明"})
        # provenance
        miss = []
        if not src.get("title"):
            miss.append("source.title")
        if not src.get("year"):
            miss.append("source.year")
        if not src.get("authors"):
            miss.append("source.authors")
        loc = c.get("evidence_loc") or {}
        if not loc.get("page"):
            miss.append("evidence_loc.page")
        if miss:
            issues.append({"claim": cid, "kind": "provenance",
                           "detail": "来源链缺 " + ", ".join(miss)})
        # qualifier risk
        if EXTREME_RE.search(a) and not c.get("qualifier"):
            issues.append({"claim": cid, "kind": "qualifier_risk",
                           "detail": "断言含全称/最优表述但 qualifier 为空，补适用条件或降格"})
        # duplicate
        key = re.sub(r"[^\w\u4e00-\u9fff]+", "", a.lower())
        if key in seen:
            issues.append({"claim": cid, "kind": "duplicate",
                           "detail": f"与 {seen[key]} 归一化后重复，考虑合并"})
        else:
            seen[key] = cid

    from collections import Counter
    out = {"total_claims": len(claims), "issues": issues,
           "by_kind": dict(Counter(i["kind"] for i in issues)),
           "pass_rate": round(max(0.0, 1 - len(issues) / max(1, len(claims))), 3),
           "needs_human": [i for i in issues if i["kind"] in ("verbatim", "sufficiency", "relation")]}
    _write(args.out, out)
    print(f"claims={len(claims)} issues={len(issues)} kinds={out['by_kind']} pass={out['pass_rate']}")


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
