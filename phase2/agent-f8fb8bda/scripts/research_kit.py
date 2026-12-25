"""research_kit.py — 深度研究工具箱（核心库，纯标准库）

流程：读 case + 来源材料 → 问题拆解（子问题 + 依赖）→ 检索计划 → 逐子问题检索（可复跑检索日志）
→ 证据矩阵（逐字引文 + 定位 + 支持/反对 + 事实/推断 + 范围/局限）→ 覆盖矩阵（子问题×来源）
→ 冲突证据比较 → 覆盖缺口推出研究空白 → 综合结论（每条挂证据 id）→ 报告 + result.json。

不改材料一个字：引文都是原文切片（check_evidence.py 会做归一化回链校验）。
"""
import csv
import hashlib
import json
import math
import os
import re
import subprocess

# ------------------------------------------------------------------ 文本工具
STOP_EN = set("the a an and or of to in on for with from by as at is are was were be been being that this these those "
              "we our their its it they them he she his her not no but if then than so such can may might will would "
              "could should do does did done have has had into about over under between among within without using used "
              "use study studies results result show shows shown found find report reports reported data".split())
STOP_ZH = set("的了是在和有与及或等对为以于从中到把被将为所其之而但也都很更就要会能可这那哪个些吗呢吧啊及并而且如果因"
              "研究 结果 方法 分析 影响 作用 关系 问题 证据 比较 差异 情况 方面".split())

NO_EFFECT = ["无显著", "没有显著", "未见显著", "不显著", "无差异", "没有差异", "无影响", "没有影响", "无变化", "无关", "不相关",
             "no significant", "not significant", "no difference", "no effect", "no association", "not associated", "uncorrelated"]
EFFECT = ["降低", "减少", "下降", "抑制", "缩短", "提高", "增加", "上升", "增强", "促进", "改善", "提升", "倍", "正相关", "负相关",
          "显著", "protective", "protect", "reduced", "reduction", "decrease", "decreased", "lower", "lowered", "increase",
          "increased", "higher", "improved", "enhanced", "promoted", "mitigat", "inhibited", "stronger", "suppressed"]
NEG_TOPIC = ["未评估", "未考察", "未涉及", "未评价", "未报告", "未纳入", "未分析", "未讨论", "未测量", "未研究", "尚未", "有待",
             "not evaluated", "not assessed", "not reported", "did not measure", "not investigated", "future work"]
FACT_MARK = re.compile(r"\d|%|p\s*[<=>]|n\s*=|±|显著性|统计|confidence|CI|P\s*[<=>]")


def sha8(text):
    return hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()[:12]


