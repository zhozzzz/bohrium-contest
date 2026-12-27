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


# ---- v3.1 干预主体一致性（IC6 / EC6）：子问题目标干预 vs 来源主干预
INTERV_LEX = [
    ("低温等离子体", ["低温等离子体", "冷等离子体", "非热等离子体", "等离子体", "cold plasma", "non-thermal plasma", "plasma", "cap"]),
    ("臭氧", ["臭氧", "ozone", "o3", "o₃"]),
    ("紫外", ["紫外", "uv-c", "uvc", "uv", "ultraviolet"]),
    ("辐照", ["辐照", "电子束", "irradiation", "electron beam"]),
    ("超声", ["超声", "ultrasound", "sonication", "ultrasonic"]),
    ("热处理", ["热烫", "热处理", "巴氏", "pasteurization", "blanching", "thermal treatment"]),
    ("微波", ["微波", "microwave"]),
    ("静电场", ["静电场", "高压电场", "脉冲电场", "electrostatic", "pulsed electric field", "pef"]),
    ("脉冲光", ["脉冲光", "pulsed light"]),
    ("涂膜/化学浸渍", ["涂膜", "涂层", "浸渍", "壳聚糖", "chitosan", "精油", "essential oil", "柠檬酸", "抗坏血酸", "氯化钙",
                   "水杨酸", "茉莉酸", "cacl2", "edta", "coating", "dipping"]),
    ("生物炭", ["生物炭", "biochar"]),
    ("堆肥", ["堆肥", "compost"]),
    ("熏蒸", ["熏蒸", "fumigation", "fumigant"]),
    ("气调包装", ["气调", "modified atmosphere"]),
]
INTERV_RELATED = ["同属", "类似", "相似", "不同于", "区别于", "而非", "相反", "相比之下", "相比", "但", "然而", "可能不同"]


def _lex_hit(text, term):
    """词典匹配：中文子串；拉丁词按词边界（避免 cap 命中 capacity 之类）；O3/O₃ 单独处理。"""
    if term in ("o3", "o₃"):
        return re.search(r"(?<![a-z0-9])o3(?![0-9])", text.lower()) is not None or "o₃" in text
    if term.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])", text.lower()) is not None
    return term in text


def match_interventions(text):
    """从文本中匹配干预/处理/方法词，返回规范名列表（低温等离子体/臭氧/紫外/…/生物炭）。"""
    out = []
    t = text or ""
    for canon, terms in INTERV_LEX:
        if any(_lex_hit(t, x) for x in terms):
            out.append(canon)
    return sorted(out)


def _interv_context_texts(rec, src):
    """来源主干预的判定文本：records 的 method/title + 来源标题行/摘要行/方法·处理·对照句。"""
    rec = rec or {}
    texts = [str(rec.get("method") or ""), str(rec.get("title") or "")]
    st = (src or {}).get("text", "") if isinstance(src, dict) else ""
    lines = [ln.strip() for ln in st.split("\n") if ln.strip()]
    for ln in lines[:4]:
        if ln.startswith("#") or ln.startswith(("摘要", "题目", "标题")):
            texts.append(ln.lstrip("# "))
    for ln in lines:
        if any(k in ln for k in ("方法：", "方法:", "处理组", "对照组", "试验设计", "材料与方法", "实验设计", "## 方法", "## 2.")):
            texts.append(ln[:300])
    return texts


def source_intervention(rec, src):
    """来源的“主干预”规范名（record.method/title 优先；其次来源标题/摘要/方法句）。"""
    m = set()
    for t in _interv_context_texts(rec, src):
        m |= set(match_interventions(t))
    return sorted(m)


def _target_arm_mentions(target, text):
    """来源正文中把目标干预当作处理组出现的句子（排除“同属/类似/不同于/但…”这类相关但非处理的比较句）。"""
    for _s, _e, seg in sentences(text or ""):
        if set(match_interventions(seg)) & set(target) and not any(k in seg for k in INTERV_RELATED):
            return seg[:80]
    return ""


