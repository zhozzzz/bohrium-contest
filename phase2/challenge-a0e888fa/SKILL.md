---
name: auditable-data-cleaning
description: revision2 安全版科研数据清洗：先读 case.json / task.md / 数据字典 / per-metric unit-QC / cleaning workorder，选对目标表，再按有来源的规则清洗；默认不做 IQR 总体推断、不自动去重、不填补缺失/无效源值；逐格留痕（含规则来源）、契约真值 result.json。适用于"科研数据清洗与处理"类任务。
---

# 可审计的数据清洗（v3 / revision2 安全版）

**先读规则，再碰数据。** 默认规则只做确定性的存储/编码/格式修复；统计推断、去重、填补都必须来自字典或 workorder 的显式要求。

## 0. 强制 Step 0：先读材料（不要跳过）

1. 读 `/input/case.json`、`/input/task.md`。
2. 读数据字典（`materials` 的 `data_dictionary` / `dictionary` / 字段说明）和 per-metric unit/QC。
3. 读 cleaning workorder（`materials` 的 `cleaning_workorder` / `workorder` 文件或 case 内字段）。
4. 选**目标数据表**，优先级：
   - `case.json.materials` 角色为 `data_table` / `data` 的路径；
   - workorder 明确点名的 `.csv/.tsv`；
   - 排除 `dictionary`/`workorder`/`rules`/`qc` 类文件后，与字典字段匹配最多的表。
5. 不得把第一个 CSV 当数据表；若多个候选无法判定、选中表像字典、行数过少或字段完全不匹配：
   在 `result.json.uncertainty` 写 `cannot_judge` / `material_missing`，`status=partial`，不要硬洗。

**revision2 红线**：不推断 population statistics（不默认做 IQR/异常值推断）；不 impute missing/invalid source values（不均值/中位数/众数填补）；不凭空造规则。
哨兵值（如 -999）只有字典/workorder 标明含义时才按缺失标记；`sentinels` 默认空。

## 1. 一条命令

```bash
SKILL=/skills/weekly-skill
if [ ! -f "$SKILL/scripts/run.py" ]; then
  SKILL=$(dirname "$(dirname "$(find /skills -name run.py 2>/dev/null | head -1)")")
fi
python3 "$SKILL/scripts/run.py"        # 自动找 /input 下的 case/字典/workorder/数据表
python3 "$SKILL/scripts/run.py" --input /input --out /app/output --work /app/work
python3 "$SKILL/scripts/run.py" --rules /app/work/rules.json   # 规则已编辑时复用
```

`run.py` 先写安全骨架 `result.json`（case_id、status=partial），再跑：
`case_rules.py`（预检/选表/规则来源）→ `clean.py` → `verify_clean.py` → `run_all.py`（真实 result）。
退出码：0 = success；3 = 找不到可用数据表/输入缺失；6 = partial（**已落盘，不是崩溃；不要盲目重试**）。
如果自动起草漏了 workorder 的规则：先核对材料，编辑 `/app/work/rules.json`（补 `sentinels`/`units`/`dedup_key` 等），再运行
`python3 "$SKILL/scripts/run.py" --rules /app/work/rules.json`；`run.py` 支持 `--rules` 直读。

## 2. 规则从哪来

- 默认（`assets/default_rules.json`）：`sentinels=[]`、`dedup_key=[]`、`dedup_enabled=false`、`outlier_iqr_k=null`、`impute_policy=none`、`lod_policy=keep`、`date_convert=auto`；缺失记号收窄为 `["", "na", "n/a", "nan", "null", "missing"]`，`not_detected_tokens=[]`；只保留存储/编码/空白修复，**未授权的数值格原样保留**。
- 明确来自 workorder/字典才启用：单位换算（`units` + 目标单位）、上下限（`limits`）、去重（`dedup_key`）、IQR（仅显式 `outlier_iqr_k`）、缺失/哨兵/未检测码、四舍五入、大小写/分类映射。
- 字典的字段级 `missing_code`/哨兵只作用于该列（`missing_tokens_by_field`/`sentinels_by_field`），不污染备注等文本列；日期默认 `auto`（只有混格式/显式规则才转 ISO）；未命中规则的数值格保留原串。
- 每条规则在 `rules.json.rule_sources`、`dq_report.rule_sources`、`cleaning_log` 的 `rule_source`、`row_changes.csv` 的 `rule_source` 中记录来源（字典行 / workorder / 默认值）。
- 阈值/列名不一致时不猜：写进 `uncertainty`，必要时 `partial`。

## 3. 清洗动作（逐格留痕）

缺失/未检测/`<LOD`（默认 `keep`）/哨兵/上下限/单位/日期（默认仅混格式或显式规则）/数字文本/分类/异常值标记/去重；
每个被改动单元格写 `row, field, before, after, action, reason, rule_source`。
不覆盖原文件、不静默删行；**数值格未命中规则时原样保留**（`"2.0"`、`"001"`、未知单位 `"12 mg/L"` 不静默改写/删单位）；
未知单位记 `unit_unknown` 并按列汇总 residual；异常值只标记不删（且必须显式启用 IQR）；`<LOD` 默认不改。
`verify_clean` 新增铁闸：保留行上，凡 before != after 必须有匹配日志且 `rule_source` 非空；否则 `clean_check` 不通过。

## 4. 结果契约（result.json）

- `output_contract` 原样保留；**顶层绝不抄契约说明串**。
- `case_id` 同时认 `case_id` / `id`。
- `required_files` 逐项检查真实存在；非默认命名（含子目录的 `.csv/.json/.md`）从真实产物复制补齐；写 `missing_required_files`。
- 顶层已知契约键映射到真实产物（如 `cleaned_csv` → `cleaned_data.csv` / `cleaned.csv`、`quality_report` → `quality_report.json` / `dq_report.json`）；认不出的键写 `null` 并在 `output_contract_notes` 说明。
- `must_keep` 是结构化真实值：输入/输出行数、删除行数、动作数、规则数、去重/IQR/填补策略、报告自洽核对。
- 顶层 `sources`：输入、case/task、字典/workorder、rules、脚本的路径与 sha256。
- `uncertainty` 使用三类：`material_missing` / `cannot_judge` / `run_failed`，并汇总到 `uncertainty_by_category`。
- **V11 铁闸**：逐格对保留行 `before/after`，有差异无日志、日志链不吻合、空 `rule_source` 均失败；`clean_check.stats` 写出计数。

产物：`cleaned.csv`、`cleaning_log.json`、`row_changes.csv`、`dq_report.json`、`dq_report.md`、`manifest.json`、
`clean_check.json`、`rules.json`、`result.json`。

## 5. 适用与限制

- 适用：CSV/TSV 科研表格的缺失/无效值登记、单位/格式修复、显式去重/QC、字段级质量报告与复核。
- 不适用：统计建模/显著性检验、没有来源的填补/异常推断、图表美化、数据库治理、论文写作。
- 本地测试/示例是合成的 revision2 风格案例，不是官方固定案例结果；`SUBMISSION.md` 已标注。
