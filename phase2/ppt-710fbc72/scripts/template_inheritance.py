#!/usr/bin/env python3
"""template_inheritance.py — 证明"模板的母版/版式/主题是否被原样继承"。

做法（只读 zip）:
  1. 取目标模板里 ppt/slideMasters/、ppt/slideLayouts/、ppt/theme/、ppt/notesMasters/ 下每个部件；
  2. 在成品 pptx 里找同名部件，逐字节比较（sha256），列出 missing / changed / added；
  3. 比较画布尺寸；统计成品用到的版式名是否都来自模板；
  4. 输出可复核 JSON：inheritance_ok = 无 missing 且无 changed（added 允许，通常是 python-pptx 新增的 notesMaster/theme）。

用法:
  python scripts/template_inheritance.py --template target.pptx --deck /app/output/slides.pptx \
      --out /app/output/template_inheritance.json

退出码: 0 继承成立；5 有模板部件被改动或丢失。
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile

PREFIXES = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/", "ppt/notesMasters/")


def parts(z, prefixes=PREFIXES):
    out = {}
    for name in z.namelist():
        if name.endswith("/"):
            continue
        if any(name.startswith(p) for p in prefixes):
            data = z.read(name)
            out[name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    return out


def slide_size(path):
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(path)
        return [round(prs.slide_width / 914400.0, 3), round(prs.slide_height / 914400.0, 3)]
    except Exception:  # noqa: BLE001
        return None


def layout_names(path):
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(path)
        return [lo.name for lo in prs.slide_layouts]
    except Exception:  # noqa: BLE001
        return []


def used_layouts(path):
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(path)
        used = {}
        for s in prs.slides:
            n = s.slide_layout.name
            used[n] = used.get(n, 0) + 1
        return used
    except Exception:  # noqa: BLE001
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default="")
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if not args.template or not os.path.exists(args.template):
        rep = {"applicable": False, "reason": "no target template given (starting deck / own master reused)",
               "deck": os.path.abspath(args.deck)}
        json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("template_inheritance: n/a (no target template)")
        sys.exit(0)

    if not os.path.exists(args.deck):
        print("INPUT_MISSING:", args.deck)
        sys.exit(3)

    try:
        zt = zipfile.ZipFile(args.template)
        zd = zipfile.ZipFile(args.deck)
    except Exception as e:  # noqa: BLE001
        print("ZIP_UNREADABLE:", e)
        sys.exit(3)

    tparts = parts(zt)
    dparts = parts(zd)
    missing = sorted(k for k in tparts if k not in dparts)
    changed = sorted(k for k in tparts if k in dparts and tparts[k]["sha256"] != dparts[k]["sha256"])
    added = sorted(k for k in dparts if k not in tparts)

    t_layouts, d_layouts = layout_names(args.template), layout_names(args.deck)
    used = used_layouts(args.deck)
    not_from_template = sorted(n for n in used if n not in t_layouts)
    sz_t, sz_d = slide_size(args.template), slide_size(args.deck)

    rep = {
        "applicable": True,
        "template": os.path.abspath(args.template),
        "deck": os.path.abspath(args.deck),
        "template_parts": len(tparts),
        "deck_parts": len(dparts),
        "missing": missing,
        "changed": [{"part": k, "template": tparts[k], "deck": dparts[k]} for k in changed],
        "added": [{"part": k, "deck": dparts[k]} for k in added],
        "template_layouts": t_layouts,
        "deck_layouts_used": used,
        "layouts_not_from_template": not_from_template,
        "slide_size_in": {"template": sz_t, "deck": sz_d},
        "inheritance_ok": len(missing) == 0 and len(changed) == 0,
    }
    rep["checks"] = {
        "master_layout_theme_bytes_unchanged": rep["inheritance_ok"],
        "slide_size_unchanged": sz_t == sz_d,
        "all_used_layouts_from_template": len(not_from_template) == 0,
    }
    json.dump(rep, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("template_inheritance: %s | template_parts=%d missing=%d changed=%d added=%d layouts_not_from_template=%d"
          % ("PASS" if rep["inheritance_ok"] else "FAIL", len(tparts), len(missing), len(changed),
             len(added), len(not_from_template)))
    for k in missing[:10]:
        print("  - missing:", k)
    for k in changed[:10]:
        print("  - changed:", k)
    sys.exit(0 if rep["inheritance_ok"] else 5)


if __name__ == "__main__":
    main()
