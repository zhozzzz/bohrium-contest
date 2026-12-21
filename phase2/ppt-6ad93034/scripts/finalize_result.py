#!/usr/bin/env python3
"""finalize_result.py — 把自检结果合并进 result.json，并把 case 的 output_contract 字段带进来。

用法:
  python scripts/finalize_result.py --result /app/output/result.json \
      --lint /app/work/selfcheck_lint.json --check /app/work/selfcheck.json \
      [--case /input/case.json] [--uncertainty "文字"] [--change "文字"]

行为:
  * selfcheck: outline_lint / check_deck 的 pass 状态 + quotes / numbers 统计；
  * output_contract: 若 case.json 里有 output_contract 字典，原样写入 result["output_contract"]，
    并把其中 result.json 尚未有的键镜像到顶层（不改已有值）；
  * status: 两个维护性规则 —— check_deck FAIL 或 preview 缺失 → partial（已经有 success 也降为 partial
    仅当 check 失败时；预览缺失按 build_deck 的原意保留 partial）。
"""
import argparse
import json
import os


def load(p):
    if p and os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--lint", default="")
    ap.add_argument("--check", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--uncertainty", default="")
    ap.add_argument("--change", default="")
    args = ap.parse_args()

    res = load(args.result) or {"status": "failed", "artifacts": {}}
    lint = load(args.lint)
    chk = load(args.check)

    sc = {}
    if lint:
        st = lint.get("stats", {})
        sc["outline_lint"] = "PASS" if lint.get("ok") else "FAIL"
        sc["quotes"] = "%d/%d" % (st.get("quotes_verified", 0), st.get("quotes", 0))
        sc["numbers"] = "%d/%d" % (st.get("numbers_traceable", 0), st.get("numbers_checked", 0))
        sc["evidence_slides"] = "%d/%d" % (st.get("slides_with_evidence", 0), max(0, st.get("slides", 1) - 1))
    if chk:
        st = chk.get("stats", {})
        sc["check_deck"] = "PASS" if chk.get("ok") else "FAIL"
        sc["notes"] = "%d/%d" % (st.get("with_notes", 0), st.get("slides", 0))
    res["selfcheck"] = sc

    if chk and not chk.get("ok"):
        if res.get("status") == "success":
            res["status"] = "partial"
        res.setdefault("uncertainty", []).append("check_deck reported errors; see selfcheck")
    if lint and not lint.get("ok") and res.get("status") == "success":
        res["status"] = "partial"

    case = load(args.case)
    if case:
        res.setdefault("case_id", case.get("case_id") or case.get("id"))
        oc = case.get("output_contract")
        if isinstance(oc, dict):
            res["output_contract"] = oc
            for k, v in oc.items():
                if k not in res:
                    res[k] = v

    if args.uncertainty:
        res.setdefault("uncertainty", []).append(args.uncertainty)
    if args.change:
        res.setdefault("change_log", []).append(args.change)

    os.makedirs(os.path.dirname(os.path.abspath(args.result)) or ".", exist_ok=True)
    json.dump(res, open(args.result, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("finalized:", args.result, "| status:", res.get("status"), "| selfcheck:", sc)


if __name__ == "__main__":
    main()
