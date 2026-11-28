#!/usr/bin/env python3
"""export_nanopub.py — 序列化导出：claims.json → JSON-LD / TriG 风格 / CSV。

用法: python3 export_nanopub.py claims.json --source source.json [--base http://example.org/np] --outdir /app/output

生成:
  assertions.jsonld  符合 schema.org/ScholarlyArticle 片段的 JSON-LD；
  assertions.trig    Nanopublication 风格 TriG（head/assertion/provenance 三图）；
  assertions.csv     平表，下游 pandas/Excel 直读；
URI 规则：<base>/<slug(source.title)>#<claim_id>；不回查的断言 confidence 置为 low 并注明。
"""
import argparse
import json
import os
import re


def slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "-", (s or "paper"))[:40].strip("-").lower() or "paper"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims_json")
    ap.add_argument("--source", default=None)
    ap.add_argument("--base", default="https://example.org/np")
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    claims = json.load(open(args.claims_json, encoding="utf-8"))
    src = json.load(open(args.source, encoding="utf-8")) if args.source and os.path.exists(args.source) else {}
    base = f"{args.base}/{slug(src.get('title'))}"

    # JSON-LD
    ld = {
        "@context": {"np": "http://www.nanopub.org/nschema#",
                     "dcterms": "http://purl.org/dc/terms/",
                     "prov": "http://www.w3.org/ns/prov#",
                     "sro": "https://w3id.org/saro/schema#"},
        "@id": f"{base}/nanopub",
        "@type": "np:Nanopublication",
        "np:hasAssertion": {
            "@id": f"{base}/assertion",
            "@graph": [{
                "@id": f"{base}#{c.get('id', i+1)}",
                "@type": "sro:Claim",
                "sro:states": c.get("assertion"),
                "sro:subject": c.get("subject"),
                "sro:predicate": c.get("predicate"),
                "sro:object": c.get("object"),
                "dcterms:description": c.get("qualifier") or None,
            } for i, c in enumerate(claims)]
        },
        "np:hasProvenance": {
            "@id": f"{base}/provenance",
            "@graph": [{
                "@id": f"{base}#{c.get('id', i+1)}",
                "prov:wasDerivedFrom": {
                    "title": src.get("title"), "year": src.get("year"),
                    "author": src.get("authors"), "doi": src.get("doi"), "arxiv": src.get("arxiv")},
                "dcterms:evidence": c.get("evidence_quote"),
                "dcterms:location": c.get("evidence_loc"),
                "np:confidence": c.get("confidence"),
            } for i, c in enumerate(claims)]
        },
    }

    # TriG
    trig = [f"@prefix np: <http://www.nanopub.org/nschema#> .",
            f"@prefix dcterms: <http://purl.org/dc/terms/> .",
            f"@prefix prov: <http://www.w3.org/ns/prov#> .",
            f"@prefix this: <{base}/> .", ""]
    trig.append(f"this:nanopub {{ this: np:hasAssertion this:assertion ; np:hasProvenance this:provenance . }}")
    trig.append(f"this:assertion {{")
    for i, c in enumerate(claims):
        cid = c.get("id", f"c{i+1}")
        uri = f"<{base}#{cid}>"
        trig.append(f'  {uri} <{args.base}/rel/{c.get("predicate","related")}> {json.dumps(c.get("object",""))} .')
    trig.append("}")
    trig.append("this:provenance {")
    for i, c in enumerate(claims):
        cid = c.get("id", f"c{i+1}")
        uri = f"<{base}#{cid}>"
        trig.append(f'  {uri} prov:wasDerivedFrom this:source ;')
        trig.append(f'    dcterms:evidence {json.dumps((c.get("evidence_quote") or "")[:200])} ;')
        trig.append(f'    np:confidence "{c.get("confidence","low")}" .')
    trig.append("}")
    trig.append(f'this:source {{ this:source dcterms:title {json.dumps(src.get("title") or "")} ;')
    trig.append(f'  dcterms:issued "{src.get("year") or ""}" . }}')

    # CSV
    import csv
    os.makedirs(args.outdir, exist_ok=True)
    with open(os.path.join(args.outdir, "assertions.jsonld"), "w", encoding="utf-8") as f:
        json.dump(ld, f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.outdir, "assertions.trig"), "w", encoding="utf-8") as f:
        f.write("\n".join(trig) + "\n")
    with open(os.path.join(args.outdir, "assertions.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "subject", "predicate", "object", "qualifier", "assertion",
                    "evidence_quote", "evidence_page", "evidence_type", "confidence"])
        for c in claims:
            w.writerow([c.get("id"), c.get("subject"), c.get("predicate"), c.get("object"),
                        c.get("qualifier"), c.get("assertion"), c.get("evidence_quote"),
                        (c.get("evidence_loc") or {}).get("page"), c.get("evidence_type"),
                        c.get("confidence")])
    print(f"exported {len(claims)} claims to {args.outdir} (jsonld/trig/csv)")


if __name__ == "__main__":
    main()
