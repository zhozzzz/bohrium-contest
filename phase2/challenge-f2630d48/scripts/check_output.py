#!/usr/bin/env python3
"""check_output.py — G04 产物自查（硬检查）

用法：python3 <SKILL_DIR>/scripts/check_output.py --out /app/output [--input /input] [--quiet]
检查：result.json 必备字段；label_check.json 逐项（文字逐字一致 / 语言版本 / 框内放得下 / 无重叠 / 未越界）；
     修改后的图片存在且是文本层或可用图；源 SVG 的非目标文字未被改动；report.md；契约字段（不得是说明文字）。
退出码 0=无 FAIL；1=有 FAIL；写 <out>/check_report.json。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import layout_kit as K  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    out = args.out
    issues, notes = [], []

    def fail(m):
        issues.append(m)

    p_res = os.path.join(out, "result.json")
    if not os.path.exists(p_res):
        print("CHECK FAIL: 缺 result.json")
        return 1
    res = json.load(open(p_res, encoding="utf-8"))
    for k in ("case_id", "status", "artifacts", "label_check", "uncertainty"):
        if k not in res:
            fail("result.json 缺字段 %s" % k)
    partial = res.get("status") == "partial"
    if res.get("status") not in ("success", "partial"):
        fail("status 非法：%s" % res.get("status"))

    chk = res.get("label_check") or {}
    p_chk = (res.get("artifacts") or {}).get("label_check") or os.path.join(out, "label_check.json")
    if os.path.exists(p_chk):
        chk_file = json.load(open(p_chk, encoding="utf-8"))
        chk = chk_file if chk_file.get("items") is not None else chk
    else:
        fail("缺 label_check.json")
    items = chk.get("items") or []
    if not items:
        fail("label_check.items 为空：没有任何标签核对条目")
    for it in items:
        lid = it.get("label_id")
        req = it.get("required_text") or {}
        act = str(it.get("actual_rendered_text") or "")
        want = " ".join([str(req.get("zh") or ""), str(req.get("en") or "")]).strip()
        if chk.get("language_required") == "zh":
            want = str(req.get("zh") or "")
        elif chk.get("language_required") == "en":
            want = str(req.get("en") or "")
        # 逐字比较：与 run_g04 同一规范化（NFC + 空白折叠 + CJK 边界拼接已体现在 actual_rendered_text），不删真实空格
        if K.normalize_text(want) != K.normalize_text(act):
            if K.compact_text(want) == K.compact_text(act):
                fail("标签 %s 与要求文字只差空格（exact_match 应为 false）：实际=%r vs 要求=%r" % (lid, act, want))
            else:
                fail("标签 %s 文字不一致：核对文本=%r vs 要求=%r" % (lid, act, want))
        if not it.get("exact_match"):
            fail("标签 %s exact_match=false" % lid)
        if not it.get("language_ok"):
            fail("标签 %s 语言版本不符合要求（要求 %s）" % (lid, chk.get("language_required")))
        if not it.get("fits_in_box", True):
            (notes if partial else issues).append("标签 %s 在框内放不下（%s）" % (lid, "partial 已说明" if partial else "需缩小字号/扩大框"))
        if not it.get("inside_canvas", True):
            fail("标签 %s 超出画布" % lid)
        if it.get("overlaps"):
            fail("标签 %s 与其它标签框重叠：%s" % (lid, it["overlaps"]))

    art = res.get("artifacts") or {}
    img = art.get("updated_image")
    if not img or not os.path.exists(img) or os.path.getsize(img) == 0:
        if partial:
            notes.append("partial：未生成修改后的图片（已在 uncertainty 说明）")
        else:
            fail("updated_image 缺失：%s" % img)
    else:
        if img.lower().endswith(".svg"):
            svg = open(img, encoding="utf-8", errors="replace").read()
            if "<svg" not in svg:
                fail("updated_image 不是合法 SVG")
            if "<text" not in svg:
                fail("SVG 中没有 <text>（文字不可编辑）")
            if "data:image" in svg or "<image" in svg:
                notes.append("updated SVG 含 <image>（覆盖层路线时属正常；纯文字路线不应有）")
            # 每个标签的每一行都应出现在 updated SVG 文本里
            plan_p = art.get("label_plan")
            if plan_p and os.path.exists(plan_p):
                plan = json.load(open(plan_p, encoding="utf-8"))
                texts = " ".join(K.svg_text_items(svg))
                for p in plan.get("labels") or []:
                    for l in p.get("lines") or []:
                        lt = l["text"].strip()
                        if lt and lt not in texts and lt not in svg and K._esc(lt) not in svg:
                            fail("updated SVG 里找不到标签 %s 的文字行 %r" % (p["id"], l["text"]))
        else:
            if os.path.getsize(img) < 200:
                fail("updated_image 过小：%s" % img)

    # 源 SVG 的非目标文字未被改动
    src = (res.get("evidence") or {}).get("input_image")
    upd_svg = art.get("updated_svg")
    if src and src.lower().endswith(".svg") and upd_svg and os.path.exists(upd_svg):
        s0 = open(src, encoding="utf-8", errors="replace").read()
        s1 = open(upd_svg, encoding="utf-8", errors="replace").read()
        plan_p = art.get("label_plan")
        olds = set()
        if plan_p and os.path.exists(plan_p):
            for p in json.load(open(plan_p, encoding="utf-8")).get("labels") or []:
                if p.get("original"):
                    olds.add(str(p["original"]).strip())
        t0 = K.svg_text_items(s0)
        t1c = {K.compact_text(x) for x in K.svg_text_items(s1)}
        s1c = K.compact_text(s1)
        olds_c = {K.compact_text(x) for x in olds}
        for t in t0:
            tc = K.compact_text(t)
            if not tc or tc in olds_c:
                continue
            if tc not in t1c and tc not in s1c:
                fail("源 SVG 的非目标文字被改动或丢失：%r" % t[:50])

    # 报告
    p_rep = art.get("report") or os.path.join(out, "report.md")
    if not os.path.exists(p_rep):
        fail("缺 report.md")
    else:
        rep = open(p_rep, encoding="utf-8").read()
        if "逐标签核对" not in rep:
            fail("report.md 缺「逐标签核对」")

    # 契约字段
    case = {}
    for c in (os.path.join(args.input, "case.json"), "/input/case.json"):
        if os.path.exists(c):
            try:
                case = json.load(open(c, encoding="utf-8-sig"))
                break
            except Exception:  # noqa: BLE001
                pass
    oc = case.get("output_contract")
    keys = list(oc.keys()) if isinstance(oc, dict) else (list(oc) if isinstance(oc, list) else [])
    for k in keys:
        kk = k if isinstance(k, str) else str(k)
        if kk not in res:
            fail("result.json 缺 output_contract 字段 %s" % kk)
            continue
        v = res.get(kk)
        if isinstance(v, str) and any(w in v for w in ("见 report", "见report", "说明文字", "TODO", "路径字符串")):
            fail("契约字段 %s 的值像说明文字：%r" % (kk, v[:50]))
        if kk == "required_files" and isinstance(v, list):
            for relp in v:
                if not os.path.exists(os.path.join(out, str(relp))):
                    fail("required_files 指向的文件不存在：%r" % relp)

    out_obj = {"ok": not issues, "issues": issues, "notes": notes, "n_labels": len(items),
               "contract_keys": keys, "status": res.get("status")}
    json.dump(out_obj, open(os.path.join(out, "check_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not args.quiet:
        for n in notes:
            print("  · " + n)
        for m in issues:
            print("  ✗ " + m)
        tag = "PASS" if not issues and not partial else ("PARTIAL" if not issues else "FAIL")
        print("CHECK %s（%d 项问题）-> %s" % (tag, len(issues), os.path.join(out, "check_report.json")))
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