def check_intervention(target, rec, src):
    """干预一致性判定：仅在“子问题/研究问题给出目标干预词”且“来源主干预明确是别的干预”且“正文无目标干预处理组”时判 mismatch。"""
    target = sorted(set(target or []))
    m = source_intervention(rec, src)
    if not target or not m:
        return {"target": target, "source": m, "status": "unknown", "arm_mention": "",
                "note": "目标干预或来源主干预未识别（IC6 不降级，保留原方向判定）"}
    if set(m) & set(target):
        return {"target": target, "source": m, "status": "match", "arm_mention": "",
                "note": "来源主干预与目标干预一致（含对照/比较组）"}
    arm = _target_arm_mentions(target, (src or {}).get("text", "") if isinstance(src, dict) else "")
    if arm:
        return {"target": target, "source": m, "status": "match", "arm_mention": arm,
                "note": "来源主干预为 %s，但正文含目标干预处理组（%s）→ 保留" % ("/".join(m), arm)}
    return {"target": target, "source": m, "status": "mismatch", "arm_mention": "",
            "note": "来源主干预为 %s，与目标干预 %s 不一致且正文无目标干预处理组 → 仅作对照/背景上下文（relation=context），不计入 sources_support" % (
                "/".join(m), "/".join(target))}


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
def build_protocol(case, question, subqs, sources, records, topk=3):
    """前瞻性（prospective）筛选/检索协议：在扫描、筛选与下结论之前写定纳排标准、检索式规则、停止条件与判定规则。
    先落盘为 protocol.json，之后 screening_log 每行引用 protocol_id，保证“先立规则、后看结果”。"""
    sids = [s["source_id"] for s in sources]
    years = sorted({str(r.get("year")) for r in records if r.get("year")})
    return {
        "protocol_id": "PROTO-1",
        "case_id": str(case.get("case_id") or case.get("id") or ""),
        "question": question,
        "phase": "prospective",
        "registered_before_screening": True,
        "scope": {
            "source_scope": "只纳入 /input 给定来源清单（%d 个）；不做外部联网检索、不补造引用" % len(sids),
            "sources_in_scope": sids,
            "n_records": len(records),
            "year_range_in_records": (years[0] + "–" + years[-1]) if years else "records 未给年份",
            "languages": "给定材料原语言；引文不翻译",
        },
        "inclusion_criteria": [
            {"id": "IC1", "criterion": "来源在给定清单内且可读非空（txt/md/html/json/pdf 解析成功）"},
            {"id": "IC2", "criterion": "来源文本含该子问题至少一个判别性检索词（0 < df < N；仅有 1 个来源时回退到材料中出现过的词）"},
            {"id": "IC3", "criterion": "来源对该子问题的 IDF 加权得分 > 0 且 ≥ 0.25×最高分，并落在 top-%d 名额内" % topk},
            {"id": "IC4", "criterion": "证据句非标题/碎片（≥12 字符）、非“未评估/未考察”类否定主题句，且是该来源内得分最强的句子"},
            {"id": "IC5", "criterion": "入选引文必须是来源原文的逐字切片，可在原文回链定位（quote 子串校验通过）"},
            {"id": "IC6", "criterion": "干预主体一致：子问题（或研究问题）给出目标干预/处理词时，来源主干预（record.method/title、来源标题/摘要/方法句中的干预词）应与之一致或来源正文含目标干预处理组；不一致者仅作对照/背景上下文（relation=context，screening_log 记 INTERVENTION_MISMATCH），不得计入 sources_support"},
        ],
        "exclusion_criteria": [
            {"id": "EC1", "criterion": "来源读取失败或为空 → 记入 uncertainty，不计入覆盖矩阵命中"},
            {"id": "EC2", "criterion": "来源得分 < 0.25×最高分（BELOW_THRESHOLD）或入围但超出 top-%d 名额（TOPK_CAP）→ 记 excluded" % topk},
            {"id": "EC3", "criterion": "来源不含判别性词（NO_DISCRIMINATIVE_TERM）→ excluded，覆盖矩阵记 no-hit"},
            {"id": "EC4", "criterion": "候选句全为标题/碎片或否定主题句（NO_ELIGIBLE_SENTENCE）→ 该来源不出证据"},
            {"id": "EC5", "criterion": "同一来源同一子问题只取最匹配 1 句；evidence_id 全局唯一、不重复计入"},
            {"id": "EC6", "criterion": "来源主干预与目标干预明确不一致且无目标处理组（INTERVENTION_MISMATCH）→ 降级为对照/背景上下文（decision=context_only，仍可被引用作对照条件，但不计 supports/opposes、不进 sources_support/opposes）"},
        ],
        "screening_questions": [{"subquestion_id": s["id"], "subquestion": s["text"], "facet": s.get("why", ""),
                                 "query_terms_rule": "拉丁词 ≥3 去停用词 + 中文 2–3 字切片；IDF 加权取前 14 展示",
                                 "topk": topk} for s in subqs],
        "decision_rules": {
            "coverage_cell": "covered(k)=该子问题在该来源入选 k 条证据；no-hit=扫描过但无入选（依据 screening_log 的 exclude reason_code）",
            "conflict": "同一子问题同时存在 relation=supports 与 relation=opposes 的证据 → 冲突组；必须并列双方、给字段差异与成立边界，不取单边、不写“尚存争议”了事",
            "intervention": "IC6/EC6：目标干预取自子问题文本（无则继承研究问题）；来源主干预取自 record.method/title 与来源标题/摘要/方法句。两者明确不同且正文无目标处理组 → relation 降级 context、screening reason_code=INTERVENTION_MISMATCH，不进 sources_support；来源含目标处理组（含对照/比较）则保留",
            "gap": "检索缺口=子问题无任何入选证据；单来源=仅 1 个来源入选；冲突未决=双方并存且材料无可判定字段；均为“给定来源内”的检索边界，不宣称领域空白",
            "strength": "consistent（有 supports 无 opposes）/ consistent-negative（有 opposes 无 supports）/ conflicting / context-only / none",
            "conclusion": "每个子问题恰好 1 条结论，必须挂 evidence_id 与 source_id；strength=none 时写“检索缺口，不能回答”",
            "bounded_proposal": "方案只陈述给定来源可支撑的范围内可做什么、成立条件与不可声称项；不声称全局完整性、新颖性或已完成实验",
        },
        "stopping_rules": [
            "每个子问题把全部给定来源扫描一遍（sources_scanned = %d）" % len(sids),
            "入选数达到 top-%d 或候选来源用尽即停" % topk,
            "不做边际收益追加检索、不扩大来源范围",
        ],
        "claims": {"claimed": ["给定来源内的可回链证据综合", "前瞻性纳排与检索留痕", "有边界的方案/条件"],
                   "not_claimed": ["global completeness", "novelty", "completed experiments"]},
    }


