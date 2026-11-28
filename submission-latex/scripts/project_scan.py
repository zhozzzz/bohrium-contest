#!/usr/bin/env python3
"""project_scan.py — LaTeX 工程结构扫描：主文件、子文件树、宏包、文献库、类文件。

用法: python3 project_scan.py <工程目录> --out scan.json

输出:
{"main": "path/to/main.tex" 或 null,
 "tree": [{"file","role": main|input|bib|class|style|graphics,"exists"}],
 "packages": ["amsmath", ...]（去重，按加载顺序）,
 "documentclass": "article", "class_options": "twocolumn,...",
 "bibliography_files": ["refs.bib"],
 "graphics_dirs": ["figures/"],
 "notes": [...]}
主文件判定：含 \\documentclass 的 .tex；多个时取引用子文件最多者。
"""
import argparse
import json
import os
import re

DOCCLASS_RE = re.compile(r"\\documentclass(?:\[[^\]]*\])?\s*\{([^}]+)\}")
PKG_RE = re.compile(r"\\usepackage(?:\[[^\]]*\])?\s*\{([^}]+)\}")
INPUT_RE = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}|\\subfile\s*\{([^}]+)\}")
BIB_RE = re.compile(r"\\(?:bibliography|addbibresource)\s*\{?([^}\s,]+)")
BIBLATEX_RE = re.compile(r"\\addbibresource(?:\[[^\]]*\])?\s*\{([^}]+)\}")
GRAPHICPATH_RE = re.compile(r"\\graphicspath\s*\{([^}]+)\}")

TEX_EXT = (".tex", ".ltx")


def find_main(root):
    texs = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if fn.lower().endswith(TEX_EXT):
                p = os.path.join(dp, fn)
                try:
                    head = open(p, encoding="utf-8", errors="replace").read(20000)
                except Exception:  # noqa: BLE001
                    continue
                if DOCCLASS_RE.search(head):
                    texs.append(p)
    if not texs:
        return None
    if len(texs) == 1:
        return texs[0]
    # 多个候选：被别人 input 最少的那个通常是主文件
    referenced = set()
    for p in texs:
        try:
            t = open(p, encoding="utf-8", errors="replace").read(20000)
        except Exception:  # noqa: BLE001
            continue
        for m in INPUT_RE.finditer(t):
            ref = m.group(1) or m.group(2)
            referenced.add(os.path.splitext(os.path.basename(ref))[0])
    roots = [p for p in texs if os.path.splitext(os.path.basename(p))[0] not in referenced]
    return roots[0] if roots else texs[0]


def scan(root):
    main = find_main(root)
    out = {"main": os.path.relpath(main, root) if main else None, "tree": [],
           "packages": [], "documentclass": None, "class_options": None,
           "bibliography_files": [], "graphics_dirs": [], "notes": []}
    if not main:
        out["notes"].append("no .tex with \\documentclass found")
        return out

    seen, stack = set(), [main]
    pkgs = []
    while stack:
        p = stack.pop()
        if p in seen or not os.path.exists(p):
            if p not in seen:
                out["tree"].append({"file": os.path.relpath(p, root), "role": "input", "exists": False})
            seen.add(p)
            continue
        seen.add(p)
        rel = os.path.relpath(p, root)
        role = "main" if p == main else "input"
        out["tree"].append({"file": rel, "role": role, "exists": True})
        text = open(p, encoding="utf-8", errors="replace").read()
        if p == main:
            m = DOCCLASS_RE.search(text)
            if m:
                out["documentclass"] = m.group(1)
                opt = re.search(r"\\documentclass\[([^\]]*)\]", text)
                out["class_options"] = opt.group(1) if opt else None
        for pkg_group in PKG_RE.findall(text):
            for pkg in pkg_group.split(","):
                pkg = pkg.strip()
                if pkg and pkg not in pkgs:
                    pkgs.append(pkg)
        for grp in GRAPHICPATH_RE.findall(text):
            for d in re.findall(r"\{([^}]+)\}", grp):
                out["graphics_dirs"].append(d)
        for m in INPUT_RE.finditer(text):
            ref = m.group(1) or m.group(2)
            if not ref.lower().endswith(TEX_EXT):
                ref += ".tex"
            stack.append(os.path.normpath(os.path.join(os.path.dirname(p), ref)))
        for m in BIB_RE.finditer(text):
            b = m.group(1)
            if not b.lower().endswith(".bib"):
                b += ".bib"
            if b not in out["bibliography_files"]:
                out["bibliography_files"].append(b)
        for m in BIBLATEX_RE.finditer(text):
            if m.group(1) not in out["bibliography_files"]:
                out["bibliography_files"].append(m.group(1))
    out["packages"] = pkgs
    for role, ext in (("class", ".cls"), ("style", ".sty")):
        for dp, _, fns in os.walk(root):
            for fn in fns:
                if fn.lower().endswith(ext):
                    out["tree"].append({"file": os.path.relpath(os.path.join(dp, fn), root),
                                        "role": role, "exists": True})
    for b in out["bibliography_files"]:
        p = os.path.join(root, b)
        out["tree"].append({"file": b, "role": "bib", "exists": os.path.exists(p)})
        if not os.path.exists(p):
            out["notes"].append(f"bibliography file missing: {b}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result = scan(args.root)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(f"main={result['main']} pkgs={len(result['packages'])} bib={len(result['bibliography_files'])} notes={result['notes']}")


if __name__ == "__main__":
    main()
