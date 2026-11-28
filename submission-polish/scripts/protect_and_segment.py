#!/usr/bin/env python3
"""protect_and_segment.py — 学术润色的保护性预处理。

1. 锁定不可编辑元素（公式/引用/数字单位/图表指向/URL），替换为 ⟦Pn⟧ 占位符；
2. 剩余可编辑文本切分为句子单元；
3. 抽取术语候选（重复多词短语 + 缩写首次出现）。

用法: python3 protect_and_segment.py <稿件> --out units.json [--terms-out term_table.json]
输出 units.json:
{
  "source": "<路径>", "format": "latex|markdown|plain",
  "placeholders": {"P0": "$\\alpha=0.5$", ...},
  "paragraphs": [
    {"pid": "p1", "text_with_placeholders": "...",
     "units": [{"uid": "u1", "editable": "可编辑句子文本", "placeholder_ids": ["P0"]}]}
  ],
  "term_candidates": [{"term": "...", "count": 3, "first_para": "p1"}],
  "error": null
}
"""
import argparse
import json
import os
import re
from collections import Counter

PLACEHOLDER_FMT = "\u27e6{}\u27e7"  # ⟦n⟧（输出层）
SENT_START = "\ue000"              # 私有区哨兵：处理期内占位符不可见
SENT_END = "\ue001"
SENT_FMT = SENT_START + "{}" + SENT_END
CSTART = "\ue002"                  # 代码块哨兵（内嵌单私有字符作序号，无数字）
CEND = "\ue003"
CODE_CHAR0 = 0xe100

PROTECT_PATTERNS = [
    # (名称, 正则, 是否跨行)
    ("display_math", re.compile(r"\$\$.*?\$\$|\\\[.*?\\\]|\\begin\{(equation|align|gather|multline)\*?\}.*?\\end\{\1\*?\}", re.S), True),
    ("inline_math", re.compile(r"\$[^$\n]+\$"), False),
    ("cite_ref", re.compile(r"\\(cite|citep|citet|ref|eqref|label|autoref)\{[^{}]*\}"), False),
    ("url_doi", re.compile(r"(https?://[^\s]+|doi:\s*10\.\S+|10\.\d{4,9}/\S+|[\w.+-]+@[\w-]+\.[\w.]+)"), False),
    ("fig_table", re.compile(r"\b(Fig(?:ure)?s?\.?|Table|Tab\.|Section|Sec\.|Eq(?:uation)?\.?|Appendix)\s*[A-Z]?\d+[a-z]?(?:[.\-]\d+)?(?:\s*\([a-z]\))?", re.I), False),
    ("fig_table_zh", re.compile(r"(图|表|公式|式|节|算法)\s*\(?\d+[a-z]?(?:[.\-]\d+)?\s*\)?"), False),
    ("number_unit", re.compile(r"(?<![A-Za-z0-9_.])[±~≈≥≤]?\s*-?\d+(?:,\d{3})*(?:\.\d+)?\s*(?:[×x·*]\s*10\^?\{?-?\d+\}?|%|℃|°C|K|mm|cm|m|km|nm|μm|µm|ms|s|min|h|d|yr|GHz|MHz|kHz|Hz|GB|MB|KB|dB|eV|Pa|MPa|GPa|N|J|W|kW|MW|V|mV|kV|A|mA|g|kg|mg|μg|L|mL|mol|M|cd|lx|bp|pt)?(?![A-Za-z0-9_])"), False),
]

ABBREV_RE = re.compile(r"\b([A-Z][A-Za-z0-9-]{1,}(?:-[A-Z0-9][A-Za-z0-9-]*)?)\s*\(([^()]{1,40})\)")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9-]{1,}")
STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "by", "as", "at",
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had", "do", "does", "did",
    "we", "our", "us", "this", "that", "these", "those", "it", "its", "they", "their", "them",
    "can", "may", "might", "could", "should", "would", "will", "shall", "must", "not", "no",
    "which", "who", "whom", "when", "where", "how", "what", "why", "if", "than", "then", "thus",
    "from", "into", "over", "under", "between", "such", "also", "more", "most", "other", "some",
    "all", "each", "both", "any", "only", "very", "s", "t", "et", "al", "e", "g", "i", "vs", "via",
    "along", "further", "however", "therefore", "because", "while", "whereas", "although", "show",
    "shows", "showed", "shown", "achieve", "achieved", "use", "used", "using", "propose", "proposed",
    "method", "methods", "result", "results", "study", "studies", "task", "tasks", "model", "models",
}


