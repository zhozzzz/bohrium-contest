#!/usr/bin/env python3
"""paper_ground.py — 从论文 PDF 抽取"可锚定"的地面真值（页码化文本、图表标题、章节标题）。

用法:
  python scripts/paper_ground.py --pdf paper.pdf --out work/ground

输出:
  <out>/ground.json      机读：pages / page_text / captions / sections
  <out>/paper_text.md    人读：带 <!-- page N --> 标记的全文，供逐页引用
  <out>/anchors.md       候选锚点清单（图/表标题 + 页码），供建页级大纲时挑选

依赖: 优先 poppler 的 pdftotext（常见路径自动探测）；没有 pdftotext 时回退到可选 Python 包
      pypdf / PyPDF2（只读文本，不保留版面）。两者都没有才失败。
退出码: 0 成功；3 输入缺失或抽取失败（会打印原因）。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

CAPTION_RE = re.compile(
    r"^\s*(?P<label>(?:Figure|Fig\.?|Table|Scheme)\s*(?P<num>\d+[a-z]?)|图\s*(?P<num2>\d+)|表\s*(?P<num3>\d+))"
    r"\s*(?P<sep>[.:：|])?\s*(?P<rest>.*)$"
)
# 行首 "Fig. 3 shows ..." 之类正文引用句，不是题注
NOT_CAPTION_START = ("show", "shows", "is", "are", "and", "we", "that", "which", "demonstrates",
                     "compares", "illustrates", "presents", "reports")
SECTION_RE = re.compile(r"^\s{0,8}(?P<num>\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+(?P<title>[A-Z][^\n]{2,70})$")
NAMED_SECTIONS = ("Abstract", "Introduction", "Related Work", "Method", "Methods", "Experiments",
                  "Results", "Discussion", "Conclusion", "Conclusions", "Limitations", "References",
                  "Appendix", "摘要", "引言", "方法", "实验", "结论", "参考文献")


def find_pdftotext():
    p = shutil.which("pdftotext")
    if p:
        return p
    candidates = [
        r"C:\Program Files\poppler\Library\bin\pdftotext.exe",
        r"C:\poppler\Library\bin\pdftotext.exe",
        r"C:\ProgramData\chocolatey\bin\pdftotext.exe",
        "/usr/bin/pdftotext", "/usr/local/bin/pdftotext", "/opt/homebrew/bin/pdftotext",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def extract_with_pdftotext(pdf_path, work_dir):
    exe = find_pdftotext()
    if not exe:
        return None, "pdftotext_not_found"
    raw_txt = os.path.join(work_dir, "paper_raw.txt")
    try:
        cp = subprocess.run([exe, "-layout", "-enc", "UTF-8", "-eol", "unix", pdf_path, raw_txt],
                            capture_output=True, timeout=300)
    except Exception as e:  # noqa: BLE001
        return None, "pdftotext_exec_error:%s" % e
    if cp.returncode != 0 or not os.path.exists(raw_txt):
        err = cp.stderr.decode("utf-8", "ignore")[:300]
        return None, "pdftotext_failed:%s" % err
    with open(raw_txt, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    if "\x0c" in txt:
        pages = txt.split("\x0c")
    else:
        pages = [txt]
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    return pages, None


def extract_with_pypdf(pdf_path):
    """没有 pdftotext 时的文本回退（pypdf / PyPDF2）。不保留 -layout 版面。"""
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:  # noqa: BLE001
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except Exception:  # noqa: BLE001
            return None, "pypdf_not_installed"
    try:
        reader = PdfReader(pdf_path)
        pages = []
        for pg in reader.pages:
            try:
                pages.append(pg.extract_text() or "")
            except Exception:  # noqa: BLE001
                pages.append("")
        if not pages:
            return None, "pypdf_empty"
        return pages, None
    except Exception as e:  # noqa: BLE001
        return None, "pypdf_failed:%s" % e


def dehyphenate(s):
    s = s.replace("\u00ad", "")
    s = re.sub(r"-\s*\n\s*", "", s)   # 行末连字符断词
    return s


def detect_captions(pages):
    caps = []
    for pi, ptxt in enumerate(pages, 1):
        lines = ptxt.split("\n")
        for li, ln in enumerate(lines):
            m = CAPTION_RE.match(ln)
            if not m:
                continue
            label = (m.group("label") or "").strip()
            num = m.group("num") or m.group("num2") or m.group("num3") or ""
            rest = (m.group("rest") or "").strip()
            sep = m.group("sep") or ""
            if not sep:
                if not rest:
                    continue
                first = rest.split()[0].lower().strip(",;:") if rest.split() else ""
                if first in NOT_CAPTION_START or rest[0].islower():
                    continue
            # 合并后续行直到空行 / 下一个题注 / 最多 4 行
            parts = [rest] if rest else []
            for k in range(li + 1, min(li + 5, len(lines))):
                nxt = lines[k].strip()
                if not nxt:
                    break
                if CAPTION_RE.match(lines[k]):
                    break
                parts.append(nxt)
            text = " ".join(p for p in parts if p).strip()
            if not text:
                continue
            kind = "figure" if label.lower().startswith(("fig", "图")) else "table"
            caps.append({"kind": kind, "label": label.replace("  ", " "), "num": num,
                         "page": pi, "text": text[:600]})
    # 同页同标签只保留第一条（题注常被续行拆出多条）
    seen, uniq = set(), []
    for c in caps:
        key = (c["page"], c["label"].lower())
        if key in seen:
            continue
        seen.add(key)
        uniq.append(c)
    return uniq


def detect_sections(pages):
    out = []
    for pi, ptxt in enumerate(pages, 1):
        for ln in ptxt.split("\n"):
            s = ln.strip()
            if not s:
                continue
            m = SECTION_RE.match(ln)
            if m and not CAPTION_RE.match(ln):
                t = m.group("title").strip()
                # 过滤明显不是标题的行（含句号结尾长句等）
                if len(t) <= 70 and not t.endswith(".") and not re.search(r"\d{4}", t):
                    out.append({"page": pi, "num": m.group("num"), "title": t})
                continue
            low = s.lower().strip(" :")
            if low in [x.lower() for x in NAMED_SECTIONS]:
                out.append({"page": pi, "num": "", "title": s.strip(" :")})
    # 去重（同页同名）
    seen = set()
    uniq = []
    for x in out:
        key = (x["page"], x["title"].lower())
        if key in seen:
            continue
        seen.add(key)
        uniq.append(x)
    return uniq


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if not os.path.exists(args.pdf):
        print("INPUT_MISSING: %s" % args.pdf)
        sys.exit(3)
    os.makedirs(args.out, exist_ok=True)

    pages, err = extract_with_pdftotext(args.pdf, args.out)
    extractor = "pdftotext -layout"
    if pages is None:
        pages2, err2 = extract_with_pypdf(args.pdf)
        if pages2 is None:
            print("EXTRACT_FAILED: %s; fallback: %s" % (err, err2))
            sys.exit(3)
        pages, extractor = pages2, "pypdf (no pdftotext; layout not preserved)"
        print("NOTE: pdftotext unavailable/failed (%s); used pypdf fallback" % err)

    caps = detect_captions(pages)
    secs = detect_sections(pages)

    ground = {
        "pdf": os.path.abspath(args.pdf),
        "page_count": len(pages),
        "extractor": extractor,
        "pages": [{"page": i + 1, "chars": len(p), "text": p} for i, p in enumerate(pages)],
        "captions": caps,
        "sections": secs,
    }
    with open(os.path.join(args.out, "ground.json"), "w", encoding="utf-8") as f:
        json.dump(ground, f, ensure_ascii=False, indent=1)

    with open(os.path.join(args.out, "paper_text.md"), "w", encoding="utf-8") as f:
        for i, p in enumerate(pages, 1):
            f.write("\n\n<!-- page %d -->\n" % i)
            f.write(dehyphenate(p).rstrip())

    with open(os.path.join(args.out, "anchors.md"), "w", encoding="utf-8") as f:
        f.write("# 候选锚点（页码 + 题注，引用时须逐字核对）\n\n")
        f.write("## 图表题注\n\n")
        for c in caps:
            f.write("- p%d | %s | %s\n" % (c["page"], c["label"], c["text"][:160]))
        f.write("\n## 章节标题\n\n")
        for s in secs:
            f.write("- p%d | %s %s\n" % (s["page"], s["num"], s["title"]))

    print("pages=%d captions=%d figure=%d table=%d sections=%d" % (
        len(pages), len(caps), sum(1 for c in caps if c["kind"] == "figure"),
        sum(1 for c in caps if c["kind"] == "table"), len(secs)))
    print("wrote:", os.path.join(args.out, "ground.json"))


if __name__ == "__main__":
    main()