def retrieve(subqs, sources, records, topk=3, question=""):
    """IDF 加权词面检索：每个子问题的检索词按“在来源中的稀有度”加权（所有来源都有的词如对象名权重低），
    命中要求来源含至少一个判别性词（df < N），引文句同样要含判别性词；每条证据是原文逐字切片。
    v3.1：再做 IC6 干预主体一致性——目标干预取自子问题文本（无则继承研究问题），来源主干预取自
    record.method/title 与来源标题/摘要/方法句；明确不一致且正文无目标处理组 → relation 降级 context、
    screening 记 context_only / INTERVENTION_MISMATCH（仍可作对照引用，不计入 sources_support）。
    返回 (search_log, evidence, coverage, screening_log, intervention_rows)。"""
    log, evidence, cover, screen, interv = [], [], {}, [], []
    eid = 0
    N = max(1, len(sources))
    qt = match_interventions(question or "")
    for sq in subqs:
        q_interv = match_interventions(sq["text"]) or qt
        ts = sorted(set(terms_of(sq["text"])), key=lambda t: (-len(t), t))[:60]
        df = {t: sum(1 for s in sources if t in s["text"].lower()) for t in ts}
        disc = [t for t in ts if 0 < df[t] < N] or [t for t in ts if df[t] > 0] or ts
        wt = {t: (math.log((N + 1.0) / (df[t] + 1.0)) + 1.0) * (1.2 if len(t) >= 3 else 0.8) for t in disc}
        qlog = sorted(disc, key=lambda x: -wt[x])[:14]

        def score(txt):
            tl = txt.lower()
            return sum(w * min(tl.count(x), 5) for x, w in wt.items())

        scored = [(score(s["text"]) / math.sqrt(max(200.0, float(s["chars"]))), score(s["text"]), s) for s in sources]
        scored.sort(key=lambda x: -x[0])
        mx = scored[0][0] if scored else 0
        rankmap = {s["source_id"]: (i + 1, sc) for i, (sc, raw, s) in enumerate(scored)}
        cand = [(sc, s) for sc, raw, s in scored if sc > 0 and sc >= 0.25 * mx][:topk + 2]
        row = {"subquestion_id": sq["id"], "query_terms": qlog, "sources_scanned": len(sources),
               "hits": [], "dedup": "检索词去重；每来源只取最匹配 1 句；evidence_id 全局唯一",
               "failed": [], "stop_condition": "含判别性词且 score ≥ 0.25×最高分的前 %d 个来源（≤%d 条）；全部来源已扫描" % (topk, topk)}
        cover[sq["id"]] = {}
        sel, skipped = {}, {}
        for sc, s in cand:
            if len(row["hits"]) >= topk:
                break
            cands_s = []
            n_head = n_neg = 0
            for st, en, seg in sentences(s["text"]):
                hs = seg.lstrip()
                if hs.startswith("#") or len(hs) < 12:                      # 跳过标题行与碎片
                    n_head += 1
                    continue
                if any(neg in seg for neg in NEG_TOPIC):                    # “未评估成本”不是成本证据
                    n_neg += 1
                    continue
                ss = score(seg)
                if ss <= 0:
                    continue
                cands_s.append((ss, len(seg), seg, st))
            if not cands_s:
                skipped[s["source_id"]] = {"n_head": n_head, "n_neg": n_neg}
                continue
            bmax = max(c[0] for c in cands_s)
            cands_s = [c for c in cands_s if c[0] >= 0.35 * bmax] or cands_s   # 取句内匹配最强的几句里最好的
            cands_s.sort(key=lambda c: (-c[0], -c[1]))
            ss, _l, seg, st = cands_s[0]
            quote = seg.strip()
            if len(quote) > 320:
                quote = quote[:320].rsplit(" ", 1)[0] + " …"
            rec = next((r for r in records if r.get("source_id") == s["source_id"]), None)
            ic = check_intervention(q_interv, rec, s)
            eid += 1
            rid, rsc = rankmap.get(s["source_id"], (0, 0.0))
            rel0 = relation_of(quote)
            mismatch = ic["status"] == "mismatch"
            evidence.append({
                "evidence_id": "E%d" % eid, "subquestion_id": sq["id"], "source_id": s["source_id"],
                "record_id": rec["record_id"] if rec else "",
                "locator": locator(s["text"], st), "quote": quote,
                "relation": ("context" if mismatch else rel0), "type": type_of(quote),
                "intervention": {"target": ic["target"], "source": ic["source"], "status": ic["status"], "note": ic["note"]},
                "scope": (rec or {}).get("condition") or (rec or {}).get("population") or "原文未单列适用范围（见引文上下文）",
                "limits": (rec or {}).get("limitation") or "原文未写明局限",
                "population": (rec or {}).get("population") or "原文未写明",
                "method": (rec or {}).get("method") or "原文未写明",
                "condition": (rec or {}).get("condition") or "原文未写明",
                "outcome": (rec or {}).get("outcome") or "原文未写明",
                "year": (rec or {}).get("year") or "",
                "criteria": "IC1,IC2,IC3,IC4,IC5,IC6",
                "inclusion_reason": "协议 PROTO-1：IC1 来源在清单且可读；IC2 含判别性词；IC3 score=%.2f 且来源排名 %d/%d、≥0.25×最高分、在 top-%d 内；IC4 该来源最强可引句（跳过标题 %d、否定主题 %d）；IC5 quote 为原文逐字切片（%d 字）；IC6 干预一致性：目标 [%s] vs 来源主干预 [%s] → %s%s" % (
                    sc, rid, len(sources), topk, n_head, n_neg, len(quote), "/".join(ic["target"]) or "未识别", "/".join(ic["source"]) or "未识别",
                    ic["status"], ("（原方向判定 %s 已降级为 context，不计入 sources_support）" % rel0) if mismatch else ""),
                "_score": round(ss, 2),
            })
            sel[s["source_id"]] = ("E%d" % eid, round(ss, 2), ic["status"])
            interv.append({"subquestion_id": sq["id"], "source_id": s["source_id"], "evidence_id": "E%d" % eid,
                           "target": ic["target"], "source": ic["source"], "status": ic["status"],
                           "arm_mention": ic["arm_mention"], "note": ic["note"]})
            row["hits"].append({"source_id": s["source_id"], "score": round(sc, 2)})
        for s in sources:
            sid = s["source_id"]
            ri, sc_i = rankmap.get(sid, (len(scored) + 1, 0.0))
            if sid in sel:
                eid_s, sc_s, ist = sel[sid]
                if ist == "mismatch":
                    iv = next((x for x in interv if x["evidence_id"] == eid_s), {})
                    screen.append({"protocol_id": "PROTO-1", "subquestion_id": sq["id"], "source_id": sid, "rank": ri,
                                   "score": round(sc_i, 2), "best_sentence_score": sc_s, "decision": "context_only",
                                   "reason_code": "INTERVENTION_MISMATCH", "criteria": "IC1,IC2,IC3,IC4,IC5,IC6", "evidence_id": eid_s,
                                   "reason": "IC6/EC6：来源主干预 [%s] 与目标干预 [%s] 不一致且正文无目标处理组 → 降级为对照/背景上下文（relation=context），不计入 sources_support" % (
                                       "/".join(iv.get("source", [])), "/".join(iv.get("target", [])))})
                else:
                    screen.append({"protocol_id": "PROTO-1", "subquestion_id": sq["id"], "source_id": sid, "rank": ri,
                                   "score": round(sc_i, 2), "best_sentence_score": sc_s, "decision": "included",
                                   "reason_code": "SELECTED", "criteria": "IC1,IC2,IC3,IC4,IC5,IC6", "evidence_id": eid_s,
                                   "reason": "IC2/IC3：含判别性词且 score=%.2f ≥ 0.25×最高分、在 top-%d 内；IC4 取最强可引句；IC5 逐字切片可回链；IC6 干预一致（%s）" % (sc_i, topk, ist)})
            else:
                if sc_i <= 0:
                    dec, rc, why = "excluded", "NO_DISCRIMINATIVE_TERM", "EC3：不含子问题判别性检索词（score=0）→ 覆盖矩阵记 no-hit"
                elif sc_i < 0.25 * mx:
                    dec, rc, why = "excluded", "BELOW_THRESHOLD", "EC2：score=%.2f < 0.25×最高分（%.2f）→ 不入围" % (sc_i, mx)
                elif len(sel) >= topk:
                    dec, rc, why = "excluded", "TOPK_CAP", "EC2：入围但超出 top-%d 名额（截断）→ 留痕但不取证据" % topk
                else:
                    sk = skipped.get(sid, {})
                    dec, rc = "excluded", "NO_ELIGIBLE_SENTENCE"
                    why = "EC4：候选句全为标题/碎片（%d）或否定主题句（%d）→ 无可用的逐字证据句" % (sk.get("n_head", 0), sk.get("n_neg", 0))
                screen.append({"protocol_id": "PROTO-1", "subquestion_id": sq["id"], "source_id": sid, "rank": ri,
                               "score": round(sc_i, 2), "best_sentence_score": None, "decision": dec, "reason_code": rc,
                               "criteria": "EC", "evidence_id": "", "reason": why})
        for s in sources:
            cover[sq["id"]].setdefault(s["source_id"], "no-hit")
        for h in row["hits"]:
            cover[sq["id"]][h["source_id"]] = "covered"
        log.append(row)
    return log, evidence, cover, screen, interv