def protect(text):
    """锁定不可编辑元素。处理期内占位符用私有区哨兵表示（对后续正则不可见），
    返回时统一转换为 ⟦Pn⟧ 形式。"""
    placeholders = {}

    def add_factory(store):
        def add(m):
            key = f"P{len(store)}"
            store[key] = m.group(0)
            return SENT_FMT.format(key)
        return add

    # 先保护代码块（哨兵 stash，避免内部内容被后续模式匹配）
    code_blocks = []
    def stash_code(m):
        code_blocks.append(m.group(0))
        return f"\n{CSTART}{chr(CODE_CHAR0 + len(code_blocks) - 1)}{CEND}\n"
    text = re.sub(r"```.*?```", stash_code, text, flags=re.S)
    text = re.sub(r"`[^`\n]+`", stash_code, text)

    for _name, pat, _multi in PROTECT_PATTERNS:
        text = pat.sub(add_factory(placeholders), text)

    # 还原代码块为占位符
    def restore_code(m):
        idx = ord(m.group(1)) - CODE_CHAR0
        key = f"P{len(placeholders)}"
        placeholders[key] = code_blocks[idx]
        return SENT_FMT.format(key)
    text = re.sub(re.escape(CSTART) + r"([\ue100-\ue1ff])" + re.escape(CEND), restore_code, text)

    # 哨兵 -> ⟦Pn⟧
    text = re.sub(re.escape(SENT_START) + r"(P\d+)" + re.escape(SENT_END),
                  lambda m: PLACEHOLDER_FMT.format(m.group(1)), text)
    return text, placeholders


def split_sentences(text):
    """按中英文句号切句，保留占位符归属。占位符本身不切开。"""
    units = []
    buf = ""
    for ch in text:
        buf += ch
        if ch in "。！？!?" or (ch == "." and buf and buf[-2:-1] not in "0123456789" and not buf.rstrip().endswith(("et al", "i.e", "e.g", "cf", "vs", "Fig", "No"))):
            s = buf.strip()
            if s:
                units.append(s)
            buf = ""
    if buf.strip():
        units.append(buf.strip())
    return units


def detect_format(path, raw):
    if path.endswith((".tex",)) or "\\begin{" in raw or "\\section" in raw:
        return "latex"
    if re.search(r"(^|\n)#{1,6}\s", raw) or re.search(r"(^|\n)\s*[-*]\s", raw):
        return "markdown"
    return "plain"


def term_candidates(raw):
    """n-gram（2-4 词）频次统计，两端去停用词，频次>=2 的作为术语候选。"""
    cands = []
    abbrev = {}
    # 术语统计前先剥掉 LaTeX 公式与引用，避免符号干扰
    raw = re.sub(r"\$\$.*?\$\$|\$[^$\n]+\$|\\\((?:cite|citep|citet|ref|eqref|label)\{[^{}]*\}", " ", raw, flags=re.S)
    for m in ABBREV_RE.finditer(raw):
        abbrev.setdefault(m.group(1), m.group(2))

    words = [w.lower() for w in WORD_RE.findall(raw)]
    phrases = Counter()
    for n in (2, 3, 4):
        for i in range(len(words) - n + 1):
            gram = words[i:i + n]
            if gram[0] in STOPWORDS or gram[-1] in STOPWORDS:
                continue
            if any(g in ("et", "al", "e", "g", "i") for g in gram):
                continue
            phrases[" ".join(gram)] += 1

    seen_sub = set()
    for ph, cnt in phrases.most_common(60):
        if cnt < 2:
            continue
        # 若已收录其超集，跳过子串（避免 diffusion / diffusion model 都收）
        if any(ph != other and ph in other for other in phrases if phrases[other] >= cnt):
            continue
        cands.append({"term": ph, "count": cnt, "note": "multiword"})
    for ab, full in abbrev.items():
        cands.append({"term": ab, "count": raw.count(ab), "definition": full, "note": "abbreviation"})
    return cands[:40]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--out", required=True)
    ap.add_argument("--terms-out", default=None)
    args = ap.parse_args()

    result = {"source": args.source, "format": None, "placeholders": {},
              "paragraphs": [], "term_candidates": [], "error": None}

    if not os.path.exists(args.source):
        result["error"] = f"file not found: {args.source}"
        _write(args.out, result)
        return
    raw = open(args.source, encoding="utf-8", errors="replace").read()
    if not raw.strip():
        result["error"] = "empty manuscript"
        _write(args.out, result)
        return

    fmt = detect_format(args.source, raw)
    result["format"] = fmt

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
    global_ph = {}
    for pi, para in enumerate(paragraphs, 1):
        masked, local_ph = protect(para)
        for k, v in local_ph.items():
            gk = f"P{len(global_ph)}"
            global_ph[gk] = v
            masked = masked.replace(PLACEHOLDER_FMT.format(k), PLACEHOLDER_FMT.format(gk))
        units = []
        for ui, u in enumerate(split_sentences(masked), 1):
            ph_ids = re.findall(r"\u27e6(P\d+)\u27e7", u)
            units.append({"uid": f"p{pi}u{ui}", "editable": u, "placeholder_ids": ph_ids})
        result["paragraphs"].append({"pid": f"p{pi}", "units": units})

    result["placeholders"] = global_ph
    result["term_candidates"] = term_candidates(raw)

    if args.terms_out:
        _write(args.terms_out, {"term_table": [], "candidates": result["term_candidates"],
                                "note": "Agent 需从中确定唯一标准形"})
    _write(args.out, result)


def _write(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
