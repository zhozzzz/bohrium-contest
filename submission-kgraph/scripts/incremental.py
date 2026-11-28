#!/usr/bin/env python3
"""incremental.py — 增量更新：新论文图谱并入既有图谱，保留既有编号。

用法: python3 incremental.py base_graph.json new_graph.json --out merged.json --report merge_report.json

规则:
  - 新节点 id 冲突时自动重编（N001→Nxxx），既有节点 id 永不改变;
  - 对齐：name 或 alias 规范化相同 → 合并为新节点的 alias，edge 端点重指（merge 记录依据）;
  - 冲突：同 (subject,predicate) 不同 object 且来自不同文档 → 保留双边，标 conflict，不裁决;
  - 输出 added_nodes/added_edges/merged_nodes/conflicts 四类清单。
"""
import argparse
import json
import os
import re


def norm(s):
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", (s or "").lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base_graph")
    ap.add_argument("new_graph")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    args = ap.parse_args()
    base = json.load(open(args.base_graph, encoding="utf-8"))
    new = json.load(open(args.new_graph, encoding="utf-8"))

    nodes = [dict(n, aliases=list(n.get("aliases", []))) for n in base["nodes"]]
    edges = [dict(e) for e in base["edges"]]
    used_ids = {n["id"] for n in nodes} | {e.get("id") for e in edges}
    norm2id = {}
    for n in nodes:
        norm2id.setdefault(norm(n.get("name")), n["id"])
        for a in n.get("aliases", []):
            norm2id.setdefault(norm(a), n["id"])

    added_nodes, merged, added_edges, conflicts = [], [], [], []

    def fresh_id(prefix):
        i = 1
        while f"{prefix}{i:03d}" in used_ids:
            i += 1
        fid = f"{prefix}{i:03d}"
        used_ids.add(fid)
        return fid

    id_map = {}
    for n in new.get("nodes", []):
        hit = norm2id.get(norm(n.get("name")))
        if not hit:
            for a in n.get("aliases", []):
                if norm(a) in norm2id:
                    hit = norm2id[norm(a)]
                    break
        if hit:
            tgt = next(x for x in nodes if x["id"] == hit)
            before = set(tgt.get("aliases", []))
            for a in n.get("aliases", []):
                if a not in tgt["aliases"]:
                    tgt["aliases"].append(a)
            gained = set(tgt["aliases"]) - before
            if gained:
                merged.append({"kept": hit, "incoming": n["id"], "aliases_added": sorted(gained),
                               "basis": "规范化名归一相同（name/alias）"})
            id_map[n["id"]] = hit
        else:
            nid = n["id"] if n["id"] not in used_ids else fresh_id("N")
            used_ids.add(nid)
            nn = dict(n, id=nid)
            nodes.append(nn)
            norm2id.setdefault(norm(n.get("name")), nid)
            for a in n.get("aliases", []):
                norm2id.setdefault(norm(a), nid)
            id_map[n["id"]] = nid
            added_nodes.append(nid)

    # 已有 (subject,predicate) -> objects by doc
    sp = {}
    for e in edges:
        sp.setdefault((e["subject"], e["predicate"]), []).append((e["object"], e.get("source_doc")))
    for e in new.get("edges", []):
        s, o = id_map.get(e["subject"], e["subject"]), id_map.get(e["object"], e["object"])
        ne = dict(e, subject=s, object=o)
        if ne.get("id") in used_ids or not ne.get("id"):
            ne["id"] = fresh_id("E")
        used_ids.add(ne["id"])
        existing = sp.setdefault((s, ne["predicate"]), [])
        if any(ob == o for ob, _ in existing):
            continue  # 同对象已存在（同文档或已对齐），跳过
        if existing and all(ob != o for ob, _ in existing):
            conflicts.append({"subject": s, "predicate": ne["predicate"],
                              "existing": [ob for ob, _ in existing], "incoming": o,
                              "incoming_doc": ne.get("source_doc"),
                              "resolution": "双边保留，标 conflict，不裁决"})
        existing.append((o, ne.get("source_doc")))
        edges.append(ne)
        added_edges.append(ne["id"])

    out = {"name": base.get("name", "kg"), "nodes": nodes, "edges": edges}
    report = {"added_nodes": added_nodes, "added_edges": added_edges,
              "merged_nodes": merged, "conflicts": conflicts,
              "totals": {"nodes": len(nodes), "edges": len(edges)}}
    for path, obj in ((args.out, out), (args.report, report)):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    print(f"added n={len(added_nodes)} e={len(added_edges)} merged={len(merged)} conflicts={len(conflicts)}")


if __name__ == "__main__":
    main()
