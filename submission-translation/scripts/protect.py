#!/usr/bin/env python3
"""protect.py — 公式/引用/编号锁定保护：翻译前替换、翻译后校验还原。

用法:
  python3 protect.py lock   segments.json --out segments_locked.json
  python3 protect.py unlock aligned.json  --out report.json   # aligned.json 每段含 translation

锁定对象（替换为 ⟦F1⟧ ⟦R2⟧ ⟦E3⟧ 形态的可打印占位符，模型不易改动）:
  - 行内/独立公式: $...$ \\( ... \\) \\[ ... \\] 以及以 (n) 结尾的公式段;
  - 引用标记: [n] / [n-n] / [n,n] / \\cite{...};
  - 图表编号: Fig. n / Figure n / Table n / 图n / 表n（在正文中出现时锁定，题注段不锁）;
  - 数字单位 (留给 verify 阶段做数值核验，不锁)。

unlock 校验: 每个占位符必须在对应译文中原样出现；缺失/变形列入 missing_placeholders。
"""
import argparse
import json
import os
import re

PLACEHOLDER_RE = re.compile(r"⟦([FRE])(\d+)⟧")

LOCK_SPECS = [
    ("F", re.compile(r"\$\$.+?\$\$|\$.+?\$|\\\(.+?\\\)|\\\[.+?\\\]", re.S)),
    ("F", re.compile(r"^\s*.+?[\w\)\}]\s*\(\d{1,2}[a-z]?\)\s*$", re.M)),  # 独立公式段（含编号）
    ("R", re.compile(r"\\cite[tp]?\*?(?:\[[^\]]*\])?\{[^{}]+\}")),
    ("R", re.compile(r"\[\d{1,3}(?:\s*[-–,，]\s*\d{1,3})*\]")),
    ("E", re.compile(r"\b(?:Fig(?:ure)?s?\.?|Table)\s*\d{1,2}[a-z]?(?:[-–]\d+)?\b|图\s*\d{1,2}[a-z]?|表\s*\d{1,2}[a-z]?", re.I)),
]


def lock_text(text, counters):
    def repl_factory(tag):
        def repl(m):
            counters[tag] += 1
            return f"⟦{tag}{counters[tag]}⟧"
        return repl
    for tag, rx in LOCK_SPECS:
        text = rx.sub(repl_factory(tag), text)
    return text


def lock_text_typed(text, stype, counters):
    """题注段不锁图表编号(E)本身，只锁其中的公式与引用。"""
    if stype in ("fig_caption", "table_caption"):
        for tag, rx in LOCK_SPECS:
            if tag == "E":
                continue
            text = _sub(rx, tag, text, counters)
        return text
    return lock_text(text, counters)


def _sub(rx, tag, text, counters):
    def repl(m):
        counters[tag] += 1
        return f"⟦{tag}{counters[tag]}⟧"
    return rx.sub(repl, text)


def cmd_lock(args):
    data = json.load(open(args.input, encoding="utf-8"))
    counters = {"F": 0, "R": 0, "E": 0}
    for s in data.get("segments", []):
        s["text"] = lock_text_typed(s["text"], s.get("type"), counters)
    data["lock_counters"] = counters
    _write(args.out, data)


def cmd_unlock(args):
    data = json.load(open(args.input, encoding="utf-8"))
    missing, restored = [], 0
    for s in data.get("segments", []):
        src = s.get("text", "")
        tr = s.get("translation", "") or ""
        src_tokens = PLACEHOLDER_RE.findall(src)
        if not src_tokens:
            continue
        for tag, num in src_tokens:
            tok = f"⟦{tag}{num}⟧"
            if tok in tr:
                restored += 1
            else:
                missing.append({"segment_id": s.get("id"), "token": tok, "source_snippet": src[:120]})
    report = {"restored_placeholders": restored, "missing_placeholders": missing,
              "ok": not missing}
    _write(args.out, report)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("lock")
    a.add_argument("input"); a.add_argument("--out", required=True)
    b = sub.add_parser("unlock")
    b.add_argument("input"); b.add_argument("--out", required=True)
    args = ap.parse_args()
    {"lock": cmd_lock, "unlock": cmd_unlock}[args.cmd](args)


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