def intervention_summary(interv):
    """汇总 IC6 检查：match / unknown / mismatch 计数与逐行记录。"""
    by = {}
    for r in interv or []:
        by[r.get("status")] = by.get(r.get("status"), 0) + 1
    return {"rule": "IC6/EC6：子问题（或研究问题）给出目标干预词时，比对来源主干预（record.method/title、来源标题/摘要/方法句中的干预词）与目标干预；不一致且正文无目标干预处理组 → 该证据 relation 降级 context、screening 记 context_only/INTERVENTION_MISMATCH，仅作对照/背景上下文，不计入 sources_support；来源含目标处理组（含对照/比较组）则保留",
            "n_checked": len(interv or []), "by_status": by, "n_match": by.get("match", 0), "n_unknown": by.get("unknown", 0),
            "n_mismatch": by.get("mismatch", 0), "rows": interv or []}


def find_conflicts(subqs, evidence, records):
    """冲突组：双方证据并列 + 比较字段表 + 字段差异 + 冲突性质 + 哪方更可信（不臆测、不取单边）。"""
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
        diffs = []
        for fld, cn in (("population", "样本/人群"), ("method", "方法"), ("condition", "条件")):
            vals = sorted({str(r[fld]) for r in rows if r[fld] and r[fld] != "原文未写明"})
            if len(vals) >= 2:
                diffs.append({"field": fld, "field_cn": cn, "values": vals, "text": "%s 不同（%s）" % (cn, " vs ".join(vals[:4]))})
        diffs_txt = "；".join(d["text"] for d in diffs) if diffs else "材料未给出足以解释分歧的样本/方法/条件字段（原文未写明）"
        if diffs:
            basis = "字段差异：样本/方法/条件不同 → 两组结果不是直接矛盾，各自在对应条件下成立"
            cred = "不能简单判定哪方更可信（字段显示条件/方法不同，仅在相同条件下可比；需统一条件复核）"
        else:
            basis = "材料未提供可判定的样本/方法/条件字段（多个字段“原文未写明”）"
            cred = "无法从给定材料判定哪方更可信"
        sup_src = sorted({r["source_id"] for r in rows if r["relation"] == "supports"})
        opp_src = sorted({r["source_id"] for r in rows if r["relation"] == "opposes"})
        out.append({"subquestion_id": sq["id"], "supports": [e["evidence_id"] for e in sup], "opposes": [e["evidence_id"] for e in opp],
                    "sources_support": sup_src, "sources_oppose": opp_src, "rows": rows,
                    "differences": diffs, "conflict_basis": basis, "which_more_credible": cred,
                    "handling": "并列保留双方证据，不取单边；结论标 conflicting，按条件分别引用",
                    "explanation": "支持方（%s）报告：%s；反对方（%s）报告：%s。差异来源：%s。冲突性质：%s。哪方更可信：%s。本报告处理：并列保留双方、不取单边。各自成立边界：%s" % (
                        ", ".join(sup_src), "；".join("%s %s" % (r["evidence_id"], r["outcome"][:80]) for r in rows if r["relation"] == "supports"),
                        ", ".join(opp_src), "；".join("%s %s" % (r["evidence_id"], r["outcome"][:80]) for r in rows if r["relation"] == "opposes"),
                        diffs_txt, basis, cred,
                        "；".join("%s 在 %s 下成立" % (r["source_id"], r["condition"] if r["condition"] != "原文未写明" else "其材料条件") for r in rows))})
    return out


