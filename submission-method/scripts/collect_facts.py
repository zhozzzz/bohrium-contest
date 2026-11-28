#!/usr/bin/env python3
"""collect_facts.py — 从代码/配置/日志/数据说明中抽取方法与实验要素（带来源）。

用法: python3 collect_facts.py <材料目录或case.json> --out facts.json

抽取维度（每个事实带 source: file#line 或 file:path）:
  params  参数 name=value（yaml/json/toml/ini/argparse/命令行回显），值带单位或类型;
  env     python/torch/cuda 版本、GPU 型号、框架版本;
  seeds   random seed / manual_seed / deterministic 提及;
  datasets 数据集名称、版本、路径、splits（train/val/test 比例或文件）;
  metrics 指标名与数值（acc/f1/iou/fid 等，日志行）;
  runs    训练命令、checkpoint 路径、步数/轮数、batch size。
不解析 PDF；所有值原样记录，不做归一，防止伪造。
"""
import argparse
import json
import os
import re

PARAM_NAME_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_\.]{1,40})\s*[:=]\s*(.+?)\s*[,#]?\s*$")
VERSION_RE = re.compile(r"(python\s*3\.\d+(?:\.\d+)?|torch\s*[=> ]?\s*[\d.]+|pytorch|cuda\s*\d+\.\d+|tensorflow\s*[\d.]+|numpy\s*[\d.]+|transformers\s*[= ]?\s*[\d.]+)", re.I)
GPU_RE = re.compile(r"(NVIDIA\s+[A-Z0-9 \-]{4,20}|RTX\s?\d{4}[A-Z]*|A100|V100|H100|T4)", re.I)
SEED_RE = re.compile(r"(seed[^\n]{0,40}?)(\d{1,10})", re.I)
DATASET_RE = re.compile(r"(?:dataset|data)\s*[:=]?\s*['\"]?([A-Za-z0-9_\-/\.]{3,60})", re.I)
SPLIT_RE = re.compile(r"(train|val|valid|validation|test|dev)[/:\\_ ](\d{1,3}(?:\.\d+)?%?)", re.I)
METRIC_RE = re.compile(r"\b(acc(?:uracy)?|f1|iou|fid|clip[- ]?score|psnr|ssim|bleu|rouge[123]?|auc|ap|ar)\b\s*[:=]?\s*(\d{1,3}(?:\.\d+)?)", re.I)
EPOCH_RE = re.compile(r"\b(epochs?|steps?|iterations?|batch[_ ]?size|learning[_ ]?rate|lr|weight[_ ]?decay)\b\s*[:=]?\s*([\d.eE+-]+)", re.I)
CMD_RE = re.compile(r"^(python[3]?\s+.+|bash\s+.+|sh\s+.+)$")
CHECKPOINT_RE = re.compile(r"([A-Za-z0-9_\-/\.]*(?:checkpoint|ckpt|best|latest)[A-Za-z0-9_\-/\.]*\.(pt|pth|ckpt|safetensors))", re.I)

CODE_EXT = {".py", ".sh", ".ipynb"}
CFG_EXT = {".yaml", ".yml", ".json", ".toml", ".ini", ".cfg", ".conf"}
LOG_EXT = {".log", ".out", ".txt"}
DATA_NAME_HINT = re.compile(r"(MNIST|CIFAR-\d{2}|ImageNet|COCO|ADE20K|LAION|FFHQ|Cityscapes|VOC20\d{2}|GLUE|SQuAD|Market-1501|DTD|数据集)")


def iter_files(root):
    exts = CODE_EXT | CFG_EXT | LOG_EXT
    for dp, _, fns in os.walk(root):
        for fn in sorted(fns):
            if os.path.splitext(fn)[1].lower() in exts:
                yield os.path.join(dp, fn)


def collect(root):
    facts = {"params": [], "env": [], "seeds": [], "datasets": [], "metrics": [], "runs": [], "files": []}
    seen = set()

    def add(bucket, value, source, extra=None):
        key = (bucket, value)
        if key in seen:
            return
        seen.add(key)
        item = {"value": value, "source": source}
        if extra:
            item.update(extra)
        facts[bucket].append(item)

    for path in iter_files(root):
        ext = os.path.splitext(path)[1].lower()
        rel = os.path.relpath(path, root)
        facts["files"].append({"path": rel, "ext": ext})
        try:
            lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
        except Exception:  # noqa: BLE001
            continue
        for i, line in enumerate(lines, 1):
            src = f"{rel}:{i}"
            s = line.strip()
            if ext in CFG_EXT:
                m = PARAM_NAME_RE.match(line)
                if m and re.search(r"[\d.\"'\[\{]", m.group(2)):
                    add("params", f"{m.group(1)} = {m.group(2)[:80]}", src,
                        {"name": m.group(1), "value": m.group(2).strip()[:80]})
            if ext in LOG_EXT or ext in CODE_EXT:
                for m in VERSION_RE.finditer(line):
                    add("env", m.group(0), src)
                for m in GPU_RE.finditer(line):
                    add("env", m.group(0), src)
                m = SEED_RE.search(line)
                if m:
                    add("seeds", m.group(0).strip()[:80], src, {"seed": m.group(2)})
            if ext in CODE_EXT:
                if "manual_seed" in line or "random.seed" in line or "seed_everything" in line:
                    m = re.search(r"(\d{1,10})", line)
                    if m:
                        add("seeds", s[:90], src, {"seed": m.group(1)})
                m = DATASET_RE.search(line)
                if m and DATA_NAME_HINT.search(line):
                    add("datasets", f"{m.group(1)}", src)
                for m in METRIC_RE.finditer(line):
                    add("metrics", f"{m.group(1)} = {m.group(2)}", src,
                        {"name": m.group(1), "value": m.group(2)})
                for m in EPOCH_RE.finditer(line):
                    add("params", f"{m.group(1)} = {m.group(2)}", src,
                        {"name": m.group(1).lower(), "value": m.group(2)})
                if CMD_RE.match(s) and ("train" in s or "python" in s):
                    add("runs", s[:200], src)
                for m in CHECKPOINT_RE.finditer(line):
                    add("runs", f"checkpoint: {m.group(0)}", src)
            if ext in LOG_EXT:
                for m in SPLIT_RE.finditer(line):
                    add("datasets", f"{m.group(1)}: {m.group(2)}", src)
                for m in METRIC_RE.finditer(line):
                    add("metrics", f"{m.group(1)} = {m.group(2)}", src,
                        {"name": m.group(1), "value": m.group(2)})
        # 文件名级数据集线索
        if DATA_NAME_HINT.search(os.path.basename(path)):
            add("datasets", os.path.basename(path), f"{rel} (filename)")
    return facts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    root = args.root
    if root.endswith(".json") and os.path.isfile(root):
        data = json.load(open(root, encoding="utf-8"))
        base = os.path.dirname(os.path.abspath(root))
        root = base  # case.json 所在目录视为材料根
    facts = collect(root)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(facts, f, ensure_ascii=False, indent=1)
    print({k: len(v) for k, v in facts.items()})


if __name__ == "__main__":
    main()
