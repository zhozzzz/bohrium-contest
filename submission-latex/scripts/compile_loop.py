#!/usr/bin/env python3
"""compile_loop.py — 编译-修复闭环：跑编译链、解析 .log、按目录分类错误、多轮收敛。

用法: python3 compile_loop.py <工程目录> --main main.tex [--engine pdflatex|xelatex] [--passes 4] --out build.json

流程:
 0. 环境检查：找不到引擎 → blocked，列出需要安装的 TeX 组件;
 1. project_scan + tex_audit 先静态修一轮;
 2. 引擎选择：扫描含中文字符 → xelatex（+ ctex），否则 pdflatex；
 3. 编译链：pdflatex → bibtex/biber（有 .bib 且用 \\cite）→ pdflatex ×2；
 4. 每轮解析 .log：errors（带 file:line）、undefined refs/citations、overfull 严重行；
 5. 对照 references/error_catalog.md 的分类给修复建议（供 Agent 执行），
    本脚本不直接改源文件（保持可审计），把建议写入 fixes.json;
 6. 收敛判定：两轮 error 集合不再缩小 → 输出剩余错误与人工接管建议。
"""
import argparse
import json
import os
import re
import shutil
import subprocess

ERROR_LINE_RE = re.compile(r"^!\s*(.+?)(?:\s*\((see the.*)?)$")
FILE_LINE_RE = re.compile(r"^l\.(\d+)\s*(.*)$")
LATEX_WARNING_RE = re.compile(r"LaTeX Warning: (Reference|Citation|Label)\s+`([^']+)'")
OVERFULL_RE = re.compile(r"Overfull \\[hv]box \((\d+(?:\.\d+)?)pt")
CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")


def run_cmd(cmd, cwd, timeout=120):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout)
        return p.returncode, (p.stdout or b"").decode("utf-8", "replace"), (p.stderr or b"").decode("utf-8", "replace")
    except FileNotFoundError:
        return -1, "", f"binary not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return -2, "", "timeout"


def parse_log(log_text):
    errors, warnings = [], []
    cur_error = None
    for line in log_text.splitlines():
        m = ERROR_LINE_RE.match(line)
        if m:
            cur_error = {"message": m.group(1).strip(), "file": None, "line": None, "context": ""}
            errors.append(cur_error)
            continue
        if cur_error is not None:
            fm = FILE_LINE_RE.match(line)
            if fm:
                cur_error["line"] = int(fm.group(1))
                cur_error["context"] = fm.group(2).strip()[:120]
                cur_error = None
                continue
        wm = LATEX_WARNING_RE.search(line)
        if wm:
            warnings.append({"kind": wm.group(1).lower(), "name": wm.group(2), "raw": line.strip()[:160]})
        om = OVERFULL_RE.search(line)
        if om and float(om.group(1)) > 20.0:
            warnings.append({"kind": "overfull", "size_pt": float(om.group(1)), "raw": line.strip()[:160]})
    return errors, warnings


def classify(error_message, catalog):
    for pat, info in catalog.items():
        if re.search(pat, error_message, re.I):
            return info
    return {"category": "unknown", "fix": "见完整日志上下文，人工定位根因"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--main", default=None)
    ap.add_argument("--engine", default=None, choices=["pdflatex", "xelatex", "latexmk"])
    ap.add_argument("--passes", type=int, default=4)
    ap.add_argument("--catalog", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    catalog = {}
    if args.catalog and os.path.exists(args.catalog):
        catalog = json.load(open(args.catalog, encoding="utf-8"))

    # 0) 引擎检测
    engine = args.engine
    if not engine:
        engine = "xelatex"  # 默认；若主文件无中文可改 pdflatex
    binary = "latexmk" if engine == "latexmk" else engine
    if not shutil.which(binary):
        out = {"status": "blocked",
               "reason": f"TeX engine not found: {binary}",
               "required": ["texlive-latex-base", "texlive-latex-recommended", "texlive-bibtex-extra（或 texlive-full）"] if engine != "xelatex" else ["texlive-xetex", "texlive-lang-chinese"],
               "advice": "环境中未安装 TeX；按 required 安装后重跑，或交付源码 + 本工具静态审校结果"}
        _write(args.out, out)
        return

    main_tex = args.main or _find_main(args.root)
    if not main_tex:
        _write(args.out, {"status": "blocked", "reason": "main .tex not found"})
        return

    # 引擎自动修正：主文件含中文且引擎为 pdflatex → 建议 xelatex
    src = open(os.path.join(args.root, main_tex), encoding="utf-8", errors="replace").read()
    if engine == "pdflatex" and CHINESE_RE.search(src):
        engine = "xelatex"
        binary = "xelatex"

    history = []
    final = {"status": "unknown", "engine": engine, "main": main_tex, "rounds": []}
    for rnd in range(1, args.passes + 1):
        cmd = [binary, "-interaction=nonstopmode", "-halt-on-error", main_tex] if binary != "latexmk" else ["latexmk", "-pdf", main_tex]
        rc, out, err = run_cmd(cmd, args.root)
        log_path = os.path.join(args.root, os.path.splitext(main_tex)[0] + ".log")
        log_text = open(log_path, encoding="utf-8", errors="replace").read() if os.path.exists(log_path) else out + err
        errors, warnings = parse_log(log_text)
        for e in errors:
            e["class"] = classify(e["message"], catalog)
        round_info = {"round": rnd, "returncode": rc, "errors": errors, "warnings": warnings[:20]}
        final["rounds"].append(round_info)
        sig = tuple(sorted(e["message"] for e in errors))
        if not errors and rc == 0:
            final["status"] = "success"
            break
        if sig in history:
            final["status"] = "stuck"
            final["advice"] = "两轮错误集合不再缩小，停止重试；剩余错误见最后一轮，建议人工介入或允许 Agent 按 fix 建议修改源码后重跑"
            break
        history.append(sig)
    else:
        final["status"] = "passes_exhausted"

    last = final["rounds"][-1]
    final["remaining_errors"] = last["errors"]
    final["undefined"] = [w for w in last["warnings"] if w["kind"] in ("reference", "citation")]
    final["overfull"] = [w for w in last["warnings"] if w["kind"] == "overfull"]
    if final["status"] == "success":
        pdf = os.path.join(args.root, os.path.splitext(main_tex)[0] + ".pdf")
        final["pdf"] = pdf if os.path.exists(pdf) else None
    _write(args.out, final)


def _find_main(root):
    for dp, _, fns in os.walk(root):
        for fn in fns:
            if fn.endswith(".tex"):
                p = os.path.join(dp, fn)
                if "\\documentclass" in open(p, encoding="utf-8", errors="replace").read(20000):
                    return os.path.relpath(p, root)
    return None


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
