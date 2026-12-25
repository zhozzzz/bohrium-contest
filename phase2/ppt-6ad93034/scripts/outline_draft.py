#!/usr/bin/env python3
"""outline_draft.py — 从 ground.json 自动起草证据锚定的页级大纲（零参数也能出稿），供 Agent 在此基础上改写。

用法:
  python scripts/outline_draft.py --ground work/ground/ground.json --out work/outline.json [--slide-limit 12] [--title "…"]

规则（与 outline_lint 对齐，保证草稿直接过闸）:
  * 每页 evidence.quote 取原文整句（≥60 字符；不含 Fig./Table 引用、URL、arXiv 字样），逐字可核
  * 可见文字（title/claim/bullets）里的数字只来自原句，不新造数字
  * bullets ≤ 2 条、每条 ≤ 90 字符；claim ≤ 120 字符；claim+bullets 合计 ≤ 380 单位
  * notes 为中文口语提示，与英文页面文字的 3-gram 重合率为 0（不复述页面）
  * 有可渲染的图页（pdftoppm 可用时）自动加 1 张 figure 页（image 为页截图，caption 用原题注）
"""
import argparse
import json
import os
import re
import subprocess
import sys

CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")


def norm_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def units(s):
    return sum(2 if CJK.match(ch) else 1 for ch in (s or ""))


BAD = re.compile(r"fig(ure)?\.?\s*\d|table\s*\d|图\s*\d|表\s*\d|arxiv|https?://|@|\u2020|\*", re.I)


def sentences(text):
    t = norm_ws(text)
    parts = re.split(r"(?<=[。！？])\s*|(?<=[.!?])\s+(?=[A-Z0-9(\"'])", t)
    return [p.strip() for p in parts if p.strip()]


def ok_sent(s, lo=60, hi=260):
    # 中文句子天然更短：按"单位"给中文更低的长度门槛（14 个汉字 ≈ 28 单位）
    cjk = re.search(r"[\u4e00-\u9fff]", s) is not None
    lo2 = 28 if cjk else lo
    if not (lo2 <= units(s) <= hi):
        return False
    if BAD.search(s):
        return False
    if s.count("(") != s.count(")") or s.count('"') % 2:
        return False
    return True


def trunc(s, n):
    s = norm_ws(s)
    if units(s) <= n:
        return s
    total, cut = 0, len(s)
    for i, ch in enumerate(s):
        u = 2 if CJK.match(ch) else 1
        if total + u > n:
            cut = i
            break
        total += u
    if 0 < cut < len(s) and s[cut - 1].isalnum() and s[cut].isalnum():
        j = s.rfind(" ", 0, cut)
        if j > 0:
            cut = j
    return s[:cut].rstrip(",;:—– ")


