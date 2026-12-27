#!/usr/bin/env python3
"""apply_synthesis.py — 把 Agent 亲手写的综合稿回填进 v1 底座 result/report。

用法:
  python scripts/apply_synthesis.py --out /app/output --input /input \
      --synthesis /app/work/synthesis.json

只做：校验 synthesis.json -> 覆盖 result.conclusions 的 text/evidence_ids/strength
      -> 写 result.summary / output_contract -> 替换 report §6、追加 §5/§7 文字
      -> 检查 10 个 `##` 标题仍在。
绝不改 research_kit/run_research/check_evidence；绝不运行检索；校验失败不写任何文件。
"""
import argparse
import json
import os
import re
import sys

HEADINGS = [
    "## 1. 研究问题与拆解",
    "## 2. 检索计划与可复跑检索记录",
    "## 3. 证据矩阵",
    "## 4. 覆盖矩阵与检索缺口",
    "## 5. 冲突证据比较",
    "## 6. 综合结论",
    "## 7. 研究空白",
    "## 8. 事实、推断与不确定",
    "## 9. 局限与不确定性",
    "## 10. 复现",
]
ALLOWED_STRENGTH = {"consistent", "consistent-negative", "conflicting", "context-only", "none"}


def fail(msg):
    print("apply_synthesis: ERROR: " + msg, file=sys.stderr)
    return 1


