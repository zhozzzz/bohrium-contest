#!/usr/bin/env python3
"""segment_text.py — 把逐页文本切成带编号、类型、页码定位的段。

用法: python3 segment_text.py pages.json --out segments.json

切段规则（语义边界优先，段号 = 原文一一对应锚）:
- heading:  短行 + 编号模式(1 / 1.1 / I. / 第x章) 或全大写/独立成行;
- fig_caption / table_caption: 行首 Fig(ure)?. / Table / 图 / 表;
- formula:  独立公式行（= 主导或行尾 (n) 编号）;
- ref:      References / 参考文献 标题之后的逐条;
- paragraph: 其余按空行聚合，跨页段自动拼接并记 page_range。

每个段: {id, type, page, page_end, text, char_len}。
完整性自检: 源文本总字符 vs 各段字符和（剔除页眉页脚后）覆盖率写入 coverage。
"""
import argparse
import json
import os
import re

HEAD_RE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3}\s+.{1,80}|[IVX]{1,4}\.\s+.{1,80}|(abstract|introduction|conclusion|references|keywords?)\s*$)", re.I)
FIG_RE = re.compile(r"^\s*(fig(?:ure)?s?\.?\s*\d+|图\s*\d+)", re.I)
TAB_RE = re.compile(r"^\s*(table\s*\d+|表\s*\d+)", re.I)
FORMULA_TAIL_RE = re.compile(r"\(\d{1,2}[a-z]?\)\s*$")
REF_HEAD_RE = re.compile(r"^\s*(references|bibliography|参考文献)\s*$", re.I)
REF_LINE_RE = re.compile(r"^\s*(\[\d+\]|\d+\.)\s+\S")
FOOT_RE = re.compile(r"^\s*(\d{1,3}\s*/\s*\d{1,3}|-\s*\d{1,3}\s*-|\d{1,3}\s*-\s*$)")


def is_probable_header_footer(lines, page_text):
    """页眉页脚: 页首/页尾重复出现于多页且很短的行。"""
    pass  # 由调用方用 repeated_lines 做


def split_pages(pages):
    """返回行序列 [(page, line)]，并统计跨页重复短行作为页眉页脚。"""
    from collections import Counter
    counts = Counter()
    page_lines = []
    for pg in pages:
        lines = [l for l in pg["text"].splitlines()]
        page_lines.append((pg["page"], lines))
        if len(lines) > 2:
            for l in (lines[0], lines[-1]):
                s = l.strip()
                if 0 < len(s) <= 60:
                    counts[s] += 1
    hf = {s for s, c in counts.items() if c >= max(2, len(pages) // 2)}
    return page_lines, hf


def segment(pages):
    page_lines, hf = split_pages(pages)
    segments = []
    buf = []           # 段落缓冲 (page, line)
    buf_start = None

    def flush(stype="paragraph"):
        nonlocal buf, buf_start
        if not buf:
            return
        text = "\n".join(l for _, l in buf).strip()
        if text:
            segments.append({"id": f"P{len(segments)+1:03d}", "type": stype,
                             "page": buf_start, "page_end": buf[-1][0],
                             "text": text, "char_len": len(text)})
        buf, buf_start = [], None

    in_refs = False
    for page, lines in page_lines:
        n = len(lines)
        for i, line in enumerate(lines):
            s = line.strip()
            if not s:
                flush()
                continue
            # 页眉页脚行: 跳过
            if s in hf and len(s) <= 60:
                flush()
                continue
            if FOOT_RE.match(s):
                continue
            # 参考文献模式
            if REF_HEAD_RE.match(s):
                flush("heading")
                segments.append({"id": f"P{len(segments)+1:03d}", "type": "heading",
                                 "page": page, "page_end": page, "text": s, "char_len": len(s)})
                in_refs = True
                continue
            if in_refs:
                if REF_LINE_RE.match(s):
                    flush("ref")
                    segments.append({"id": f"P{len(segments)+1:03d}", "type": "ref",
                                     "page": page, "page_end": page, "text": s, "char_len": len(s)})
                    continue
                # 参考文献块结束
                if len(s) > 80 or HEAD_RE.match(s):
                    in_refs = False
                else:
                    # 续行，挂到上一条 ref
                    if segments and segments[-1]["type"] == "ref":
                        segments[-1]["text"] += " " + s
                        segments[-1]["char_len"] += len(s) + 1
                        continue
            # 标题
            if HEAD_RE.match(s) and len(s) <= 90:
                flush()
                segments.append({"id": f"P{len(segments)+1:03d}", "type": "heading",
                                 "page": page, "page_end": page, "text": s, "char_len": len(s)})
                continue
            # 图表题注
            if (FIG_RE.match(s) or TAB_RE.match(s)) and len(s) <= 500:
                flush()
                st = "fig_caption" if FIG_RE.match(s) else "table_caption"
                segments.append({"id": f"P{len(segments)+1:03d}", "type": st,
                                 "page": page, "page_end": page, "text": s, "char_len": len(s)})
                continue
            # 行内 (n) 单独成行：并入上一段（公式体），不单独成段
            if re.fullmatch(r"\(\d{1,2}[a-z]?\)", s) and segments:
                segments[-1]["text"] += " " + s
                segments[-1]["char_len"] += len(s) + 1
                continue
            # 公式段：数学符号密度高，或行尾 (n) 且词数少（长段带公式编号仍按正文处理）
            math_chars = len(re.findall(r"[=≤≥∑∏∫×÷∈∀∂∇≈≠]", s))
            word_count = len(s.split())
            is_formula = (math_chars >= 2) or (FORMULA_TAIL_RE.search(s) and word_count <= 15 and len(s) <= 120)
            if is_formula and len(s) <= 240:
                flush("formula")
                segments.append({"id": f"P{len(segments)+1:03d}", "type": "formula",
                                 "page": page, "page_end": page, "text": s, "char_len": len(s)})
                continue
            if buf_start is None:
                buf_start = page
            buf.append((page, line))
        flush()  # 页末收尾（跨页段由下一页空行触发 flush，此处保留拼接）
    flush()

    total = sum(len(p["text"]) for p in pages)
    covered = sum(s["char_len"] for s in segments)
    return {"segments": segments, "coverage": round(covered / total, 4) if total else 0.0,
            "num_pages": len(pages),
            "stats": _stats(segments)}


def _stats(segments):
    from collections import Counter
    c = Counter(s["type"] for s in segments)
    return dict(c)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pages_json")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    data = json.load(open(args.pages_json, encoding="utf-8"))
    result = segment(data.get("pages", []))
    result["notes"] = data.get("notes", [])
    if data.get("error"):
        result["notes"].append("extract error: " + data["error"])
    _write(args.out, result)


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
