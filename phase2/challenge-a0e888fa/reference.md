---
name: auditable-data-cleaning
description: revision2 安全版科研数据清洗（详细参考）：读 case/task/字典/workorder 与 per-metric unit-QC；选目标表；只执行有来源的规则；默认不 IQR、不自动去重、不填补；逐格 before/after/action/reason/rule_source；契约真值 result.json。
---

# 科研数据清洗（v3 详细参考）

把一张脏表变成**能直接进下游统计**的干净表，同时做到：**每个被改动的格子都能查到 before/after/action/reason/rule_source；报告里的每个数字都能从 cleaned.csv 与日志重算出来。**
本参考是 `SKILL.md` 的展开。`SKILL.md` 的 Step 0 是强制入口；本文件给出手工核对/改规则的细节。

## 0. 适用、红线与运行时

- 适用：CSV/TSV/SQLite 表格的缺失/无效值登记、按字典的单位/格式修复、显式去重/QC、字段级质量报告、可复跑流水线。
- 不适用：统计检验与建模、没有来源的统计推断/填补、图表美化、数据库运维、实验设计、论文写作。
- 运行时：`/input/case.json`、`/input/task.md`、`/input/` 下数据与材料；工作 `/app/work`；产物 `/app/output`。

**revision2 红线**：`task.md` 明确要求“已发表汇总表转录 + 存储/编码故障 + 字典 + 分指标 unit/QC + 显式 cleaning workorder”，
并明确 **Do not infer population statistics or impute missing/invalid source values**。
因此 v3 默认 `sentinels=[]`、`dedup_key=[]`、`dedup_enabled=false`、`outlier_iqr_k=null`、
`impute_policy=none`、`lod_policy=keep`、`date_convert=auto`；
不做 IQR 总体推断、不做均值/中位数/众数填补；哨兵/去重/单位/上下限/QC 只有在 workorder/字典显式给出时才执行。
数值格未命中规则时原样保留；字典的 `missing_code`/sentinel 只作用于该列。

## 1. Step 0：选表和读规则

1. 读 `/input/case.json`、`/input/task.md`。
2. 读数据字典（`materials` 的 `data_dictionary`/`dictionary`/字段说明）与 per-metric unit/QC。
3. 读 cleaning workorder（`materials` 的 `cleaning_workorder`/`workorder` 或 case 内字段）。
4. 选目标表：
   - `case.json.materials` 角色为 `data_table`/`data` 的路径；
   - workorder 明确点名的 `.csv/.tsv`；
   - 排除 `dictionary`/`workorder`/`rules`/`qc` 类文件后，与字典字段匹配最多的表。
5. 不拿第一个 CSV 当数据表；多个候选无法判定、表像字典、行数过少、字段完全不匹配 →
   `result.json.uncertainty` 写 `cannot_judge`/`material_missing`，`status=partial`，不硬洗。

**支持的字典/workorder 形态**（不固定 schema，尽量通用）：
- JSON：字段映射、`fields`/`columns`/`metrics` 列表、per-field `unit`/`units`/`target`/`factors`/`limits`/`qc`/`missing`/`sentinels`/`round`；
- CSV/TSV：字段列 + 单位/目标/允许单位/QC/缺失码/哨兵/上下限列；
- 文本/Markdown：pipe 表或 `field: 说明`；
- workorder：JSON 或文本；识别目标表、`dedup`/`outlier`/`impute`/`unit` 的显式开关；`do not / 不要 / 不` 优先；
- `case.json` 里 `id`/`case_id`、`materials`、`output_contract`、`workorder`、`data_dictionary`、`dictionary` 等常见键名。

## 2. 规则来源与默认值

`assets/default_rules.json` 的 v3 默认：
- `missing_tokens=["","na","n/a","nan","null","missing"]`、`not_detected_tokens=[]`（v3 默认收窄；其余记号仅字典/workorder 显式配置）；
- `missing_tokens_by_field`/`not_detected_tokens_by_field`/`sentinels_by_field`：字典指标级规则（不污染文本列）；
- `sentinels=[]`、`units={}`、`limits={}`、`lowercase=[]`、`categorical_map={}`、`round={}`；
- `dedup_key=[]`、`dedup_enabled=false`、`outlier_iqr_k=null`、`impute_policy=none`；
- `lod_policy=keep`（`<LOD` 默认原样保留；只有显式规则才 `missing`/`half`；task.md no-impute 红线强制 keep）；
- `date_convert=auto`（只有同列混格式或显式日期规则才转 ISO；格式统一保留原串）；
- `rule_sources={}` 由 `case_rules.py` 填入。

每个规则来源写入：
- `rules.json.rule_sources`（如 `dictionary:00_dictionary.csv row 3`、`workorder:...`、`default_rules...`）；
- `dq_report.json.rule_sources`；
- `cleaning_log.json` 的每个 action `rule_source`；
- `row_changes.csv` 的 `rule_source` 列。

## 3. 流程

### 推荐：一条命令

```bash
python3 $SKILL/scripts/run.py
python3 $SKILL/scripts/run.py --input /input --out /app/output --work /app/work
python3 $SKILL/scripts/run.py --rules /app/work/rules.json   # 规则已编辑时复用
```

`run.py`：预检 → 写 partial 骨架 result → 写 work/rules.json（已存在则复用，除非 `--rules`）→
`run_all.py`（clean → verify → 契约真值 result）。退出码：0 success；3 无数据表/缺输入；6 partial。

### 手动分步

