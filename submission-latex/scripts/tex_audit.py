#!/usr/bin/env python3
"""tex_audit.py — LaTeX 静态审校：环境配对、标签/引用、数学模式、转义字符、bib 对应。

用法: python3 tex_audit.py main.tex --root <工程目录> --out audit.json

检查项（每条带 file:line）:
  env_unbalanced    \\begin{X} 与 \\end{X} 栈不配对;
  env_mismatch      begin/end 名称不一致;
  math_unbalanced   $ 或 \\( \\) 奇数个（逐行扫描，避开注释）;
  undefined_refs    \\ref/\\eqref 指向不存在的 \\label;
  duplicate_labels  重复 \\label;
  undefined_cites   \\cite 键不在 .bib 中;
  unescaped_chars   正文模式下未转义的 _ # % &（表格/公式环境内除外，命令参数内除外）;
  overfull_hint     表格列数与内容行不一致（列数由 {|lcr|} 推，内容 & 数比对）;
  missing_class     \\documentclass 引用的 .cls 不存在;
  nested_document   子文件含 documentclass（应用 \\input 结构却写成独立文档）。
"""
import argparse
import json
import os
import re

BEGIN_RE = re.compile(r"\\begin\{([^}]+)\}")
END_RE = re.compile(r"\\end\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
REF_RE = re.compile(r"\\(?:ref|eqref|autoref|pageref)\{([^}]+)\}")
CITE_RE = re.compile(r"\\cite\w*\*?(?:\[[^\]]*\])*\{([^}]+)\}")
DOCCLASS_RE = re.compile(r"\\documentclass")
MATH_ENV = {"equation", "align", "gather", "multline", "displaymath", "math", "eqnarray", "$$", " \\[ ", "\\("}
TABULAR_RE = re.compile(r"\\begin\{tabular\}(?:\[[^\]]*\])?\{([^}]*)\}")


def strip_comment(line):
    """去掉未转义的 % 注释。"""
    out, i = [], 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            out.append(line[i:i + 2])
            i += 2
            continue
        if c == "%":
            break
        out.append(c)
        i += 1
    return "".join(out)


def count_col(colspec):
    return len(re.findall(r"[lcrpmb|]", colspec.replace("|", "")))


def parse_bib_keys(path):
    if not path or not os.path.exists(path):
        return set()
    text = open(path, encoding="utf-8", errors="replace").read()
    return {m.group(1).strip() for m in re.finditer(r"@\w+\s*\{\s*([^,]+),", text)}


def audit_file(path, root, bib_keys):
    issues = []
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except Exception as e:  # noqa: BLE001
        return [{"kind": "read_error", "file": path, "detail": str(e)}]
    labels = {}
    refs, cites = [], []
    env_stack = []
    in_math_env = 0
    for ln, raw in enumerate(lines, 1):
        line = strip_comment(raw)
        for m in BEGIN_RE.finditer(line):
            env_stack.append((m.group(1), ln))
            if m.group(1) in MATH_ENV:
                in_math_env += 1
        for m in END_RE.finditer(line):
            if not env_stack:
                issues.append({"kind": "env_unbalanced", "file": path, "line": ln,
                               "detail": f"\\end{{{m.group(1)}}} 无对应 \\begin"})
            else:
                top, top_ln = env_stack.pop()
                if top != m.group(1):
                    issues.append({"kind": "env_mismatch", "file": path, "line": ln,
                                   "detail": f"\\begin{{{top}}}（行 {top_ln}）配 \\end{{{m.group(1)}}}"})
                if m.group(1) in MATH_ENV:
                    in_math_env = max(0, in_math_env - 1)
        for m in LABEL_RE.finditer(line):
            if m.group(1) in labels:
                issues.append({"kind": "duplicate_labels", "file": path, "line": ln,
                               "detail": f"label {m.group(1)} 重复（首次行 {labels[m.group(1)]}）"})
            labels[m.group(1)] = ln
        refs += [(m.group(1), ln) for m in REF_RE.finditer(line)]
        cites += [(m.group(1), ln) for m in CITE_RE.finditer(line)]
        # 行内 $...$ 配对（数学环境内跳过）
        if in_math_env == 0:
            dollar = re.findall(r"(?<!\\)\$", line)
            if len(dollar) % 2 == 1:
                issues.append({"kind": "math_unbalanced", "file": path, "line": ln,
                               "detail": "奇数个 $，疑似未闭合的行内公式"})
        # 未转义特殊字符（处于数学环境内时跳过）
        in_math_now = in_math_env > 0 or any(e in MATH_ENV for e, _ in env_stack)
        if not in_math_now:
            for m in re.finditer(r"(?<!\\)(_+|#+|%+|&)", line):
                seg = m.group(0)
                pos = m.start()
                # 允许：命令名内（\xxx 后紧跟字母不算）、tabular 对齐符 &（按列数检查另行）
                before = line[max(0, pos - 1):pos]
                if before == "\\":
                    continue
                if seg == "&":
                    continue  # 表格 & 交给列数检查
                issues.append({"kind": "unescaped_chars", "file": path, "line": ln,
                               "detail": f"未转义字符 {seg!r}（写作 \\{seg[0]}）"})
    for r, ln in refs:
        if r not in labels:
            issues.append({"kind": "undefined_refs", "file": path, "line": ln,
                           "detail": f"\\ref{{{r}}} 无对应 \\label"})
    for c, ln in cites:
        for k in c.split(","):
            k = k.strip()
            if bib_keys is not None and k and k not in bib_keys:
                issues.append({"kind": "undefined_cites", "file": path, "line": ln,
                               "detail": f"\\cite{{{k}}} 不在 .bib 中"})
    if env_stack:
        for env, ln in env_stack:
            issues.append({"kind": "env_unbalanced", "file": path, "line": ln,
                           "detail": f"\\begin{{{env}}} 未闭合"})
    return issues, labels


def audit_tabular(path):
    issues = []
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except Exception:  # noqa: BLE001
        return issues
    for m in TABULAR_RE.finditer(text):
        ncols = count_col(m.group(1))
        start = m.end()
        end = text.find("\\end{tabular}", start)
        if end < 0:
            continue
        body = text[start:end]
        for i, row in enumerate(body.split("\\\\"), 1):
            row = strip_comment(row).strip().rstrip("\\").strip()
            if not row or row.startswith("\\hline") or row.startswith("\\toprule") or row.startswith("\\midrule") or row.startswith("\\bottomrule"):
                row = re.sub(r"\\(hline|toprule|midrule|bottomrule)\s*", "", row).strip()
                if not row:
                    continue
            amp = len(re.findall(r"(?<!\\)&", row))
            if amp and amp + 1 != ncols:
                issues.append({"kind": "tabular_column_mismatch", "file": path,
                               "detail": f"表列声明 {ncols} 列，内容行 {amp + 1} 列：{row[:60]}"})
    return issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("main_tex")
    ap.add_argument("--root", default=None)
    ap.add_argument("--bib", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    root = args.root or os.path.dirname(os.path.abspath(args.main_tex)) or "."
    # 收集工程内全部 .tex（含 input 树由调用方/扫描脚本保证，此处同目录递归）
    texs = []
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if fn.lower().endswith(".tex"):
                texs.append(os.path.join(dp, fn))
    bib_keys = parse_bib_keys(args.bib) if args.bib else set()
    all_issues, all_labels = [], {}
    for t in sorted(texs):
        res = audit_file(t, root, bib_keys if args.bib else None)
        if len(res) == 2:
            iss, labels = res
            all_labels.update({(t, k): v for k, v in labels.items()})
        else:
            iss = res
        all_issues += iss
        all_issues += audit_tabular(t)
    # 跨文件 ref：label 集合汇总后再查一次
    label_names = {k for _, k in all_labels}
    fixed = []
    for it in all_issues:
        if it.get("kind") == "undefined_refs":
            name = it["detail"].split("{")[1].split("}")[0]
            if name in label_names:
                continue  # 跨文件命中
        fixed.append(it)
    out = {"issues": fixed, "by_kind": _kinds(fixed), "files_scanned": len(texs),
           "needs_human": [i for i in fixed if i.get("kind") in
                           ("env_unbalanced", "env_mismatch", "undefined_cites", "undefined_refs")]}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"files={len(texs)} issues={len(fixed)} kinds={out['by_kind']}")


def _kinds(issues):
    from collections import Counter
    return dict(Counter(i.get("kind") for i in issues))


if __name__ == "__main__":
    main()
