#!/usr/bin/env python3
"""graph_validate.py — 图谱机器校验：schema/证据回查/词表/对齐/冲突。

用法: python3 graph_validate.py graph.json <语料目录(含各文全文txt)> --vocab references/relations.csv --out report.json

graph.json: {"nodes":[{"id","name","type","aliases":[],"source_doc","evidence_quote","loc"}],
             "edges":[{"id","subject","predicate","object","qualifier","source_doc",
                        "evidence_quote","evidence_type":"direct|indirect","confidence"}]}
检查:
  schema        必填字段与类型枚举（node.type ∈ 受控实体类型；edge.evidence_type ∈ direct/indirect）;
  verbatim      evidence_quote 逐字命中其 source_doc 对应文本（空白归一）;
  relation      predicate 在受控词表内；
  entity_real   节点 name 或 alias 须出现在其 source_doc 文本中（防模型凭常识补全）;
  direction     subject/object 均须存在于节点表（引用完整性）;
  conflict      同一 (subject,predicate) 在不同文档中 object 矛盾 → 冲突清单（不擅自裁决）;
  merge_check   规范化名归一后多节点同形 → 合并候选（附依据）。
"""
import argparse
import json
import os
import re
from collections import Counter, defaultdict

ENTITY_TYPES = {"researcher", "method", "material", "task", "dataset", "metric", "conclusion", "concept", "tool", "institution"}


def norm_name(s):
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", (s or "").lower())


def load_corpus(root):
    corpus = {}
    if not os.path.isdir(root):
        return corpus
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if fn.lower().endswith((".txt", ".md")):
                p = os.path.join(dp, fn)
                corpus[os.path.splitext(fn)[0]] = " ".join(open(p, encoding="utf-8", errors="replace").read().split())
    return corpus


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("graph_json")
    ap.add_argument("corpus_dir")
    ap.add_argument("--vocab", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    g = json.load(open(args.graph_json, encoding="utf-8"))
    corpus = load_corpus(args.corpus_dir)
    vocab = {l.split(",")[0].strip().lower() for l in open(args.vocab, encoding="utf-8") if l.strip()}

    nodes = g.get("nodes", [])
    edges = g.get("edges", [])
    issues = []
    node_ids = set()
    name2id = defaultdict(list)
    for n in nodes:
        nid = n.get("id")
        node_ids.add(nid)
        if not nid or not n.get("name") or not n.get("type"):
            issues.append({"kind": "schema", "node": nid, "detail": "节点缺 id/name/type"})
        elif n["type"] not in ENTITY_TYPES:
            issues.append({"kind": "schema", "node": nid, "detail": f"type {n['type']} 不在受控类型 {sorted(ENTITY_TYPES)}"})
        name2id[norm_name(n.get("name"))].append(nid)
        for a in n.get("aliases", []):
            name2id[norm_name(a)].append(nid)
        # entity_real
        doc = n.get("source_doc")
        txt = corpus.get(doc)
        if txt is not None:
            names = [n.get("name", "")] + n.get("aliases", [])
            if not any(nm and norm_name(nm) in norm_name(txt) for nm in names):
                issues.append({"kind": "entity_real", "node": nid,
                               "detail": f"名称与别名均未在 {doc} 中出现，疑似常识补全"})
        # verbatim node evidence（弱校验：节点证据可空）
        eq = " ".join((n.get("evidence_quote") or "").split())
        if eq and txt is not None and eq not in txt:
            issues.append({"kind": "verbatim", "node": nid, "detail": "节点证据片段非逐字子串"})

    pair_objs = defaultdict(set)
    for e in edges:
        eid = e.get("id", "?")
        for role in ("subject", "object"):
            if e.get(role) not in node_ids:
                issues.append({"kind": "direction", "edge": eid,
                               "detail": f"{role}={e.get(role)} 不在节点表"})
        pred = (e.get("predicate") or "").lower()
        if pred not in vocab:
            issues.append({"kind": "relation", "edge": eid,
                           "detail": f"predicate「{e.get('predicate')}」不在受控词表"})
        if e.get("evidence_type") not in ("direct", "indirect"):
            issues.append({"kind": "schema", "edge": eid, "detail": "evidence_type 须为 direct/indirect"})
        doc = e.get("source_doc")
        txt = corpus.get(doc)
        eq = " ".join((e.get("evidence_quote") or "").split())
        if not eq:
            issues.append({"kind": "verbatim", "edge": eid, "detail": "边证据为空"})
        elif txt is None:
            issues.append({"kind": "verbatim", "edge": eid, "detail": f"source_doc {doc} 不在语料目录，无法回查"})
        elif eq not in txt:
            issues.append({"kind": "verbatim", "edge": eid,
                           "detail": "边证据片段非逐字子串，禁止改写原文"})
        if e.get("subject") and e.get("object"):
            pair_objs[(e["subject"], pred)].add((e["object"], doc))

    # conflict: same (subject,predicate), multiple objects from different docs
    conflicts = []
    for (subj, pred), objs in pair_objs.items():
        distinct = defaultdict(set)
        for obj, doc in objs:
            distinct[obj].add(doc)
        if len(distinct) > 1:
            conflicts.append({"subject": subj, "predicate": pred,
                              "objects": sorted(distinct.keys()),
                              "note": "不同文献给出不同对象，列入冲突清单，不擅自裁决"})
    if conflicts:
        issues.append({"kind": "conflict", "detail": f"{len(conflicts)} 组 (subject,predicate) 存在跨文献冲突", "items": conflicts})

    # merge candidates
    merges = [{"normalized": k, "node_ids": v, "basis": "规范化名归一相同"}
              for k, v in name2id.items() if k and len(set(v)) > 1]
    if merges:
        issues.append({"kind": "merge_candidate", "detail": f"{len(merges)} 组合并候选", "items": merges[:20]})

    out = {"nodes": len(nodes), "edges": len(edges),
           "by_kind": dict(Counter(i["kind"] for i in issues)),
           "issues": issues,
           "pass_rate": round(max(0.0, 1 - sum(1 for i in issues if i["kind"] in ("verbatim", "relation", "direction", "entity_real")) / max(1, len(edges))), 3),
           "needs_human": [i for i in issues if i["kind"] in ("verbatim", "relation", "entity_real", "conflict")]}
    _write(args.out, out)
    print(f"nodes={len(nodes)} edges={len(edges)} issue_kinds={out['by_kind']} pass={out['pass_rate']}")


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