```bash
python3 $SKILL/scripts/clean.py --data data.csv --out /app/work --rules /app/work/rules.json
python3 $SKILL/scripts/verify_clean.py --data data.csv --out /app/work --outfile /app/work/clean_check.json
```

没有 workorder/字典时：仍然可以产出 cleaned.csv，但 `run_all` 会写 `status=partial` 和 `material_missing`；
请按上面的优先级补材料或手工补 `rules.json`，不要为了让 status 变成 success 而编造规则。

## 4. 清洗动作（逐格留痕）

| 类别 | 规则 | 触发/来源 |
|---|---|---|
| 文本归一 | 去零宽/空白压缩 | 默认存储/编码修复 |
| 缺失分层 | 默认空/NA/NaN/null/missing → `missing_token`；`<x` 默认 keep；ND/哨兵/上下限越界需显式规则；字典指标级 `missing_code` 只作用于该列 | 默认收窄；其余字典/workorder |
| 单位 | 只对字典/workorder 定义的单位真正换算；未知单位保留原串（含单位）并记 `unit_unknown` residual | 显式单位规则 |
| 日期 | 默认 `auto`：只同列混格式才转 ISO；显式 `always`/`never` 覆盖；统一格式保留原串 | 字典日期类型/ISO 或 workorder 显式 |
| 数字文本 | 千分位/数值文本规范化，且只在实际修复时改并记 `number_text` | 存储故障修复 |
| 未命中数值 | 未被任何规则命中的数值格原样保留（`2.0`/`001`/`-3.0` 等）；`fmt()` 不静默改写 | v3 单元格式保全 |
| 分类 | `lowercase`/`categorical_map` | 字典/workorder 明确 |
| 异常值 | Tukey IQR，只加 `flag_outlier_*` 不删 | **只有**显式 `outlier_iqr_k` |
| 去重 | 全行重复 + 主键重复，保留策略可配 | **只有**显式 dedup/workorder/字典 |
| 四舍五入 | 按 `round` | 字典/workorder 明确 |

不覆盖原文件、不静默删行；每个动作都写 before/after/action/reason/rule_source。

## 5. 复核（`verify_clean.py`）

| code | 查什么 |
|---|---|
| V1 | 行数核对：输入 − 删全行重复 − 删主键重复 == cleaned == 报告 out |
| V2 | 哨兵/缺失码/未检测码按列清零；`lod_policy!=keep` 时 `<LOD` 清零；keep 时允许保留 |
| V3 | 日志 `after` 与 cleaned 逐格相等 |
| V4 | 报告数字自洽（缺失数/缺失率/异常值数/动作计数/转换计数） |
| V5 | 数值列与 flag 列类型 |
| V6 | 列结构（原列同序 + flag 列） |
| V7 | row_changes 行数 == actions_total |
| V8 | 原文件 sha256 不变 |
| V9 | 仅在显式启用去重时要求无全行/主键重复 |
| V10 | 上下限 |
| V11 | 铁闸：保留行上 before→after 的每个差异都有匹配日志链；所有 action 的 `rule_source` 非空 |

## 6. 结果契约

`result.json`：`case_id`、`status`、`selected_table`、`selection`、`artifacts`、`rows`、`action_counts`、
`selfcheck`、`uncertainty`（按 `material_missing`/`cannot_judge`/`run_failed` 三类）、`uncertainty_by_category`、
`change_log`、`output_contract`（原样保留）、`required_files`（真实存在）、`missing_required_files`、`must_keep`（结构化真实值）、
`sources`（输入/case/task/字典/workorder/rules/脚本路径+sha256）、`output_contract_notes`。

- **顶层绝不抄 `output_contract` 的说明串**。
- 已知契约键（如 `cleaned_data`/`quality_report`/`audit`/`rules`/`manifest`）映射到真实产物，优先映射到 `required_files` 里复制出的同名文件；认不出的键写 `null` 并在 `output_contract_notes` 说明。
- `required_files` 非默认命名（含子目录 `.csv/.json/.md`）从真实产物复制补齐；缺失写 `missing_required_files` 并 `status=partial`。
- `must_keep` 包含：输入/输出行数、删除行数、动作数、规则数、去重/IQR/填补策略、报告自洽、required_files 是否齐全。
- 结果中不写官方分数、不冒充官方运行结果。

## 7. 异常处理（写 `uncertainty` 再继续）

| 情况 | 处置 |
|---|---|
| 缺 case/task/字典/workorder | 各自 `material_missing`；仍可清洗但 `partial` |
| 多候选/像字典/行数过少/字段不匹配 | `cannot_judge`；不要硬洗/不要报 success |
| 编码不是 UTF-8 | `dataio` 依次试 utf-8-sig/utf-8/gbk/latin-1，报告编码 |
| 单位未知 | 记 `unit_unknown` 与 residual；不换 |
| 去重/IQR/填补要求与红线冲突 | 不做未授权推断；写 uncertainty/partial |
| clean/verify 失败 | `run.py` 先写骨架；`run_all` 写 `partial` 或非零退出码，结果落盘 |
| 表中文本/数值混排 | 保留原文或按规则记动作，不静默改 |

## 8. 本地验证边界

`SUBMISSION.md` 的 A/B 表来自本地合成 revision2 风格案例（含 `00_dictionary.csv`、`data.csv`、workorder、GBK 编码、
混写单位、`1,000`、`-999`、`NA`、重复行、极端值）；**不是平台固定案例，也不是官方分数**。
它只证明 v3 在当前合成场景下能选对表、只做授权规则、输出契约真值与 partial 语义。