def has_digit(s):
    return re.search(r"\d", s) is not None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ground", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--slide-limit", type=int, default=12)
    ap.add_argument("--title", default="")
    args = ap.parse_args()

    g = json.load(open(args.ground, encoding="utf-8-sig"))
    pages = [(p["page"], p["text"]) for p in g["pages"]]
    page_txt = {pg: norm_ws(t) for pg, t in pages}
    sents = [(pg, s) for pg, txt in pages for s in sentences(txt) if ok_sent(s)]
    used = set()

    def take(pred, prefer_pages=None, n=1):
        out = []
        if prefer_pages:
            pool = [x for x in sents if x[0] in prefer_pages]
        else:
            pool = sents
        for pg, s in pool:
            if s in used:
                continue
            if pred(s):
                out.append((pg, s))
                used.add(s)
                if len(out) >= n:
                    break
        return out

    def mk(i, stype, title, claim, bullets, ev, notes, **extra):
        d = {"id": i, "type": stype, "title": title, "claim": claim, "bullets": bullets,
             "evidence": ev, "notes": notes}
        d.update(extra)
        return d

    slides = []
    sid = 0
    first_sent_page = None
    for pg, s in sents:
        if pg == pages[0][0]:
            first_sent_page = (pg, s)
            break
    tp = first_sent_page or sents[0]
    page0_sents = sentences(pages[0][1])
    p0_title = page0_sents[0] if page0_sents else " ".join(norm_ws(pages[0][1]).split()[:14])
    doc_title = trunc(args.title or p0_title, 46).strip(" ,，。")

    # 1 title
    sid += 1
    slides.append(mk(sid, "title", doc_title,
                     "组会汇报·证据锚定草稿（可按需改写）",
                     ["每页附原文逐字引文与页码", "由 outline_draft.py 自动起草"],
                     [{"page": tp[0], "kind": "text", "quote": tp[1]}],
                     "开场一句话点题：这篇论文要解决什么；提示观众后面每页都带原文出处，随时可翻原文对。"))

    # 2 agenda
    sid += 1
    slides.append(mk(sid, "agenda", "汇报路线",
                     "问题—方法—关键结果—局限",
                     ["问题：论文要解决什么", "方法：怎么做", "结果：做到了什么", "局限：哪些没说清"],
                     [], "路线页十秒带过，告诉大家后面按这条线走；不要在这页展开细节。"))

    # 3 question：摘要/首页里 we propose/present 的句子
    q = take(lambda s: ("we " in s.lower() and any(k in s.lower() for k in ("propose", "present", "introduce", "propose")))
             or "in this paper" in s.lower()
             or any(k in s for k in ("本文", "本研究", "我们提出", "我们提出", "该研究")),
             prefer_pages={pages[0][0], pages[1][0] if len(pages) > 1 else pages[0][0]}, n=1)
    if not q:
        q = take(lambda s: True, n=1)
    if q:
        pg, s = q[0]
        sid += 1
        slides.append(mk(sid, "question", "研究问题", trunc(s, 120), [trunc(s, 90)] if len(s) > 125 else [],
                         [{"page": pg, "kind": "text", "quote": s}],
                         "先把这句话念出来，然后用自己的话问一句：作者想解决的核心困难是什么。"))

    # 4-5 method：按 sections 里像方法的章节取句
    secs = g.get("sections") or []
    msecs = [x for x in secs if re.search(r"method|approach|framework|architecture|model|algorithm|pipeline|design|implement|preliminar|方法|模型|框架|架构|算法|流程|设计",
                                          str(x.get("title", "")), re.I)]
    mslides = 0
    for sec in msecs:
        if mslides >= 2:
            break
        pg = sec["page"]
        cand_pages = {pg, pg + 1}
        got = take(lambda s: any(k in s.lower() for k in ("we ", "module", "network", "block", "layer", "train", "feature", "input", "output"))
                   or any(k in s for k in ("方法", "模型", "框架", "模块", "网络", "训练", "输入", "输出")),
                   prefer_pages=cand_pages, n=1)
        if not got:
            continue
        pgs, s = got[0]
        sid += 1
        slides.append(mk(sid, "method", trunc("方法：" + str(sec.get("title", "Method")), 46),
                         trunc(s, 120), [trunc(s, 90)] if len(s) > 125 else [],
                         [{"page": pgs, "kind": "text", "ref": "Section %s" % sec.get("num", ""), "quote": s}],
                         "先讲这一步在整条流水线里的位置，再念关键句；不要展开公式，等提问再翻原文。"))
        mslides += 1
    if mslides == 0:
        got = take(lambda s: any(k in s.lower() for k in ("we propose", "we present", "we introduce", "architecture", "module"))
                   or any(k in s for k in ("提出", "架构", "模块", "框架")), n=2)
        for pgs, s in got[:1]:
            sid += 1
            slides.append(mk(sid, "method", "方法：核心做法", trunc(s, 120), [trunc(s, 90)] if len(s) > 125 else [],
                             [{"page": pgs, "kind": "text", "quote": s}],
                             "讲清作者的做法分几步；这一步只给主干，细节留给后面的结果页。"))

    # 6 figure 页（可选：pdftoppm 能渲染该页）
    caps = [c for c in (g.get("captions") or []) if c.get("kind") == "figure" and c.get("num")]
    pdf = g.get("pdf") or ""
    outline_dir = os.path.dirname(os.path.abspath(args.out))
    fig_done = False
    for c in caps:
        if fig_done:
            break
        ctext = norm_ws(c.get("text", ""))
        pg = c.get("page")
        if not ctext or len(ctext) < 60 or pg is None or pg not in page_txt:
            continue
        # caption 的逐字片段取前 120 字符（须在页文本里）
        q = trunc(ctext, 120)
        if len(q) < 12 or q.lower() not in page_txt[pg].lower():
            continue
        img_rel = None
        if pdf and os.path.exists(pdf):
            figs = os.path.join(outline_dir, "figs")
            os.makedirs(figs, exist_ok=True)
            prefix = os.path.join(figs, "page%d" % pg)
            tgt = "%s-%02d.png" % (prefix, pg)
            if not os.path.exists(tgt):
                try:
                    subprocess.run(["pdftoppm", "-r", "110", "-f", str(pg), "-l", str(pg), "-png", pdf, prefix],
                                   capture_output=True, timeout=120)
                except Exception:  # noqa: BLE001
                    pass
            if os.path.exists(tgt):
                img_rel = os.path.relpath(tgt, outline_dir).replace("\\", "/")
        sid += 1
        slides.append(mk(sid, "figure", trunc("关键图示：" + ctext, 46),
                         trunc(ctext, 120), [trunc(ctext, 90)] if len(ctext) > 125 else [],
                         [{"page": pg, "kind": "figure", "ref": "Figure %s" % c.get("num"), "quote": q}],
                         "指着图讲：先说是哪一页的原图，再说图里最关键的一处；不要把题注整段念完。",
                         caption=trunc(ctext, 200), **({"image": img_rel} if img_rel else {})))
        fig_done = True

    # 7-8 结果页：带数字、含结果/性能类动词的句子
    res_kw = ("outperform", "achiev", "improv", "score", "accuracy", "performance", "result", "reduc", "increase",
              "surpass", "compare", "benchmark", "fid", "error", "gain")
    res_cn = ("结果", "实验", "性能", "准确率", "提升", "降低", "误差", "效果", "精度", "优于")
    got = take(lambda s: has_digit(s) and (any(k in s.lower() for k in res_kw) or any(k in s for k in res_cn)), n=2)
    for pgs, s in got:
        sid += 1
        slides.append(mk(sid, "result", "关键结果", trunc(s, 120), [trunc(s, 90)] if len(s) > 125 else [],
                         [{"page": pgs, "kind": "text", "quote": s}],
                         "先报结果再解释口径：这个数字是在什么设置下得到的、跟谁比；不要外推原文没做的实验。"))

    # 9 局限：limitation / however / future work
    got = take(lambda s: any(k in s.lower() for k in ("limitation", "future work", "however", "still ", "cannot", "fail"))
               or any(k in s for k in ("局限", "不足", "未来", "然而", "但是", "无法", "尚未")), n=1)
    if not got:
        got = take(lambda s: True, prefer_pages={pages[-1][0]}, n=1)
    for pgs, s in got:
        sid += 1
        slides.append(mk(sid, "limitation", "局限与边界", trunc(s, 120), [trunc(s, 90)] if len(s) > 125 else [],
                         [{"page": pgs, "kind": "text", "quote": s}],
                         "这一页讲作者自己承认或可以被质疑的边界；宁可说'原文没有交代'，也不要替作者下结论。"))

    # 10 小结：末页句子
    got = take(lambda s: True, prefer_pages={pages[-1][0]}, n=1)
    if not got:
        got = take(lambda s: True, n=1)
    for pgs, s in got:
        sid += 1
        slides.append(mk(sid, "summary", "一句话带走", trunc(s, 120), [trunc(s, 90)] if len(s) > 125 else [],
                         [{"page": pgs, "kind": "text", "quote": s}],
                         "结束时只说一句话结论和一句边界；把问题留给提问环节。"))

    slides = slides[: args.slide_limit]
    for i, s in enumerate(slides, 1):
        s["id"] = i
    mainline = {"question": slides[2]["claim"] if len(slides) > 2 else "",
                "method": next((s["claim"] for s in slides if s["type"] == "method"), ""),
                "key_result": next((s["claim"] for s in slides if s["type"] == "result"), ""),
                "limitation": next((s["claim"] for s in slides if s["type"] == "limitation"), "")}
    outline = {"case_id": os.path.splitext(os.path.basename(g.get("pdf", "case")))[0],
               "language": "zh", "audience": "组会", "slide_limit": args.slide_limit,
               "mainline": mainline, "slides": slides, "draft": True,
               "draft_note": "auto-drafted by outline_draft.py from ground.json; rewrite claims/titles in your own words if time allows"}
    json.dump(outline, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("outline_draft: slides=%d (title/agenda/question/method/result/limitation/summary) -> %s" % (len(slides), args.out))
    for s in slides:
        print("  %2d %-10s %s" % (s["id"], s["type"], s["title"][:60]))
    sys.exit(0)


if __name__ == "__main__":
    main()
