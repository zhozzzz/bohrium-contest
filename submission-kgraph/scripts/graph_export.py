#!/usr/bin/env python3
"""graph_export.py — 图谱导出：JSON → nodes/edges CSV + GraphML + JSON-LD。

用法: python3 graph_export.py graph.json --outdir /app/output [--base https://example.org/kg]
"""
import argparse
import csv
import json
import os
import re


def slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "-", (s or "kg"))[:40].strip("-").lower() or "kg"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("graph_json")
    ap.add_argument("--base", default="https://example.org/kg")
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    g = json.load(open(args.graph_json, encoding="utf-8"))
    nodes, edges = g.get("nodes", []), g.get("edges", [])
    os.makedirs(args.outdir, exist_ok=True)

    with open(os.path.join(args.outdir, "nodes.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "name", "type", "aliases", "source_doc", "loc"])
        for n in nodes:
            w.writerow([n.get("id"), n.get("name"), n.get("type"),
                        "|".join(n.get("aliases", [])), n.get("source_doc"),
                        json.dumps(n.get("loc", {}), ensure_ascii=False)])
    with open(os.path.join(args.outdir, "edges.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "subject", "predicate", "object", "qualifier",
                    "source_doc", "evidence_type", "confidence"])
        for e in edges:
            w.writerow([e.get("id"), e.get("subject"), e.get("predicate"), e.get("object"),
                        e.get("qualifier"), e.get("source_doc"),
                        e.get("evidence_type"), e.get("confidence")])

    # GraphML
    esc = lambda s: (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
             '  <key id="t" for="node" attr.name="type" attr.type="string"/>',
             '  <key id="s" for="edge" attr.name="source_doc" attr.type="string"/>',
             '  <graph id="G" edgedefault="directed">']
    for n in nodes:
        lines.append(f'    <node id="{esc(n.get("id"))}"><data key="t">{esc(n.get("type"))}</data></node>')
    for e in edges:
        lines.append(f'    <edge id="{esc(e.get("id","e"))}" source="{esc(e.get("subject"))}" target="{esc(e.get("object"))}">'
                     f'<data key="s">{esc(e.get("source_doc"))}</data></edge>')
    lines += ["  </graph>", "</graphml>"]
    with open(os.path.join(args.outdir, "graph.graphml"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # JSON-LD
    base = f"{args.base}/{slug(g.get('name'))}"
    ld = {"@context": {"kg": f"{args.base}/", "dcterms": "http://purl.org/dc/terms/"},
          "@graph": ([{"@id": f"{base}/node/{n['id']}", "@type": f"kg:{n.get('type','entity')}",
                       "dcterms:title": n.get("name"),
                       "kg:aliases": n.get("aliases", []),
                       "kg:source": n.get("source_doc")} for n in nodes]
                     + [{"@id": f"{base}/edge/{e.get('id','e'+str(i))}",
                         "@type": "kg:Relation",
                         "kg:subject": {"@id": f"{base}/node/{e.get('subject')}"},
                         "kg:predicate": e.get("predicate"),
                         "kg:object": {"@id": f"{base}/node/{e.get('object')}"},
                         "kg:qualifier": e.get("qualifier"),
                         "kg:evidence": e.get("evidence_quote"),
                         "dcterms:source": e.get("source_doc")} for i, e in enumerate(edges)])}
    with open(os.path.join(args.outdir, "graph.jsonld"), "w", encoding="utf-8") as f:
        json.dump(ld, f, ensure_ascii=False, indent=1)
    print(f"exported nodes={len(nodes)} edges={len(edges)} (csv/graphml/jsonld)")


if __name__ == "__main__":
    main()