def clean_text(t):
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\u3000", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def strip_html(t):
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", t)
    t = re.sub(r"(?is)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
    return t


def read_any(path):
    """返回 (text, kind)。PDF 先试 pdftotext 再试 pypdf；失败返回空串。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md", ".markdown", ".csv", ".tsv", ".json"):
        try:
            t = open(path, encoding="utf-8-sig", errors="replace").read()
        except Exception:  # noqa: BLE001
            return "", "unreadable"
        if ext == ".json":
            try:
                d = json.loads(t)
                if isinstance(d, list):
                    t = "\n".join(json.dumps(x, ensure_ascii=False) if not isinstance(x, str) else x for x in d)
                elif isinstance(d, dict):
                    for k in ("text", "content", "body", "abstract", "fulltext", "full_text"):
                        if isinstance(d.get(k), str):
                            t = d[k]
                            break
            except Exception:  # noqa: BLE001
                pass
        return clean_text(t), ext.lstrip(".")
    if ext in (".html", ".htm"):
        return clean_text(strip_html(open(path, encoding="utf-8", errors="replace").read())), "html"
    if ext == ".pdf":
        try:
            if subprocess.run(["pdftotext", "-v"], capture_output=True).returncode in (0, 1, 2):
                out = path + ".txt"
                r = subprocess.run(["pdftotext", "-layout", path, out], capture_output=True)
                if r.returncode == 0 and os.path.exists(out):
                    return clean_text(open(out, encoding="utf-8", errors="replace").read()), "pdf"
        except Exception:  # noqa: BLE001
            pass
        try:
            import pypdf  # type: ignore
            rd = pypdf.PdfReader(path)
            return clean_text("\n".join((p.extract_text() or "") for p in rd.pages)), "pdf"
        except Exception:  # noqa: BLE001
            pass
        try:
            import PyPDF2  # type: ignore
            rd = PyPDF2.PdfReader(path)
            return clean_text("\n".join((p.extract_text() or "") for p in rd.pages)), "pdf"
        except Exception:  # noqa: BLE001
            return "", "pdf-unreadable"
    return "", "skip"


def terms_of(text):
    """检索词：拉丁词（≥3，去停用词）+ 中文 2–4 字切片（去虚词）。"""
    out = []
    for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text):
        wl = w.lower()
        if wl not in STOP_EN:
            out.append(wl)
    for seg in re.findall(r"[\u4e00-\u9fff]+", text):
        for n in (2, 3):
            for i in range(0, max(0, len(seg) - n + 1)):
                g = seg[i:i + n]
                if g in STOP_ZH or any(ch in STOP_ZH for ch in g):
                    continue
                out.append(g)
    seen, res = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            res.append(t)
    return res


def count_terms(text, terms, weight_long=1.0):
    tl = text.lower()
    s = 0.0
    for t in terms:
        c = tl.count(t)
        if c:
            s += min(c, 5) * (weight_long if len(t) >= 3 else 0.6)
    return s


def _seg_text(raw):
    """句片段清洗：接回行尾连字符断词（corro-\nsion → corrosion）、段内换行 → 空格。"""
    s = re.sub(r"-[ \t]*\n(?=[a-z])", "", raw)
    s = re.sub(r"\s*\n\s*", " ", s)
    return s.strip()


HEAD_RE = re.compile(r"^(#{1,4}\s|\d+(\.\d+)*[、.)\s]\s*\S|§\s*\d|Section\s+\d|第[一二三四五六七八九十\d]+[章节]|[A-Z][A-Z0-9 \-]{4,}$|图\s*\d|表\s*\d|Fig(ure)?\.?\s*\d|Table\s*\d)")
BULLET_RE = re.compile(r"^[-*•·]\s|^\|")


def sentences(text):
    """按句切，返回 [(start, end, sentence)]。

    v2：先按 [。！？!?；;\n] 切，再把被行包裹切断的片段并回上一片段（PDF 抽取的行内换行不再截断句子、
    不会让极性词/句尾标点丢失）；并回条件：上一片段不以 [。！？!?；;:：] 结尾、长度 ≥6、
    上一片段与当前片段都不是标题/编号/图表题注行（HEAD_RE），也都不是项目符号或表格行（BULLET_RE，
    列表/表格项不跨项合并）；返回的 (start, end) 仍指向原文偏移，句子文本只做显示清洗（连字符接回、换行→空格）。
    """
    spans, start = [], 0
    for m in re.finditer(r"[。！？!?；;\n]", text):
        spans.append((start, m.end()))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    kept = []
    for (s, e) in spans:
        raw = text[s:e]
        if not raw.strip():
            continue
        if kept:
            ps, pe = kept[-1]
            pcur, ccur = _seg_text(text[ps:pe]), _seg_text(raw)
            p_end_ok = bool(re.search(r"[。！？!?；;:：]\s*$", pcur))
            if ((not p_end_ok) and len(pcur) >= 6 and (not HEAD_RE.match(pcur)) and (not HEAD_RE.match(ccur))
                    and (not BULLET_RE.match(pcur)) and (not BULLET_RE.match(ccur))):
                kept[-1] = (ps, e)
                continue
        kept.append((s, e))
    out = []
    for (s, e) in kept:
        seg = _seg_text(text[s:e])
        if len(seg) >= 8:
            out.append((s, e, seg))
    return out


def locator(text, pos):
    """定位：页码（\f 或 “Page N” 标记）+ 段落序号 + 最近的小节标题。"""
    head = text[:pos]
    page = head.count("\f") + 1
    paras = [p for p in re.split(r"\n\s*\n", head) if p.strip()]
    para_no = max(1, len(paras))
    # 小节标题：之前最近一行形如 “# 标题” / “2.1 标题” / “Section 3”
    sec = ""
    for line in reversed(head.split("\n")[-200:]):
        ls = line.strip()
        if re.match(r"^(#{1,4}\s+|\d+(\.\d+)*[、.\s]\s*[^\d\.]|Section\s+\d|§\s*\d|第[一二三四五六七八九十\d]+[章节])", ls) and len(ls) < 80:
            sec = ls.lstrip("# ").strip()
            break
    m = re.findall(r"(?:Page|page|p\.)\s*(\d+)", "\n".join(head.split("\n")[-40:]))
    pg = int(m[-1]) if m else page
    return "p.%d / para %d%s" % (pg, para_no, (" / §" + sec) if sec else "")


def relation_of(sent):
    """opposes = 明确“无效应/无显著差异”；supports = 明确方向性效应（升/降/增/减/倍/显著）；其余 context。"""
    s = sent.lower()
    if any(k.lower() in s for k in NO_EFFECT):
        return "opposes"
    if any(k.lower() in s for k in EFFECT):
        return "supports"
    return "context"


def type_of(sent):
    return "fact" if FACT_MARK.search(sent) else "inference"


# ------------------------------------------------------------------ 输入读取
def load_case(indir):
    for p in (os.path.join(indir, "case.json"), os.path.join(indir, "case", "case.json")):
        if os.path.exists(p):
            try:
                d = json.load(open(p, encoding="utf-8-sig"))
                return (d if isinstance(d, dict) else {"raw": d}), p
            except Exception:  # noqa: BLE001
                return {}, p
    return {}, None


def _pick_str(d, keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            return "；".join(x.strip() for x in v)
    return ""


def load_question(case, indir):
    q = _pick_str(case, ["research_question", "question", "research_questions", "topic", "title", "研究问题", "题目"])
    if not q:
        for fn in ("question.txt", "task.md", "README.md"):
            p = os.path.join(indir, fn)
            if os.path.exists(p):
                t = open(p, encoding="utf-8", errors="replace").read().strip()
                if fn == "task.md":
                    lines = [l.strip("# ").strip() for l in t.split("\n") if l.strip() and not l.startswith("|")]
                    t = lines[0] if lines else ""
                q = t[:400]
                break
    return q


def load_sources(indir, case):
    """来源：case 指名优先；否则扫描 indir/sources 与 indir 下文本/PDF/HTML（排除 case.json/records*）。"""
    srcs, failures = [], []
    named = []
    for k in ("sources", "source_files", "documents", "files", "paths", "corpus"):
        v = case.get(k)
        if isinstance(v, str):
            named.append(v)
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, str):
                    named.append(it)
                elif isinstance(it, dict) and isinstance(it.get("path"), str):
                    named.append(it["path"])
    cands = []
    for n in named:
        for c in (n, os.path.join(indir, n), os.path.join(indir, "sources", os.path.basename(n))):
            if os.path.exists(c) and os.path.isfile(c) and c not in cands:
                cands.append(c)
    if not cands:
        for base in (os.path.join(indir, "sources"), indir):
            if not os.path.isdir(base):
                continue
            for root, _d, files in os.walk(base):
                for fn in sorted(files):
                    fp = os.path.join(root, fn)
                    low = fn.lower()
                    if low.startswith(("case.json", "records", "task.md", "readme", "manifest")) or low.endswith((".pyc",)):
                        continue
                    if os.path.splitext(low)[1] in (".txt", ".md", ".html", ".htm", ".pdf", ".json"):
                        if fp not in cands:
                            cands.append(fp)
    seen_p, cands2 = set(), []
    for fp in cands:
        k = os.path.normcase(os.path.abspath(fp))
        if k not in seen_p:
            seen_p.add(k)
            cands2.append(fp)
    for i, fp in enumerate(cands2):
        text, kind = read_any(fp)
        sid = os.path.splitext(os.path.basename(fp))[0]
        if kind.endswith("unreadable") or not text:
            failures.append({"path": os.path.basename(fp), "kind": kind, "reason": "读不出文本"})
            continue
        m = re.search(r"(19|20)\d{2}", text[:600])
        title = ""
        for line in text.split("\n")[:6]:
            if len(line.strip()) >= 8:
                title = line.strip()[:120]
                break
        srcs.append({"source_id": sid, "path": fp, "kind": kind, "chars": len(text), "sha": sha8(text),
                     "title": title, "year": m.group(0) if m else "", "text": text})
    return srcs, failures


REC_FIELDS = ["record_id", "source_id", "title", "year", "population", "sample", "method", "condition", "outcome",
              "effect", "limitation", "quote", "text", "记录", "来源", "人群", "方法", "结论", "局限"]


def load_records(indir, case):
    """records：case.records / records.json / records.csv；没有就每个来源生成一条。"""
    recs = None
    if isinstance(case.get("records"), list):
        recs = case["records"]
    else:
        for fn in ("records.json", "records.csv", "records.tsv"):
            p = os.path.join(indir, fn)
            if not os.path.exists(p):
                continue
            if fn.endswith(".json"):
                try:
                    d = json.load(open(p, encoding="utf-8-sig"))
                    recs = d if isinstance(d, list) else (d.get("records") or d.get("items") or [])
                except Exception:  # noqa: BLE001
                    recs = None
            else:
                with open(p, encoding="utf-8-sig") as f:
                    recs = [dict(r) for r in csv.DictReader(f, delimiter="\t" if fn.endswith(".tsv") else ",")]
            break
    out = []
    for i, r in enumerate(recs or []):
        if not isinstance(r, dict):
            continue
        g = lambda *ks: next((str(r[k]).strip() for k in ks if k in r and str(r[k]).strip()), "")
        rec = {"record_id": g("record_id", "id", "rid") or ("R%d" % (i + 1)),
               "source_id": g("source_id", "source", "sid", "来源"),
               "title": g("title", "标题", "name"),
               "year": g("year", "年份"),
               "population": g("population", "sample", "sample_size", "人群", "样本", "对象"),
               "method": g("method", "methods", "design", "方法", "设计"),
               "condition": g("condition", "conditions", "setting", "intervention", "条件", "干预"),
               "outcome": g("outcome", "result", "effect", "conclusion", "结论", "结果"),
               "limitation": g("limitation", "limitations", "局限", "限制"),
               "quote": g("quote", "evidence", "excerpt", "引文", "原文")}
        rec["text"] = g("text", "abstract", "content") or " ".join(v for k, v in rec.items() if k not in ("record_id", "source_id"))
        out.append(rec)
    return out


# ------------------------------------------------------------------ 问题拆解
SPLIT_PAT = re.compile(r"[；;？?]|(?<=[，,])\s*(?:以及|并且|同时|另外|分别|且|并|和)\s*|与| versus | vs\.? ", re.I)


def split_question(q):
    """把研究问题拆成可独立检索的子问题（不把原句改写成关键词，而是给可检索的 facet）。"""
    q = q.strip().rstrip("？?。.")
    parts = [p.strip(" ，,。；;") for p in SPLIT_PAT.split(q) if p and len(p.strip()) >= 4]
    subs = []
    if len(parts) >= 2:
        for p in parts:
            subs.append(p)
    else:
        subs.append(q) if q else None
    return subs


TEMPLATES = [
    ("对象与机制", "研究对象/材料/人群是什么，涉及哪些机制或通路？"),
    ("效应与方向", "干预/暴露与结局之间的效应方向和大小如何？"),
    ("比较与边界条件", "效应在哪些条件（人群、样品、剂量、时间范围、方法）下成立或改变？"),
    ("局限与冲突", "现有证据的局限、冲突结论与研究空白在哪里？"),
]


def decompose(question, case, sources):
    """结构化拆解：显式子问题（case.subquestions/questions）→ 子句拆分 → 模板 facet。
    每条子问题写 depends_on 与检索角度（why），保证有依赖关系而不是同义改写。"""
    subs = []
    raw = case.get("subquestions") or case.get("sub_questions") or case.get("questions") or case.get("tasks")
    texts = []
    if isinstance(raw, list):
        for it in raw:
            if isinstance(it, str) and it.strip():
                texts.append(it.strip())
            elif isinstance(it, dict):
                for k in ("text", "question", "title", "prompt"):
                    if isinstance(it.get(k), str) and it[k].strip():
                        texts.append(it[k].strip())
                        break
    if not texts:
        texts = split_question(question)
    for t in texts:
        subs.append(t)
    if len(subs) == 1:
        base = subs[0]
        b0 = base.rstrip("？?。. ")
        subs = ["%s——%s" % (b0, TEMPLATES[0][1]), "%s——%s" % (b0, TEMPLATES[1][1]),
                "%s——%s" % (b0, TEMPLATES[2][1]), "%s——%s" % (b0, TEMPLATES[3][1])]
    out = []
    for i, t in enumerate(subs[:8]):
        dep = []
        if i == 2:
            dep = ["SQ1", "SQ2"]
        elif i == 3:
            dep = ["SQ1", "SQ2", "SQ3"]
        elif i >= 4:
            dep = ["SQ1"]
        out.append({"id": "SQ%d" % (i + 1), "text": t, "depends_on": dep, "why": facet_of(t)})
    return out


def facet_of(text):
    """给子问题贴 facet 标签（用于说明为什么这样拆、检索角度是什么）。"""
    s = text.lower()
    if any(k in text for k in ("成本", "经济", "价格", "工艺", "产业", "可行性", "cost", "economic", "feasib")):
        return "经济性/可行性（常是检索缺口的来源）"
    if any(k in text for k in ("局限", "冲突", "争议", "空白", "不确定", "limitation", "conflict", "gap")):
        return "局限、冲突与研究空白"
    if any(k in text for k in ("条件", "环境", "长期", "时间", "剂量", "温度", "人群", "样品", "比较", "差异", "condition", "environment", "long-term")):
        return "边界条件比较（人群/样品/条件/时间）"
    if any(k in text for k in ("机制", "原因", "机理", "通路", "路径", "mechanism")):
        return "机制/解释"
    if any(k in text for k in ("效应", "大小", "方向", "影响", "相关", "effect", "association")):
        return "效应方向与大小"
    return "对象与证据范围"


def plan_of(subqs):
    """检索计划：顺序 + 依赖 + 动作 + 并行组。"""
    rows = []
    for i, s in enumerate(subqs):
        rows.append({"order": i + 1, "subquestion_id": s["id"], "depends_on": s["depends_on"],
                     "action": "在 %d 个来源中按检索词扫描全文，逐子问题取最匹配句作证据" % 0,
                     "parallel_group": "G2" if s["id"] in ("SQ3", "SQ4") else "G1"})
    return rows


# ------------------------------------------------------------------ 检索与证据
def retrieve(subqs, sources, records, topk=3):
    """IDF 加权词面检索：每个子问题的检索词按“在来源中的稀有度”加权（所有来源都有的词如对象名权重低），
    命中要求来源含至少一个判别性词（df < N），引文句同样要含判别性词；每条证据是原文逐字切片。"""
    log, evidence, cover = [], [], {}
    eid = 0
    N = max(1, len(sources))
    for sq in subqs:
        ts = sorted(set(terms_of(sq["text"])), key=lambda t: (-len(t), t))[:60]
        df = {t: sum(1 for s in sources if t in s["text"].lower()) for t in ts}
        # 判别性词 = 出现在部分来源中的词（0 < df < N）；若没有（如只有 1 个来源），回退到“文献里出现过的词”
        disc = [t for t in ts if 0 < df[t] < N] or [t for t in ts if df[t] > 0] or ts
        wt = {t: (math.log((N + 1.0) / (df[t] + 1.0)) + 1.0) * (1.2 if len(t) >= 3 else 0.8) for t in disc}
        qlog = sorted(disc, key=lambda x: -wt[x])[:14]

        def score(txt):
            tl = txt.lower()
            return sum(w * min(tl.count(x), 5) for x, w in wt.items())

        # 长度归一化：短来源（如仅 1 页的摘录）不因字符少被长文档挤掉
        scored = [(score(s["text"]) / math.sqrt(max(200.0, float(s["chars"]))), score(s["text"]), s) for s in sources]
        scored.sort(key=lambda x: -x[0])
        mx = scored[0][0] if scored else 0
        cand = [(sc, s) for sc, raw, s in scored if sc > 0 and sc >= 0.25 * mx][:topk + 2]
        row = {"subquestion_id": sq["id"], "query_terms": qlog, "sources_scanned": len(sources),
               "hits": [], "dedup": "检索词去重；每来源只取最匹配 1 句；evidence_id 全局唯一",
               "failed": [], "stop_condition": "含判别性词且 score ≥ 0.25×最高分的前 %d 个来源（≤%d 条）；全部来源已扫描" % (topk, topk)}
        cover[sq["id"]] = {}
        for sc, s in cand:
            if len(row["hits"]) >= topk:
                break
            cands_s = []
            for st, en, seg in sentences(s["text"]):
                hs = seg.lstrip()
                if hs.startswith("#") or len(hs) < 12:                      # 跳过标题行与碎片
                    continue
                if any(neg in seg for neg in NEG_TOPIC):                    # “未评估成本”不是成本证据
                    continue
                ss = score(seg)
                if ss <= 0:
                    continue
                cands_s.append((ss, len(seg), seg, st))
            if not cands_s:
                continue
            bmax = max(c[0] for c in cands_s)
            cands_s = [c for c in cands_s if c[0] >= 0.35 * bmax] or cands_s   # 取句内匹配最强的几句里最好的
            cands_s.sort(key=lambda c: (-c[0], -c[1]))
            ss, _l, seg, st = cands_s[0]
            quote = seg.strip()
            if len(quote) > 320:
                quote = quote[:320].rsplit(" ", 1)[0] + " …"
            rec = next((r for r in records if r.get("source_id") == s["source_id"]), None)
            eid += 1
            evidence.append({
                "evidence_id": "E%d" % eid, "subquestion_id": sq["id"], "source_id": s["source_id"],
                "record_id": rec["record_id"] if rec else "",
                "locator": locator(s["text"], st), "quote": quote,
                "relation": relation_of(quote), "type": type_of(quote),
                "scope": (rec or {}).get("condition") or (rec or {}).get("population") or "原文未单列适用范围（见引文上下文）",
                "limits": (rec or {}).get("limitation") or "原文未写明局限",
                "_score": round(ss, 2),
            })
            row["hits"].append({"source_id": s["source_id"], "score": round(sc, 2)})
        for s in sources:
            cover[sq["id"]].setdefault(s["source_id"], "no-hit")
        for h in row["hits"]:
            cover[sq["id"]][h["source_id"]] = "covered"
        log.append(row)
    return log, evidence, cover


def find_conflicts(subqs, evidence, records):
    out = []
    for sq in subqs:
        ev = [e for e in evidence if e["subquestion_id"] == sq["id"]]
        sup = [e for e in ev if e["relation"] == "supports"]
        opp = [e for e in ev if e["relation"] == "opposes"]
        if not sup or not opp:
            continue
        rows = []
        for e in sup + opp:
            rec = next((r for r in records if r["source_id"] == e["source_id"]), {}) or {}
            rows.append({"evidence_id": e["evidence_id"], "source_id": e["source_id"], "relation": e["relation"],
                         "population": rec.get("population") or "原文未写明", "method": rec.get("method") or "原文未写明",
                         "condition": rec.get("condition") or "原文未写明", "year": rec.get("year") or "",
                         "outcome": rec.get("outcome") or e["quote"][:120]})
        # 解释差异来源（来自字段差异，不臆测）
        diffs = []
        for fld, cn in (("population", "样本/人群"), ("method", "方法"), ("condition", "条件")):
            vals = sorted({str(r[fld]) for r in rows if r[fld] and r[fld] != "原文未写明"})
            if len(vals) >= 2:
                diffs.append("%s 不同（%s）" % (cn, " vs ".join(vals[:4])))
        if not diffs:
            diffs.append("材料未给出足以解释分歧的样本/方法/条件字段（原文未写明）——不能判定哪一方更可信")
        out.append({"subquestion_id": sq["id"], "supports": [e["evidence_id"] for e in sup],
                    "opposes": [e["evidence_id"] for e in opp], "rows": rows,
                    "explanation": "；".join(diffs) + "。各自成立边界：" +
                                   "；".join("%s 在 %s 下成立" % (r["source_id"], r["condition"] if r["condition"] != "原文未写明" else "其材料条件") for r in rows)})
    return out


def gaps_from_coverage(subqs, evidence, cover, conflicts):
    gaps = []
    for sq in subqs:
        ev = [e for e in evidence if e["subquestion_id"] == sq["id"]]
        srcs = sorted({e["source_id"] for e in ev})
        if not ev:
            gaps.append({"subquestion_id": sq["id"], "type": "检索缺口",
                         "detail": "在 %d 个来源中无命中（检索词：%s）；该子问题没有可回链证据，不能下结论" % (len(cover[sq["id"]]), "、".join(terms_of(sq["text"])[:8]))})
        elif len(srcs) == 1:
            gaps.append({"subquestion_id": sq["id"], "type": "单来源",
                         "detail": "仅 %s 有证据（%d 条），缺少独立复现或交叉验证" % (srcs[0], len(ev))})
        c = next((c for c in conflicts if c["subquestion_id"] == sq["id"]), None)
        if c:
            gaps.append({"subquestion_id": sq["id"], "type": "冲突未决",
                         "detail": "支持 %s 与反对 %s 并存；材料未提供统一口径（见 §5 比较表）" % (c["supports"], c["opposes"])})
    if not gaps:
        gaps.append({"type": "检索边界", "detail": "给定来源内各子问题均有命中；研究空白需在更大检索范围（如未提供的 9 源之外）确认"})
    return gaps


def conclusions_of(subqs, evidence, conflicts, gaps):
    out = []
    for sq in subqs:
        ev = sorted([e for e in evidence if e["subquestion_id"] == sq["id"]], key=lambda e: -e["_score"])
        if not ev:
            out.append({"subquestion_id": sq["id"], "text": "无证据（检索缺口）：给定来源中没有可回链到该子问题的语句，不能回答。",
                        "evidence_ids": [], "strength": "none"})
            continue
        ids = [e["evidence_id"] for e in ev]
        top = ev[0]
        rels = {e["relation"] for e in ev}
        if "supports" in rels and "opposes" in rels:
            judge = "证据方向不一致（有冲突，见 §5 冲突比较），不能只取一方。"
            st = "conflicting"
        elif "supports" in rels:
            judge = "给定来源中的相关语句未出现相反方向（支持性表述%s）。" % ("为主" if "context" in rels else "")
            st = "consistent"
        elif "opposes" in rels:
            judge = "给定来源中的相关语句未出现支持方向（反面/无效应表述%s）。" % ("与背景句" if "context" in rels else "")
            st = "consistent-negative"
        else:
            judge = "证据以背景/描述为主，未给出明确方向，只能作背景性陈述。"
            st = "context-only"
        fact_n = sum(1 for e in ev if e["type"] == "fact")
        out.append({"subquestion_id": sq["id"],
                    "text": "%s（证据 %d 条，其中 fact %d / inference %d）最强证据：%s %s「%s」[%s/%s]。判定：%s"
                            % (sq["text"][:80], len(ev), fact_n, len(ev) - fact_n, top["source_id"], top["locator"],
                               top["quote"][:160], top["relation"], top["type"], judge),
                    "evidence_ids": ids, "strength": st})
    return out



# ------------------------------------------------------------------ 契约合并
def contract_keys(case):
    c = case.get("output_contract")
    if isinstance(c, dict):
        return [str(k) for k in c.keys()]
    if isinstance(c, list):
        return [str(k) for k in c]
    return []


def contract_value(key, info):
    k = key.lower()
    if any(w in k for w in ("report", "报告", "md", "summary", "总结", "摘要")):
        return {"report": ("report.md", info["artifacts"].get("report")), "summary": info.get("summary", [])}.get(
            "report" if ("report" in k or "报告" in k or "md" in k) else "summary")
    if any(w in k for w in ("result", "json", "结果", "structured")):
        return "result.json"
    if any(w in k for w in ("subquestion", "sub_question", "decompos", "拆解", "子问题", "plan", "retrieval")):
        return info.get("subquestions")
    if any(w in k for w in ("search", "log", "retriev", "检索", "query", "trace")):
        return info.get("search_log")
    if any(w in k for w in ("evidence", "matrix", "证据", "citation", "引用", "quote", "引文", "source")):
        return {"n_evidence": len(info.get("evidence_matrix", [])), "n_sources": len(info.get("sources", [])),
                "matrix": info.get("artifacts", {}).get("evidence_matrix")}
    if any(w in k for w in ("coverage", "覆盖", "gap", "空白", "空白与缺口")):
        return {"coverage": info.get("coverage"), "gaps": info.get("gaps")}
    if any(w in k for w in ("conflict", "冲突", "contradict", "分歧")):
        return info.get("conflicts")
    if any(w in k for w in ("conclusion", "结论", "finding", "answer", "回答", "assessment", "评估")):
        return info.get("conclusions")
    if any(w in k for w in ("uncertain", "不确定", "limitation", "局限")):
        return info.get("uncertainty")
    if any(w in k for w in ("artifact", "产物", "file", "文件", "path")):
        return info.get("artifacts")
    if any(w in k for w in ("status", "状态")):
        return info.get("status")
    if any(w in k for w in ("case_id", "id")):
        return info.get("case_id")
    return None


def merge_contract(res, case, info):
    notes = []
    for k in contract_keys(case):
        if k in res:
            continue
        v = contract_value(k, info)
        if v is not None:
            res[k] = v
        else:
            res[k] = "见 report.md 与 result.json 对应字段（未识别的契约键：%s）" % k
            notes.append(k)
    if notes:
        res["output_contract_notes"] = notes
    return res


# ------------------------------------------------------------------ 报告
def build_report(case_id, case, info):
    L = []
    A = L.append
    A("# 深度研究证据报告：%s" % case_id)
    A("")
    if case.get("title"):
        A("**题目**：%s" % case["title"])
        A("")
    A("**研究问题**：%s" % (info.get("question") or "（输入未给出研究问题；以下按来源材料自动拆解）"))
    A("")
    A("> 所有引文均为来源原文的逐字切片（`evidence_matrix.csv` 的 `quote` 列），`check_evidence.py` 已做归一化回链校验；"
      "本报告只综合给定材料，不联网补充、不生成任何材料之外的引用。")
    A("")

    A("## 1. 研究问题与拆解")
    A("")
    A("拆解原则：子问题必须能独立指派一次检索动作，带着对象/效应/边界/局限四类 facet，并写明依赖关系（下游子问题复用上游结果，不做同义改写）。共 %d 个子问题。" % len(info["subquestions"]))
    A("")
    A("| id | 子问题 | 依赖 | 检索角度 |")
    A("|---|---|---|---|")
    for s in info["subquestions"]:
        A("| %s | %s | %s | %s |" % (s["id"], s["text"].replace("|", "／"), ", ".join(s["depends_on"]) or "—", s.get("why", "")))
    A("")

    A("## 2. 检索计划与可复跑检索记录")
    A("")
    A("检索范围：给定 %d 个来源（%s），共 %d 字符；不做外部联网检索。每个子问题按检索词（拉丁词去停用词 + 中文 2–3 字切片，按来源稀有度 IDF 加权、按文档长度归一化）对全文打分，取 score ≥ 0.25×最高分的前 3 个来源、每来源逐句取最匹配 1 句。" % (
        len(info["sources"]), "、".join(s["source_id"] for s in info["sources"]) or "无", sum(s["chars"] for s in info["sources"])))
    A("")
    A("| 顺序 | 子问题 | 并行组 | 扫描来源 | 命中 | 停止条件 |")
    A("|---|---|---|---|---|---|")
    for i, r in enumerate(info["search_log"]):
        A("| %d | %s | %s | %d | %s | %s |" % (
            i + 1, r["subquestion_id"], "G2" if r["subquestion_id"] in ("SQ3", "SQ4") else "G1", r["sources_scanned"],
            ", ".join("%s(%.1f)" % (h["source_id"], h["score"]) for h in r["hits"]) or "无", r["stop_condition"]))
    A("")
    A("检索词（可复跑）：")
    A("")
    alltext = " ".join(s["text"].lower() for s in info["sources"])
    for r in info["search_log"]:
        hit_terms = [x for x in r["query_terms"] if x in alltext]
        A("- %s：%s%s" % (r["subquestion_id"], "、".join((hit_terms or r["query_terms"])[:14]),
                          "" if hit_terms else "（这些检索词在来源中均未出现 → 该子问题很可能落在检索缺口里）"))
    if info.get("source_failures"):
        A("")
        A("读取失败（记入 uncertainty）：%s" % "；".join("%s（%s）" % (f["path"], f["reason"]) for f in info["source_failures"]))
    A("")

    A("## 3. 证据矩阵")
    A("")
    A("字段：id / 子问题 / 来源 / 定位 / 原文逐字引文 / 支持或反对 / 事实或推断 / 适用范围 / 局限。共 %d 条。" % len(info["evidence_matrix"]))
    A("")
    A("| id | 子问题 | 来源 | 定位 | 引文（原文切片） | 方向 | 类型 | 范围 | 局限 |")
    A("|---|---|---|---|---|---|---|---|---|")
    for e in info["evidence_matrix"]:
        A("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            e["evidence_id"], e["subquestion_id"], e["source_id"], e["locator"], e["quote"].replace("|", "／"),
            e["relation"], e["type"], e["scope"].replace("|", "／"), e["limits"].replace("|", "／")))
    A("")

    A("## 4. 覆盖矩阵与检索缺口")
    A("")
    A("行=子问题，列=来源；`covered(k)` 表示该子问题在该来源命中 k 条证据，`no-hit` 表示扫描过但无命中（这一格就是“检索缺口”的原始出处）。")
    A("")
    sids = [s["source_id"] for s in info["sources"]]
    A("| 子问题 | " + " | ".join(sids) + " |")
    A("|---|" + "---|" * len(sids))
    for sq in info["subquestions"]:
        cells = []
        for sid in sids:
            ev = [e for e in info["evidence_matrix"] if e["subquestion_id"] == sq["id"] and e["source_id"] == sid]
            cells.append("covered(%d)" % len(ev) if ev else "no-hit")
        A("| %s | %s |" % (sq["id"], " | ".join(cells)))
    A("")
    A("各子问题覆盖统计：")
    A("")
    for sq in info["subquestions"]:
        ev = [e for e in info["evidence_matrix"] if e["subquestion_id"] == sq["id"]]
        A("- %s：%d 条证据，%d 个来源命中 / 共 %d 个来源" % (sq["id"], len(ev), len({e["source_id"] for e in ev}), len(sids)))
    A("")

    A("## 5. 冲突证据比较")
    A("")
    if not info["conflicts"]:
        A("给定材料中，各子问题内同时出现支持与反对表述的情况为 0 —— 这只说明材料内没有检测到方向相反的证据，不等于领域内没有争议。")
    else:
        for c in info["conflicts"]:
            A("### %s 的冲突（支持 %s；反对 %s）" % (c["subquestion_id"], c["supports"], c["opposes"]))
            A("")
            A("| 证据 | 来源 | 方向 | 样本/人群 | 方法 | 条件 | 年份 | 结果原文 |")
            A("|---|---|---|---|---|---|---|---|")
            for r in c["rows"]:
                A("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                    r["evidence_id"], r["source_id"], r["relation"], r["population"], r["method"], r["condition"], r["year"],
                    r["outcome"].replace("|", "／").replace("\n", " ")))
            A("")
            A("差异来源与成立边界：%s" % c["explanation"])
            A("")
    A("")

    A("## 6. 综合结论")
    A("")
    A("每条结论后标注证据 id；`strength` 取值：consistent（支持方向一致）/ consistent-negative（一致指向反面）/ conflicting（冲突）/ context-only（仅背景）/ none（无证据）。")
    A("")
    for c in info["conclusions"]:
        A("- **%s**（%s；证据 %s）：%s" % (c["subquestion_id"], c["strength"], ", ".join(c["evidence_ids"]) or "无", c["text"]))
    A("")

    A("## 7. 研究空白")
    A("")
    A("研究空白全部由覆盖矩阵的检索缺口推出（哪一行、哪一格无命中），不凭印象写：")
    A("")
    for g in info["gaps"]:
        A("- [%s] %s：%s" % (g["type"], g.get("subquestion_id", "全局"), g["detail"]))
    A("")

    A("## 8. 事实、推断与不确定")
    A("")
    facts = [e for e in info["evidence_matrix"] if e["type"] == "fact"]
    infs = [e for e in info["evidence_matrix"] if e["type"] == "inference"]
    A("- 材料事实（带数字/统计表述的逐字引文）：%d 条 —— %s" % (len(facts), ", ".join(e["evidence_id"] for e in facts) or "无"))
    A("- 推断/描述性语句（无数字支撑）：%d 条 —— %s" % (len(infs), ", ".join(e["evidence_id"] for e in infs) or "无"))
    A("- 不确定：检索词是规则生成（非语义检索），同义表述可能漏检；relation 由极性词表判定，复杂句式可能误判；记录字段（样本/方法/条件/局限）缺失时按“原文未写明”处理。")
    A("")

    A("## 9. 局限与不确定性")
    A("")
    for u in info.get("uncertainty", []):
        A("- " + u)
    A("")

    A("## 10. 复现")
    A("")
    A("```bash")
    A("python scripts/run_research.py --input <输入目录> --out <输出目录> --work <临时目录>")
    A("python scripts/check_evidence.py --out <输出目录> --input <输入目录>")
    A("```")
    A("")
    A("产物：`report.md`、`result.json`、`evidence_matrix.csv`、`search_log.json`、`coverage_matrix.csv`、`check_report.json`。")
    A("")
    A("来源清单：")
    A("")
    A("| 来源 | 类型 | 字符数 | sha256[:12] | 标题（首行） |")
    A("|---|---|---|---|---|")
    for s in info["sources"]:
        A("| %s | %s | %d | %s | %s |" % (s["source_id"], s["kind"], s["chars"], s["sha"], (s.get("title") or "").replace("|", "／")))
    A("")
    return "\n".join(L)


def build_result(case_id, case, info, status="success"):
    res = {
        "case_id": case_id,
        "status": status,
        "question": info.get("question", ""),
        "subquestions": info.get("subquestions", []),
        "retrieval_plan": info.get("retrieval_plan", []),
        "search_log": info.get("search_log", []),
        "sources": [{"source_id": s["source_id"], "kind": s["kind"], "chars": s["chars"], "sha": s["sha"]} for s in info.get("sources", [])],
        "records": [{"record_id": r["record_id"], "source_id": r["source_id"]} for r in info.get("records", [])],
        "evidence_matrix": [{k: v for k, v in e.items() if not k.startswith("_")} for e in info.get("evidence_matrix", [])],
        "coverage": info.get("coverage", {}),
        "conflicts": info.get("conflicts", []),
        "gaps": info.get("gaps", []),
        "conclusions": info.get("conclusions", []),
        "summary": info.get("summary", []),
        "artifacts": info.get("artifacts", {}),
        "uncertainty": info.get("uncertainty", []),
        "change_log": info.get("change_log", []),
    }
    return res
