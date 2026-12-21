#!/usr/bin/env python3
"""finalize_result.py — 把 figure_check.json 合并进 result.json，并带进 case.json 的 output_contract。

用法:
  python scripts/finalize_result.py --result /app/output/result.json --check /app/output/figure_check.json \
      [--case /input/case.json] [--uncertainty "文字"] [--change "文字"]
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
    ap.add_argument("--check", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--uncertainty", default="")
    ap.add_argument("--change", default="")
    args = ap.parse_args()

    res = load(args.result) or {"status": "failed", "artifacts": {}}
    chk = load(args.check)

    if chk is not None:
        st = chk.get("stats", {})
        res["selfcheck"] = {
            "figure_check": "PASS" if chk.get("ok") else "FAIL",
            "errors": chk.get("errors", []),
            "warnings": chk.get("warnings", []),
            "groups_checked": st.get("groups_checked"),
            "groups_mismatch": st.get("groups_mismatch"),
            "png_dpi": st.get("png_dpi"),
            "min_font_pt": st.get("min_font_pt"),
            "min_luminance_gap": st.get("min_luminance_gap_first4"),
        }
        if not chk.get("ok"):
            if res.get("status") == "success":
                res["status"] = "partial"
            res.setdefault("uncertainty", []).append("figure_check reported errors; see figure_check.json")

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
    print("finalized:", args.result, "| status:", res.get("status"), "| selfcheck:", res.get("selfcheck", {}).get("figure_check"))


if __name__ == "__main__":
    main()
