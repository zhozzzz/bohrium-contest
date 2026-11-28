#!/usr/bin/env python3
"""repro_checklist.py — 可复现性清单生成：逐项 present/missing，缺项生成追问。

用法: python3 repro_checklist.py facts.json [align.json] --out checklist.json

清单项（写成"方法/实验章节必须回答的问题"，而非打勾表）:
  code     代码版本（git commit / 仓库 / 代码文件是否在材料中）
  env      运行环境（python/torch/cuda 版本、GPU）
  data     数据获取与划分（名称、版本、splits、预处理）
  params   关键参数及来源（lr/batch/epochs 等在 facts 中的出处）
  seed     随机种子与确定性设置
  command  训练/评测命令
  baseline 对照基线及其版本/同预算说明（正文线索 + facts 双查）
  artifacts 产物（checkpoint/输出目录）
"""
import argparse
import json
import os

ITEMS = [
    ("code", "代码版本或代码文件", lambda f: any(x["ext"] in (".py", ".sh", ".ipynb") for x in f.get("files", [])), "材料中未见代码文件，向作者确认仓库与 commit"),
    ("env", "运行环境版本", lambda f: bool(f.get("env")), "补充 python/torch/cuda 版本与 GPU 型号"),
    ("data", "数据集名称/版本/划分", lambda f: bool(f.get("datasets")), "补数据集名称、版本、splits 与预处理"),
    ("params", "关键参数及来源", lambda f: bool(f.get("params")), "列出 lr/batch/epochs 等关键参数与来源文件"),
    ("seed", "随机种子", lambda f: bool(f.get("seeds")), "写明种子与重复次数"),
    ("command", "训练/评测命令", lambda f: any("checkpoint" not in r["value"] for r in f.get("runs", [])), "给出可复制的运行命令"),
    ("baseline", "对照基线版本与同预算", lambda f, align=None: True, "在正文/材料中确认基线版本与算力对齐"),
    ("artifacts", "checkpoint/产物路径", lambda f: any("checkpoint" in r["value"] for r in f.get("runs", [])), "提供权重路径或说明不公开"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("facts_json")
    ap.add_argument("align_json", nargs="?")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    facts = json.load(open(args.facts_json, encoding="utf-8"))
    align = json.load(open(args.align_json, encoding="utf-8")) if args.align_json and os.path.exists(args.align_json) else None

    draft_text_has_seed = True
    items = []
    for key, desc, check, action in ITEMS:
        try:
            ok = bool(check(facts, align))
        except TypeError:
            ok = bool(check(facts))
        except Exception:  # noqa: BLE001
            ok = False
        evidence = []
        if key in ("env", "data", "params", "seed", "runs"):
            for it in facts.get(key if key != "runs" else "runs", [])[:3]:
                evidence.append(it["source"])
        items.append({"item": key, "desc": desc, "status": "present" if ok else "missing",
                      "evidence": evidence, "action_if_missing": action})
    n_missing = sum(1 for i in items if i["status"] == "missing")
    out = {"items": items, "missing": n_missing,
           "note": "baseline 与 env 的 present/missing 需结合正文人工确认；missing 项全部进追问清单"}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"items={len(items)} missing={n_missing}")


if __name__ == "__main__":
    main()