def read_json(path, label):
    try:
        return json.load(open(path, encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("%s parse/read failed: %s (%s)" % (label, path, exc))


def load_case(input_dir):
    for name in ("case.json", "case.yml", "case.yaml"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p) and name.endswith(".json"):
            try:
                return json.load(open(p, encoding="utf-8-sig"))
            except Exception:  # noqa: BLE001
                return {}
    return {}


def section_span(report, heading, next_heading):
    start = report.find(heading)
    if start < 0:
        raise ValueError("report 缺章节: %s" % heading)
    end = report.find(next_heading, start + len(heading))
    if end < 0:
        raise ValueError("report 缺后续章节: %s" % next_heading)
    return start, end


def replace_section(report, heading, next_heading, body):
    start, end = section_span(report, heading, next_heading)
    return report[:start + len(heading)] + "\n\n" + body.rstrip() + "\n\n" + report[end:], start, end


def append_before(report, before_heading, text):
    idx = report.find(before_heading)
    if idx < 0:
        raise ValueError("report 缺章节: %s" % before_heading)
    return report[:idx] + "\n" + text.rstrip() + "\n\n" + report[idx:]


def clean_note(s):
    # 不引入新的二级标题，避免改变既有 10 节结构。
    return re.sub(r"(?m)^##(?!#)", "###", str(s or "").strip())


def render_conclusions(summary, conclusions):
    lines = []
    if summary:
        lines += ["**总综述**：" + summary.strip(), ""]
    for c in conclusions:
        ids = ", ".join(c.get("evidence_ids") or []) or "无"
        lines += ["### %s（%s；证据 [%s]）" % (c["subquestion_id"], c["strength"], ids), "",
                  (c.get("text") or "").strip(), ""]
    return "\n".join(lines).rstrip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--synthesis", required=True)
    args = ap.parse_args()

    res_path = os.path.join(args.out, "result.json")
    report_path = os.path.join(args.out, "report.md")
    if not os.path.exists(res_path) or not os.path.exists(report_path):
        return fail("缺 %s 或 %s；请先跑一次 run_research.py 生成底座" % (res_path, report_path))
    if not os.path.exists(args.synthesis):
        return fail("缺 synthesis.json: %s" % args.synthesis)

    try:
        res = read_json(res_path, "result.json")
        report = open(report_path, encoding="utf-8").read()
        synth = read_json(args.synthesis, "synthesis.json")
    except Exception as exc:  # noqa: BLE001
        return fail(str(exc))
    case = load_case(args.input)

    if not isinstance(synth, dict):
        return fail("synthesis.json 顶层必须是 object")
    summary = synth.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        return fail("synthesis.summary 必须是非空字符串（Agent 写的总综述）")
    items = synth.get("conclusions")
    if not isinstance(items, list) or not items:
        return fail("synthesis.conclusions 必须是非空数组")

    sub_ids = [str(s.get("id")) for s in (res.get("subquestions") or []) if isinstance(s, dict)]
    if not sub_ids:
        return fail("result.subquestions 为空，无法回填")
    ev_ids = {str(e.get("evidence_id")) for e in (res.get("evidence_matrix") or []) if isinstance(e, dict)}
    existing = {str(c.get("subquestion_id")): c for c in (res.get("conclusions") or []) if isinstance(c, dict)}

    seen, new_conclusions = set(), []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            return fail("conclusions[%d] 不是 object" % i)
        sid = str(item.get("subquestion_id") or "")
        if sid not in sub_ids:
            return fail("conclusions[%d] 的 subquestion_id 不存在：%s" % (i, sid))
        if sid in seen:
            return fail("subquestion_id 重复：%s" % sid)
        seen.add(sid)
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            return fail("%s 缺非空 text（Agent 深度结论）" % sid)
        base = existing.get(sid, {})
        ids = item.get("evidence_ids")
        if ids is None:
            ids = base.get("evidence_ids", [])
        if not isinstance(ids, list):
            return fail("%s.evidence_ids 必须是数组" % sid)
        ids = [str(x) for x in ids]
        bad = [x for x in ids if x not in ev_ids]
        if bad:
            return fail("%s 引用了不存在的 evidence_ids：%s" % (sid, bad))
        strength = item.get("strength") or base.get("strength")
        if strength not in ALLOWED_STRENGTH:
            return fail("%s.strength 非法：%s" % (sid, strength))
        if strength != "none" and not ids:
            return fail("%s strength=%s 但 evidence_ids 为空" % (sid, strength))
        c = dict(base)
        c.update({"subquestion_id": sid, "text": text.strip(), "evidence_ids": ids, "strength": strength})
        new_conclusions.append(c)
    missing = [x for x in sub_ids if x not in seen]
    if missing:
        return fail("synthesis 未覆盖全部子问题，缺少：%s" % ", ".join(missing))
    order = {sid: i for i, sid in enumerate(sub_ids)}
    new_conclusions.sort(key=lambda c: order.get(c["subquestion_id"], 999))

    # 先在内存完成全部修改与自检，任何失败都不落盘。
    new_res = json.loads(json.dumps(res, ensure_ascii=False))
    new_res["conclusions"] = new_conclusions
    new_res["summary"] = [summary.strip()]
    if "output_contract" in case:
        new_res["output_contract"] = case.get("output_contract")
    new_res.setdefault("change_log", []).append(
        {"step": "synthesis", "what": "Agent 综合稿回填：summary+%d 条结论；未重跑检索/底座脚本" % len(new_conclusions)})

    new_report = report
    try:
        body = render_conclusions(summary, new_conclusions)
        new_report, _, _ = replace_section(new_report, "## 6. 综合结论", "## 7. 研究空白", body)
        conflict_notes = synth.get("conflict_notes")
        if isinstance(conflict_notes, str) and conflict_notes.strip():
            new_report = append_before(new_report, "## 6. 综合结论",
                                       "### 冲突机制分析（Agent）\n\n" + clean_note(conflict_notes))
        gaps_prose = synth.get("research_gaps_prose")
        if isinstance(gaps_prose, str) and gaps_prose.strip():
            new_report = append_before(new_report, "## 8. 事实、推断与不确定",
                                       "### 研究空白展开（Agent）\n\n" + clean_note(gaps_prose))
    except Exception as exc:  # noqa: BLE001
        return fail("report 回填失败：%s（未写文件）" % exc)

    missing_heads = [h for h in HEADINGS if h not in new_report]
    if missing_heads:
        return fail("回填后 report 缺章节：%s（未写文件）" % missing_heads)
    if "## 6. 综合结论" not in new_report or "## 7. 研究空白" not in new_report:
        return fail("回填后 §6/§7 结构异常（未写文件）")

    # 原子写入：先写临时文件，再替换；result 与 report 均保持原文件名。
    for path, content in ((report_path, new_report), (res_path, json.dumps(new_res, ensure_ascii=False, indent=1))):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    print("apply_synthesis: ok | conclusions=%d | summary_len=%d -> %s" % (
        len(new_conclusions), len(summary.strip()), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