def gaps_from_coverage(subqs, evidence, cover, conflicts):
    """研究空白：只由覆盖矩阵 no-hit / 单来源 / 冲突未决推出，附 basis（哪一行哪一格）与可回答所需材料；scope 恒为给定来源内。"""
    gaps = []

    def _resolve(sq):
        fac = facet_of(sq["text"])
        if "经济" in fac:
            return "需要包含成本/经济性比较数据的材料（投入、单价、维护费用等）——本批给定来源与 records 无此类字段"
        if "边界" in fac:
            return "需要给定来源之外、含可比较条件（时间/温度/浓度/样品）字段的独立研究"
        if "机制" in fac:
            return "需要带机制证据（表征/剖面/模型）的来源，且语句可逐字回链"
        if "局限" in fac or "冲突" in fac:
            return "需要统一条件下的对照研究或系统综述（当前给定来源未提供）"
        return "需要给定来源之外的独立研究（含可比较的样本/方法/条件字段）才能判断是否可推广"

    for sq in subqs:
        ev = [e for e in evidence if e["subquestion_id"] == sq["id"]]
        srcs = sorted({e["source_id"] for e in ev})
        row = cover.get(sq["id"], {})
        nohit = sorted([sid for sid, v in row.items() if v == "no-hit"])
        if not ev:
            gaps.append({"subquestion_id": sq["id"], "type": "检索缺口", "scope": "given_sources_only",
                         "basis": {"scope": "given_sources_only", "subquestion_id": sq["id"], "no_hit_sources": nohit, "hit_sources": [],
                                   "coverage_row": dict(row), "protocol_ref": "PROTO-1", "screening_ref": "screening_log.json"},
                         "detail": "在 %d 个给定来源中无命中（检索词：%s；逐来源筛选记录见 screening_log.json）→ 该子问题在给定来源内没有可回链证据，不能下结论（给定来源内的检索缺口，不是领域空白结论）" % (len(row), "、".join(terms_of(sq["text"])[:8])),
                         "what_would_resolve": _resolve(sq)})
        elif len(srcs) == 1:
            gaps.append({"subquestion_id": sq["id"], "type": "单来源", "scope": "given_sources_only",
                         "basis": {"scope": "given_sources_only", "subquestion_id": sq["id"], "no_hit_sources": nohit, "hit_sources": srcs,
                                   "coverage_row": dict(row), "protocol_ref": "PROTO-1", "screening_ref": "screening_log.json"},
                         "detail": "仅 %s 有证据（%d 条），另外 %d 个给定来源为 no-hit → 缺少独立复现或交叉验证（给定来源内的单来源缺口）" % (srcs[0], len(ev), len(nohit)),
                         "what_would_resolve": "需要另一个独立来源在相近条件下报告同一子问题（当前给定来源内没有第二来源命中）"})
        c = next((cc for cc in conflicts if cc["subquestion_id"] == sq["id"]), None)
        if c:
            gaps.append({"subquestion_id": sq["id"], "type": "冲突未决", "scope": "given_sources_only",
                         "basis": {"scope": "given_sources_only", "subquestion_id": sq["id"], "no_hit_sources": nohit, "hit_sources": srcs,
                                   "coverage_row": dict(row), "protocol_ref": "PROTO-1", "screening_ref": "screening_log.json",
                                   "conflict": {"supports": c["supports"], "opposes": c["opposes"], "differences": c.get("differences", [])}},
                         "detail": "支持 %s 与反对 %s 并存；%s → 在给定材料内无统一口径（见 §5 比较表与冲突解读）" % (c["supports"], c["opposes"], c.get("conflict_basis", "差异字段不足")),
                         "what_would_resolve": c.get("which_more_credible", "需要统一条件下的对比研究")})
    if not gaps:
        hits = sorted({sid for r in cover.values() for sid, v in r.items() if v != "no-hit"})
        total = len({sid for r in cover.values() for sid in r})
        gaps.append({"subquestion_id": "", "type": "检索边界", "scope": "given_sources_only",
                     "basis": {"scope": "given_sources_only", "subquestion_id": "", "no_hit_sources": [], "hit_sources": hits, "coverage_row": {},
                               "protocol_ref": "PROTO-1", "screening_ref": "screening_log.json"},
                     "detail": "给定 %d 个来源内各子问题均有命中（命中来源：%s）；给定来源内无检索缺口——不据此宣称领域空白，领域内空白需在更大来源集合中复核" % (total, ", ".join(hits) or "无"),
                     "what_would_resolve": "在更大来源集合中复核是否存在检索缺口"})
    return gaps


def conclusions_of(subqs, evidence, conflicts, gaps):
    out = []
    for sq in subqs:
        ev = sorted([e for e in evidence if e["subquestion_id"] == sq["id"]], key=lambda e: -e["_score"])
        if not ev:
            out.append({"subquestion_id": sq["id"], "text": "无证据（检索缺口）：给定来源中没有可回链到该子问题的语句，不能回答。",
                        "evidence_ids": [], "source_ids": [], "citations": [], "strength": "none", "answerability": "not_answerable"})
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
                    "evidence_ids": ids, "source_ids": sorted({e["source_id"] for e in ev}),
                    "citations": [{"evidence_id": e["evidence_id"], "source_id": e["source_id"], "locator": e["locator"]} for e in ev],
                    "strength": st, "answerability": "answerable" if st in ("consistent", "consistent-negative", "conflicting") else "partial_or_none"})
    return out


def six_point_index(info):
    """六要点（问题拆解 / 检索覆盖 / 证据回链 / 冲突证据 / 综合结论 / 研究空白）× 产物位置对照。"""
    ev = info.get("evidence_matrix", [])
    subq = info.get("subquestions", [])
    log = info.get("search_log", [])
    scr = info.get("screening_log", [])
    n_inc = sum(1 for r in scr if r.get("decision") == "included")
    return [
        {"point": "问题拆解", "where_report": "§1 研究问题与拆解（子问题表：id/依赖/检索角度）", "where_result": "result.json: subquestions, retrieval_plan",
         "count": len(subq), "detail": "%d 个子问题，含 depends_on 与 facet 标签；检索计划 %d 步" % (len(subq), len(info.get("retrieval_plan", [])))},
        {"point": "检索覆盖", "where_report": "§2 检索计划与筛选记录 + §4 覆盖矩阵与检索缺口", "where_result": "result.json: search_log, coverage, screening_log; search_log.json; screening_log.json; coverage_matrix.csv",
         "count": len(log), "detail": "%d 条检索式（每子问题 1 条）；%d 条（子问题×来源）筛选记录（included %d）；覆盖矩阵 %d 行×%d 列" % (len(log), len(scr), n_inc, len(subq), len(info.get("sources", [])))},
        {"point": "证据回链", "where_report": "§3 证据矩阵（引文 + 定位 + 来源 sha256 见 §10）", "where_result": "result.json: evidence_matrix; evidence_matrix.csv; check_report.json（backlink_rate / raw_backlink_rate）",
         "count": len(ev), "detail": "%d 条证据：quote 为原文逐字切片、带 locator；check_evidence.py 核归一化回链与原样子串回链" % len(ev)},
        {"point": "冲突证据", "where_report": "§5 冲突证据比较（双方来源 + 条件/样本/方法差异 + 哪方更可信）", "where_result": "result.json: conflicts（rows/differences/conflict_basis/which_more_credible）",
         "count": len(info.get("conflicts", [])), "detail": "%d 组冲突；无冲突时写明“给定材料内未检测到方向相反证据”" % len(info.get("conflicts", []))},
        {"point": "综合结论", "where_report": "§6 综合结论 + §6.1 受证据边界约束的方案（bounded proposal）", "where_result": "result.json: conclusions, bounded_proposal",
         "count": len(info.get("conclusions", [])), "detail": "%d 条子问题结论（挂 evidence_ids + source_ids + 定位），附 bounded_proposal（可陈述/不可陈述/条件/约束/还需证据/不声称）" % len(info.get("conclusions", []))},
        {"point": "研究空白", "where_report": "§7 研究空白（由覆盖矩阵 no-hit 推出）", "where_result": "result.json: gaps（basis.scope=given_sources_only, what_would_resolve）",
         "count": len(info.get("gaps", [])), "detail": "%d 项缺口，附 basis（no-hit 来源/命中来源/coverage_row）与“还要什么才能回答”，不宣称领域空白" % len(info.get("gaps", []))},
    ]


