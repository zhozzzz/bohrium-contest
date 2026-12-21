---
name: auditable-data-cleaning
description: 脏数据表 → 逐格留痕、可回放的清洗。一条命令跑完：自动起草 rules.json（默认缺失/未检出/哨兵规则 + 列启发式：id 列作去重键、浓度单位换算表）→ clean（缺失/未检出/低检出限/哨兵/单位/日期/文字数字/上下限/异常值只标记/去重）→ verify_clean（V1–V10 独立回放）→ result.json。适用于"科研数据清洗与处理"类任务。
---

# 可审计的数据清洗（一条命令版）

## 快速开始（30 秒）

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name run.py
python $SKILL/scripts/run.py        # 自动找 /input 下的 csv/tsv，自动起草 rules.json，产物写 /app/output
```

产物：`/app/output/` 下 `cleaned.csv`、`cleaning_log.json`（逐格 before/after/action/reason）、`row_changes.csv`、
`dq_report.json`/`.md`（字段级质量报告）、`manifest.json`（输入/规则/脚本 sha256）、`clean_check.json`、`result.json`。

## 规则外置，可改后再跑

第一次跑会把规则写到 `/app/work/rules.json`：

```json
{"missing_tokens": ["", "na", "nan", "-", "空"], "not_detected_tokens": ["nd", "未检出", "bdl"],
 "sentinels": [-999, -9999, 9999, -99], "lod_policy": "missing",
 "units": {"浓度(mg/L)": {"target": "mg/L", "factors": {"mg/L": 1.0, "μg/L": 0.001}}},
 "dedup_key": ["样品编号"], "dedup_keep": "most_complete", "outlier_iqr_k": 1.5}
```
- 自动起草：`dedup_key` = 名字像 id/编号/样本/样品/sample 的第一列；`units` = 某列同时出现两种以上质量浓度单位时按出现最多的为 target 建换算表（mg/L、g/L、μg/L、ng/mL…）。
- 想加：`limits`（如 `{"pH": [0, 14]}`）、`lowercase`、`categorical_map`、`round`（见 `assets/cleaning_rules.md`）。

## 5 条硬规则

1. **每个改动都留痕**：任何单元格变化都有 `before / after / action / reason`（`cleaning_log.json` + `row_changes.csv`）。
2. **异常值只标记不改数**：加 `flag_outlier_<列>` 列，原值保留，IQR 倍数可配。
3. **不覆盖原文件**、不静默删行：去重统计 `removed_exact / removed_key` 都写进 `dq_report`；有主键优先按主键去重，保留缺失最少的一行。
4. **单位与日期**：只做可核对的换算（记录 `x 因子`）与 ISO 8601 标准化；未知单位记 `unit_unknown` 不猜。
5. **复核回放**：`verify_clean.py` 从原始数据重放规则并逐格比对（V1–V10），`clean_check.json.ok=true` 才算过。

## 常见变体

- 给了自己的规则：`python scripts/run.py --rules my_rules.json`
- 指定去重主键：`--key 样品编号,采样日期`
- 没有可识别的列：脚本不猜，`result.json.uncertainty` 会写出来，照提示改 `rules.json`。

## 依赖

纯 Python 3 标准库（`csv/json/hashlib`），不需要 pandas。输入 csv（utf-8/utf-8-sig）或 tsv（自动嗅探分隔符）。

## 更多

- 原版详细说明：`reference.md`；规则细则：`assets/cleaning_rules.md`、`assets/default_rules.json`
- 示例：`examples/example_dq_report.md`、`examples/example_result.json`、`examples/example_comparison.md`
- 设计说明与效果：`SUBMISSION.md`
