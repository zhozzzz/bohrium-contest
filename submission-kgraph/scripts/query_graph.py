#!/usr/bin/env python3
"""query_graph.py — 图谱查询：按实体/关系/文档取子图，全部结果带证据。

用法: python3 query_graph.py graph.json <查询文件 queries.json> --out answers.json

queries.json: [{"id","question","type":"entity|relation|document|path2","param":"..."}]
  entity    param=实体名或id → 其一跳邻居子图（入+出），每边带证据与置信度;
  relation  param=关系词 → 该关系类型的全部边（示例至多 20 条）;
  document  param=文档名 → 该文档贡献的全部节点与边;
  path2     param="A::B" → A 到 B 的两跳路径（A→X→B），每段带证据;
无法回答的查询如实标 answerable:false + 原因（实体不存在/无路径/关系无实例）。
"""
import argparse
import json
import os


def neighbors(g, key):
    ids = {n["id"] for n in g["nodes"]}
    name2id = {}
    for n in g["nodes"]:
        name2id.setdefault(n["name"], n["id"])  # 先出现者优先（重复节点是待合并状态，validate 会列出）
        for a in n.get("aliases", []):
            name2id.setdefault(a, n["id"])
    nid = key if key in ids else name2id.get(key)
    if not nid:
        return None
    out_edges = [e for e in g["edges"] if e["subject"] == nid]
    in_edges = [e for e in g["edges"] if e["object"] == nid]
    return {"entity": nid,
            "out": [{"predicate": e["predicate"], "to": e["object"],
                     "evidence": (e.get("evidence_quote") or "")[:120],
                     "source": e.get("source_doc"), "confidence": e.get("confidence")} for e in out_edges],
            "in": [{"predicate": e["predicate"], "from": e["subject"],
                    "evidence": (e.get("evidence_quote") or "")[:120],
                    "source": e.get("source_doc"), "confidence": e.get("confidence")} for e in in_edges]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("graph_json")
    ap.add_argument("queries_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    g = json.load(open(args.graph_json, encoding="utf-8"))
    queries = json.load(open(args.queries_json, encoding="utf-8"))
    answers = []
    for q in queries:
        qt, param = q.get("type"), q.get("param", "")
        ans = {"id": q.get("id"), "question": q.get("question"), "type": qt}
        if qt == "entity":
            r = neighbors(g, param)
            if not r:
                ans.update(answerable=False, reason=f"实体「{param}」不在图谱中（含别名检索）")
            else:
                ans.update(answerable=True, **r)
        elif qt == "relation":
            hits = [e for e in g["edges"] if e.get("predicate") == param][:20]
            ans.update(answerable=bool(hits),
                       reason=None if hits else f"关系「{param}」无实例",
                       edges=[{k: e.get(k) for k in ("subject", "predicate", "object", "source_doc", "confidence")} for e in hits])
        elif qt == "document":
            ns = [n["id"] for n in g["nodes"] if n.get("source_doc") == param]
            es = [e for e in g["edges"] if e.get("source_doc") == param]
            ans.update(answerable=bool(ns or es), nodes=len(ns), edges=len(es),
                       reason=None if (ns or es) else f"文档「{param}」无贡献记录",
                       edge_list=[{k: e.get(k) for k in ("id", "subject", "predicate", "object")} for e in es[:30]])
        elif qt == "path2":
            a, _, b = param.partition("::")
            na, nb = neighbors(g, a), neighbors(g, b)
            if not na or not nb:
                ans.update(answerable=False, reason="路径端点实体不存在")
            else:
                mids = {x["to"] for x in na["out"]} & {x["from"] for x in nb["in"]}
                paths = []
                for m in mids:
                    e1 = next(e for e in g["edges"] if e["subject"] == na["entity"] and e["object"] == m)
                    e2 = next(e for e in g["edges"] if e["subject"] == m and e["object"] == nb["entity"])
                    paths.append({"via": m,
                                  "step1": {"predicate": e1["predicate"], "evidence": (e1.get("evidence_quote") or "")[:120]},
                                  "step2": {"predicate": e2["predicate"], "evidence": (e2.get("evidence_quote") or "")[:120]}})
                ans.update(answerable=bool(paths), reason=None if paths else "两跳内无路径",
                           paths=paths[:10])
        else:
            ans.update(answerable=False, reason=f"未知查询类型 {qt}")
        answers.append(ans)
    out = {"answers": answers,
           "stats": {"total": len(answers),
                     "answerable": sum(1 for a in answers if a.get("answerable"))}}
    _write(args.out, out)
    print(f"queries={out['stats']['total']} answerable={out['stats']['answerable']}")


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