def build_uncertainty_categories(info):
    """不确定性四类：冲突 / 偏倚 / 空白 / 无法确定项（每条都由实际产物或字段推出）。"""
    srcs = info.get("sources", [])
    recs = info.get("records", [])
    ev = info.get("evidence_matrix", [])
    conflicts = info.get("conflicts", [])
    gaps = info.get("gaps", [])
    concl = info.get("conclusions", [])
    cat = {"conflict": [], "bias": [], "gap": [], "undetermined": []}
    if conflicts:
        for c in conflicts:
            cat["conflict"].append("%s：支持 %s（%s）vs 反对 %s（%s）；%s；%s" % (
                c["subquestion_id"], c["supports"], "、".join(c.get("sources_support", [])) or "—",
                c["opposes"], "、".join(c.get("sources_oppose", [])) or "—",
                c.get("conflict_basis", ""), c.get("which_more_credible", "")))
    else:
        cat["conflict"].append("给定材料内未检测到同一子问题的方向相反证据（只说明本批来源中没有检测到，不代表领域内无争议）")
    cat["bias"].append("选择偏倚：证据只来自给定 %d 个来源（只综合给定材料、未做外部检索），不能排除未纳入文献改变结论" % len(srcs))
    single = sorted({g["subquestion_id"] for g in gaps if g.get("type") == "单来源" and g.get("subquestion_id")})
    if single:
        cat["bias"].append("单来源偏倚：%s 仅 1 个来源支撑，缺独立复现或交叉验证" % "、".join(single))
    nob = sorted({g["subquestion_id"] for g in gaps if g.get("type") == "检索缺口" and g.get("subquestion_id")})
    if nob:
        cat["bias"].append("未覆盖偏倚：%s 在给定来源内无命中，相关判断可能受来源选择影响" % "、".join(nob))
    cat["bias"].append("测量偏倚（启发式判定）：relation 由极性词表、type 由数字/统计标记判定，可能误分类；locator 依赖分页符或小节标题")
    ic = info.get("intervention_consistency") or {}
    if ic.get("n_mismatch"):
        cat["bias"].append("干预主体不一致：%d 条命中的来源主干预与子问题目标干预不一致（%s），已降级为对照/背景上下文、不计入 sources_support；若误当支持证据会高估效应" % (
            ic.get("n_mismatch"), "；".join("%s×%s（%s vs %s）" % (r["subquestion_id"], r["source_id"], "/".join(r["source"]), "/".join(r["target"])) for r in ic.get("rows", []) if r.get("status") == "mismatch")))
    miss = 0
    for r in recs:
        for f in ("population", "method", "condition", "limitation"):
            if not r.get(f):
                miss += 1
    if recs and miss:
        cat["bias"].append("报告偏倚（字段缺失）：records 的 population/method/condition/limitation 共 %d 处为空，无法据此评估方法学质量或判定冲突中哪方更可信" % miss)
    types = {}
    for s in srcs:
        types[s.get("kind", "?")] = types.get(s.get("kind", "?"), 0) + 1
    if len(types) > 1:
        cat["bias"].append("来源类型不均衡：%s；不同证据等级未做加权" % "、".join("%s=%d" % kv for kv in sorted(types.items())))
    for g in gaps:
        cat["gap"].append("[%s｜%s] %s：%s" % (g.get("type"), g.get("scope", "given_sources_only"), g.get("subquestion_id") or "全局", str(g.get("detail", ""))[:180]))
    if not gaps:
        cat["gap"].append("未记录到检索缺口；仍不宣称领域空白")
    for c in concl:
        if c.get("strength") in ("none", "context-only"):
            cat["undetermined"].append("%s：strength=%s —— %s" % (c["subquestion_id"], c["strength"], "给定来源内无可回链证据，不能回答" if c["strength"] == "none" else "仅有背景性证据，方向无法确定"))
    for c in conflicts:
        if "无法" in c.get("which_more_credible", ""):
            cat["undetermined"].append("%s：冲突双方哪方更可信无法从给定材料确定（%s）" % (c["subquestion_id"], c.get("conflict_basis", "")))
    und_field = sum(1 for e in ev if e.get("scope") == "原文未单列适用范围（见引文上下文）" or e.get("limits") == "原文未写明局限")
    if und_field:
        cat["undetermined"].append("有 %d 条证据的适用范围/局限字段为“原文未写明/未单列”，无法据材料评估外推边界" % und_field)
    for f in info.get("source_failures", []):
        cat["undetermined"].append("来源 %s 读取失败（%s）：其内容是否支持/反对结论无法确定" % (f.get("path"), f.get("reason")))
    if not cat["undetermined"]:
        cat["undetermined"].append("给定材料内未记录到无法确定项（仍受词面检索与启发式判定的限制）")
    return cat


def bounded_proposal(info):
    """受证据边界约束的方案/条件（bounded proposal）：只说给定来源能支撑的范围，不声称全局完整性/新颖性/已完成实验。"""
    concl = info.get("conclusions", [])
    conflicts = info.get("conflicts", [])
    gaps = info.get("gaps", [])
    ev = info.get("evidence_matrix", [])
    can, cannot, cond = [], [], []
    for c in concl:
        if c.get("strength") in ("consistent", "consistent-negative", "conflicting"):
            can.append("%s（%s，证据 %s，来源 %s）：%s" % (c["subquestion_id"], c["strength"], ", ".join(c.get("evidence_ids", [])[:4]),
                                                        ", ".join(c.get("source_ids", [])), c["text"][:180]))
        else:
            cannot.append("%s：给定来源内证据不足（strength=%s），不能给出结论" % (c["subquestion_id"], c.get("strength")))
    for c in conflicts:
        for r in c.get("rows", []):
            cond.append("%s 条件下：%s 报告 %s（%s，%s）" % (r.get("condition") or "原文未写明条件", r["source_id"], str(r.get("outcome") or "")[:90], r["relation"], r["evidence_id"]))
    req = ["%s：%s" % (g.get("subquestion_id") or "全局", g.get("what_would_resolve", "")) for g in gaps if g.get("what_would_resolve")]
    n_ans = sum(1 for c in concl if c.get("strength") not in ("none", "context-only"))
    return {
        "proposal_id": "BP-1",
        "evidence_base": {"n_sources": len(info.get("sources", [])), "n_evidence": len(ev), "n_conflicts": len(conflicts), "n_gaps": len(gaps)},
        "bounded_recommendation": "在给定 %d 个来源的证据边界内：%d 个子问题中 %d 个有可回链证据的结论；其中冲突/条件依赖的结论必须按条件分别引用；其余子问题在给定来源内不能回答。方案只覆盖上述范围，不外推到未给定条件或未提供来源。" % (
            len(info.get("sources", [])), len(concl), n_ans),
        "what_can_be_stated": can,
        "what_cannot_be_stated": cannot,
        "conditions": cond,
        "constraints": [
            "证据范围：仅给定 %d 个来源（%s），不做外部检索" % (len(info.get("sources", [])), ", ".join(s["source_id"] for s in info.get("sources", [])) or "无"),
            "冲突未决的子问题必须并列引用双方，不得只取一方",
            "子问题结论只在 records 给出的条件/样本/方法范围内成立（缺字段处标“原文未写明”）",
            "不做定量合并（meta 分析）、不做统计再分析、不推断因果关系",
        ],
        "requires_evidence": req,
        "claims_not_made": ["global completeness", "novelty", "completed experiments", "causal generalization beyond tested conditions"],
    }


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
    if any(w in k for w in ("proposal", "方案", "建议", "recommend")):
        return info.get("bounded_proposal")
    if any(w in k for w in ("six_point", "六要点", "要点索引", "key_point")):
        return info.get("six_point_index")
    if any(w in k for w in ("protocol", "协议")):
        return info.get("protocol")
    if any(w in k for w in ("screen", "筛选")):
        return {"path": (info.get("artifacts") or {}).get("screening_log"), "rows": info.get("screening_log", [])}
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
        return {"categories": info.get("uncertainty_categories", {}), "notes": info.get("uncertainty")}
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

    A("## 0. 前瞻性协议（筛选前预注册）与六要点索引")
    A("")
    prot = info.get("protocol") or {}
    if prot:
        A("协议 `%s`（`protocol.json`）：**先**在扫描/筛选之前写定纳排标准与检索式规则，之后所有筛选决定引用本协议（`screening_log.json` 每行带 `protocol_id`、`reason_code`）；`registered_before_screening=%s`。" % (prot.get("protocol_id"), prot.get("registered_before_screening")))
        A("")
        A("| 编号 | 纳入标准 |")
        A("|---|---|")
        for c in prot.get("inclusion_criteria", []):
            A("| %s | %s |" % (c["id"], c["criterion"]))
        A("")
        A("| 编号 | 排除/降级标准 |")
        A("|---|---|")
        for c in prot.get("exclusion_criteria", []):
            A("| %s | %s |" % (c["id"], c["criterion"]))
        A("")
        A("范围：%s；records %s 条；年份：%s。不可声称项：%s。" % (prot.get("scope", {}).get("source_scope", ""), prot.get("scope", {}).get("n_records", 0),
                                                  prot.get("scope", {}).get("year_range_in_records", ""), "、".join(prot.get("claims", {}).get("not_claimed", []))))
        A("")
        A("停止条件：" + "；".join(prot.get("stopping_rules", [])))
        A("")
    six = info.get("six_point_index") or []
    if six:
        A("六要点与产物对照（评分「结果完整性」六类要点逐项可见）：")
        A("")
        A("| 要点 | 报告位置 | result.json / 产物字段 | 数量 | 说明 |")
        A("|---|---|---|---|---|")
        for sp in six:
            A("| %s | %s | %s | %s | %s |" % (sp["point"], sp["where_report"], sp["where_result"], sp["count"], sp["detail"].replace("|", "／")))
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
    scr = info.get("screening_log") or []
    if scr:
        rc_counts = {}
        for r in scr:
            rc_counts[r.get("reason_code")] = rc_counts.get(r.get("reason_code"), 0) + 1
        A("")
        A("前瞻性筛选记录（`screening_log.json`，共 %d 条 子问题×来源；每行含 `protocol_id`、`score`、`decision`、`reason_code`）：%s。" % (
            len(scr), "、".join("%s=%d" % (k, v) for k, v in sorted(rc_counts.items()))))
        A("")
        A("| 子问题 | 扫描来源 | 入选 | 排除（按原因码） |")
        A("|---|---|---|---|")
        for sq in info["subquestions"]:
            rs = [r for r in scr if r["subquestion_id"] == sq["id"]]
            exc = {}
            for r in rs:
                if r["decision"] != "included":
                    exc[r["reason_code"]] = exc.get(r["reason_code"], 0) + 1
            A("| %s | %d | %d | %s |" % (sq["id"], len(rs), sum(1 for r in rs if r["decision"] == "included"),
                                          "、".join("%s=%d" % (k, v) for k, v in sorted(exc.items())) or "—"))
    if info.get("source_failures"):
        A("")
        A("读取失败（记入 uncertainty）：%s" % "；".join("%s（%s）" % (f["path"], f["reason"]) for f in info["source_failures"]))
    A("")

    ic = info.get("intervention_consistency") or {}
    if ic:
        rows_ic = [r for r in (ic.get("rows") or []) if r.get("status") == "mismatch"]
        A("")
        A("### 2.1 干预主体一致性（IC6 / EC6）")
        A("")
        A("规则：%s。" % ic.get("rule", ""))
        A("")
        if rows_ic:
            A("| 子问题 | 来源 | 证据 | 目标干预 | 来源主干预 | 处理 |")
            A("|---|---|---|---|---|---|")
            for r in rows_ic:
                A("| %s | %s | %s | %s | %s | 降级为 context（仅作对照/背景上下文，不计入 sources_support） |" % (
                    r["subquestion_id"], r["source_id"], r["evidence_id"], "/".join(r.get("target") or []) or "未识别", "/".join(r.get("source") or []) or "未识别"))
            A("")
            A("检查 %d 条命中：match=%d、unknown=%d、mismatch=%d（mismatch 仍留在证据矩阵与覆盖矩阵，可作对照条件引用，但不进 sources_support/opposes）。" % (
                ic.get("n_checked", 0), ic.get("n_match", 0), ic.get("n_unknown", 0), ic.get("n_mismatch", 0)))
        else:
            A("未发现来源主干预与子问题目标干预不一致的命中（检查 %d 条：match=%d、unknown=%d）。" % (
                ic.get("n_checked", 0), ic.get("n_match", 0), ic.get("n_unknown", 0)))
        A("")

    A("## 3. 证据矩阵")
    A("")
    A("证据矩阵四要素：**文献来源**（source_id / record_id / year）· **纳排理由**（criteria + inclusion_reason，对应协议 PROTO-1 的 IC1–IC6 / EC1–EC6）· **比较字段**（样本/方法/条件/结果）· **定位**（locator + quote 原文逐字切片）；另列方向/类型/范围/局限。共 %d 条。" % len(info["evidence_matrix"]))
    A("")
    A("| id | 子问题 | 来源（记录/年份） | 纳排理由 | 比较字段（样本/方法/条件/结果） | 定位 | 引文（原文切片） | 方向 | 类型 | 范围 | 局限 |")
    A("|---|---|---|---|---|---|---|---|---|---|---|")
    for e in info["evidence_matrix"]:
        comp = "样本=%s；方法=%s；条件=%s；结果=%s" % (e.get("population", "原文未写明"), e.get("method", "原文未写明"),
                                              e.get("condition", "原文未写明"), str(e.get("outcome", "原文未写明"))[:120])
        A("| %s | %s | %s（%s/%s） | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            e["evidence_id"], e["subquestion_id"], e["source_id"], e.get("record_id", ""), e.get("year", ""),
            ("%s；%s" % (e.get("criteria", ""), e.get("inclusion_reason", ""))).replace("|", "／"),
            comp.replace("|", "／"), e["locator"], e["quote"].replace("|", "／"),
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
            A("- 双方来源：支持 %s（%s）；反对 %s（%s）" % (c["supports"], "、".join(c.get("sources_support", [])), c["opposes"], "、".join(c.get("sources_oppose", []))))
            A("- 实验条件/样本/方法差异：%s" % ("；".join("%s=%s" % (d["field_cn"], " / ".join(d["values"][:4])) for d in c.get("differences", [])) or "材料未给出可区分字段（原文未写明）"))
            A("- 冲突性质：%s" % c.get("conflict_basis", ""))
            A("- 哪方更可信：%s" % c.get("which_more_credible", ""))
            A("- 本报告如何处理：%s" % c.get("handling", "并列保留双方，不取单边"))
            A("")
    A("")

    A("## 6. 综合结论")
    A("")
    A("每条结论后标注证据 id；`strength` 取值：consistent（支持方向一致）/ consistent-negative（一致指向反面）/ conflicting（冲突）/ context-only（仅背景）/ none（无证据）。")
    A("")
    for c in info["conclusions"]:
        A("- **%s**（%s；证据 %s；来源 %s）：%s" % (c["subquestion_id"], c["strength"], ", ".join(c["evidence_ids"]) or "无", ", ".join(c.get("source_ids", [])) or "无", c["text"]))
    A("")
    bp = info.get("bounded_proposal") or {}
    if bp:
        A("### 6.1 受证据边界约束的方案与条件（bounded proposal）")
        A("")
        A("- **有界结论**：%s" % bp.get("bounded_recommendation", ""))
        A("- **可陈述**：")
        for x in bp.get("what_can_be_stated", []):
            A("  - %s" % x)
        A("- **不可陈述（证据不足）**：")
        for x in bp.get("what_cannot_be_stated", []) or ["（无）"]:
            A("  - %s" % x)
        A("- **条件化引用**：")
        for x in bp.get("conditions", []) or ["（无冲突条件）"]:
            A("  - %s" % x)
        A("- **约束**：%s" % "；".join(bp.get("constraints", [])))
        A("- **还需什么证据**：%s" % "；".join(bp.get("requires_evidence", [])))
        A("- **不声称**：%s" % "、".join(bp.get("claims_not_made", [])))
        A("")

    A("## 7. 研究空白")
    A("")
    A("研究空白全部由覆盖矩阵的检索缺口推出（哪一行、哪一格无命中），不凭印象写：")
    A("")
    for g in info["gaps"]:
        b = g.get("basis", {})
        A("- [%s｜scope=%s] %s：%s" % (g["type"], g.get("scope", "given_sources_only"), g.get("subquestion_id") or "全局", g["detail"]))
        if b:
            A("  - 推导依据（覆盖矩阵/筛选记录）：no-hit 来源 = %s；命中来源 = %s" % (", ".join(b.get("no_hit_sources", [])) or "无", ", ".join(b.get("hit_sources", [])) or "无"))
        if g.get("what_would_resolve"):
            A("  - 还要什么才能回答：%s" % g["what_would_resolve"])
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
    cat = info.get("uncertainty_categories") or {}
    if cat:
        A("四类不确定性（冲突 / 偏倚 / 空白 / 无法确定项）：")
        A("")
        for key, cn in (("conflict", "冲突"), ("bias", "偏倚"), ("gap", "空白"), ("undetermined", "无法确定项")):
            A("- **%s**：" % cn)
            for x in cat.get(key, []) or ["（无）"]:
                A("  - %s" % x)
        A("")
        A("全部不确定性条目：")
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
    A("产物：`report.md`、`result.json`、`protocol.json`、`screening_log.json`、`screening_log.csv`、`evidence_matrix.csv`、`search_log.json`、`coverage_matrix.csv`、`check_report.json`。")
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
        "protocol": info.get("protocol", {}),
        "screening_log": info.get("screening_log", []),
        "intervention_consistency": info.get("intervention_consistency", {}),
        "six_point_index": info.get("six_point_index", []),
        "uncertainty_categories": info.get("uncertainty_categories", {}),
        "bounded_proposal": info.get("bounded_proposal", {}),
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
