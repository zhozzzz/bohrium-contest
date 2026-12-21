---
name: auditable-data-cleaning
description: 按外置规则清洗科研数据表并留下可复核的记录：读表（CSV/TSV/SQLite，编码回退）→ 逐格规则（缺失码/未检测/低于检出限/哨兵值、单位换算+映射表、日期转 ISO、物理上下限、大小写与分类映射、四舍五入）→ 异常值只标记不删除（Tukey 1.5×IQR）→ 去重（全行重复 + 主键近似重复，保留最完整行并说明）→ cleaned.csv + cleaning_log.json + row_changes.csv + dq_report.json/md + manifest.json → 独立复核（行数核对、哨兵清零、日志可追、报告数字自洽、类型/列结构、原文件未改、去重彻底、上下限）→ result.json。适用于"科研数据清洗与处理 / 数据质量报告 / 字段级规则与可复现流水线"类任务。
---

# 科研数据清洗（规则外置 + 逐格可追版）

把一张脏表变成**能直接进下游统计**的干净表，同时做到：**每个被改动的格子都能查到 before/after/action/reason；报告里的每个数字都能从 cleaned.csv 与日志重算出来。**

三条纪律：**不覆盖原文件；不静默改数（每格变动都记账）；规则不写死在代码里（外置 rules.json，可审阅、可复跑）。**

## 0. 适用与不适用

- 适用：CSV/TSV/SQLite 表格的清洗——缺失/未检测/低于检出限/哨兵值、单位与日期格式、上下限、大小写与分类口径、异常值标记、重复记录、字段级质量报告、可复跑清单。
- 不适用：统计检验与建模（用另一个 Skill）、图表美化、数据库运维与权限治理、实验设计、论文写作。
- 运行时：`/input/case.json`、`/input/task.md`、`/input/` 下待清洗数据；工作 `/app/work`；产物 `/app/output`。

## 1. 硬规则

1. **规则外置**：所有判据在 `rules.json`（缺失码、未检测码、哨兵值、`<LOD` 策略、单位映射、上下限、大小写/分类映射、去重键、保留策略、IQR 系数、小数位），脚本不含硬编码数据特例。
2. **逐格留痕**：每个动作写 `{row, field, before, after, action, reason}`（`cleaning_log.json` / `row_changes.csv`）。
3. **不覆盖原文件**：`cleaned.csv` 单独输出；`manifest.json` 记输入 sha256、规则 sha256、脚本 sha256、时间、Python 版本。
4. **不静默删**：全行重复与主键重复分别计数并写"删了哪一行、保留哪一行、为什么"（`most_complete`：缺失最少优先，并列取原行号最小）。
5. **异常值只标记不删除**：Tukey 1.5×IQR，写进 `flag_outlier_<列>` 与异常值上下界；是否剔除由分析者决定。
6. **缺失分层**：录入缺失 / 未检测（ND）/ 低于检出限（`<x`）/ 哨兵（-999 等）/ 越界（超上下限）各记原因，不混为 0。
7. **报告数字自洽**：`dq_report.json` 的数字由脚本同一份计算写出；`verify_clean.py` 从 cleaned.csv 与日志重算比对。
8. **无法判定就要说**：未识别单位写入 `residual_issues` 与 `uncertainty`，不擅自换算。

## 2. 流程

脚本在 `$SKILL/scripts/`（运行时通常 `/skills/weekly-skill/scripts/`）：

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name clean.py
```

### 一条命令版（推荐）

```bash
python $SKILL/scripts/run_all.py --data /input/raw.csv --out /app/output --work /app/work \
    [--rules /app/work/rules.json] [--key 样品编号,采样日期] [--case /input/case.json]
```

依次：`clean.py`（清洗 + 日志 + 报告 + manifest）→ `verify_clean.py`（独立复核）→ 整理到 out → `result.json`。

### 分步版（要看中间结果或改规则）

```bash
python $SKILL/scripts/clean.py --data /input/raw.csv --out /app/work --rules /app/work/rules.json
python $SKILL/scripts/verify_clean.py --data /input/raw.csv --out /app/work --outfile /app/work/clean_check.json
```

**没给 rules.json 时**用内置默认值（缺失码/未检测码/哨兵/`<LOD` 记缺失），并在 `dq_report.md` §5 提示"请确认上下限与去重键"。可先看 `assets/default_rules.json` 的字段含义再写自己的规则。

## 3. 处理规则（摘要，详见 `assets/cleaning_rules.md`）

| 类别 | 规则 | 输出 |
|---|---|---|
| 文本归一 | 去零宽字符、去首尾空白、压缩内部空白 | `strip_whitespace` 动作 |
| 缺失分层 | 空/NA/NaN… → `missing_token`；ND/未检出/未检测 → `not_detected`；`<x` → `below_lod`；-999/-9999/9999/-99 → `sentinel`；越限 → `out_of_range` | 置空 + `set_missing` 及 reason |
| `<LOD` 策略 | 默认 `missing`；`lod_policy="half"` 时取 LOD/2 并记 `impute_lod_half` | 可切换 |
| 数值与单位 | 解析 `数字 单位`；按 `units[列].factors` 换算到 target 并记 `convert_unit`；未知单位记 `unit_unknown` 进 `residual_issues` | 换算记录 |
| 日期 | 多种格式（`%Y-%m-%d`、`%Y/%m/%d`、`%Y%m%d`、`%Y年%m月%d日`、`%d-%m-%Y`…）→ ISO 8601，记 `convert_date`；8 位数字只在列名像日期时才当日期 | 标准化 |
| 上下限 | `limits[列] = [lo, hi]`（可为 null）；越界置缺失记 `out_of_range` | 物理合理性 |
| 分类口径 | `lowercase` 列、`categorical_map`（如 male/M/男 → male） | `lowercase` / `categorical_map` |
| 异常值 | 数值列（n≥8）Tukey 1.5×IQR；只加 `flag_outlier_<列>`（0/1），不删 | 标记列 |
| 去重 | 先删全行重复（保留首行）；再按 `dedup_key` 删主键重复（`most_complete` 保留缺失最少行） | `drop_row` 动作 + 组清单 |

## 4. 复核（`verify_clean.py`，只读原始数据与产出）

| code | 查什么 | 判据 |
|---|---|---|
| V1 | 行数核对 | 输入 − 全行重复 − 主键重复 == cleaned.csv 行数 == 报告 rows.out |
| V2 | 哨兵/缺失码清零 | cleaned 里不出现哨兵值、缺失 token、未检测 token、`<x` 文本 |
| V3 | 日志可追 | 把日志的 `after` 按序落到保留行，与 cleaned.csv 逐格相等 |
| V4 | 报告数字自洽 | 字段缺失数/缺失率、异常值数（flag 求和）、动作计数、转换计数 重算后与 dq_report 一致 |
| V5 | 类型合规 | 数值列全可转 float 或空；flag 列只能 0/1 |
| V6 | 列结构 | cleaned 列 == 原列（同序）+ flag 列 |
| V7 | 行变动表一致 | row_changes.csv 行数 == actions_total |
| V8 | 原文件未改 | 输入 sha256 == manifest.input_sha256；cleaned 不覆盖输入 |
| V9 | 去重彻底 | cleaned 里无全行重复、无主键重复 |
| V10 | 上下限 | 规则 limits 内列，cleaned 数值不越界 |

## 5. 异常处理（写进 `uncertainty` 再继续）

| 情况 | 处置 |
|---|---|
| 编码不是 UTF-8（GBK/GB18030） | `dataio.read_text` 依次试 utf-8-sig → utf-8 → gbk → latin-1，并在 `dq_report.input.encoding` 写明 |
| 分隔符是 `;`/tab/`\|` | `dataio` 嗅探；仍不对就手动另存为 CSV 再跑 |
| 日期被当数字（如 `2026/3/2` 被拆成 2026 与 `/3/2`） | 先判日期再判数值（`clean.py` 已按此顺序）；8 位数字仅日期列名才当日期 |
| 单位不在映射表 | 不换算，保留数值，记 `unit_unknown` → `residual_issues` + `uncertainty` |
| 上下限未知 | 不填 `limits`（默认不判越界），在 `uncertainty` 提示"需人工确认物理上下限" |
| 去重键缺失/不唯一 | `--key` 与 `rules.dedup_key` 二选一；键列不在表中会给 `WARN unknown dedup key columns` 并忽略 |
| 小样本（n<8） | 不做 IQR 异常值标记（`flag_outlier_` 列不出现） |
| 某列 IQR=0（大量同值） | 跳过该列异常值标记，避免误标 |
| 表太大（>10 万行） | 逐格日志会较大；可先在 `rules` 里不加 `lowercase` 等非必要动作 |
| SQLite 多表 | `dataio.load_table(path, table)`；清洗入口默认取第一张表，需多表时先导出 CSV |

## 6. 交付清单

`cleaned.csv`（原列 + `flag_outlier_*`）、`cleaning_log.json`、`row_changes.csv`、`dq_report.json`、`dq_report.md`、
`manifest.json`、`clean_check.json`、`result.json`（case_id / status / artifacts / rows / action_counts / selfcheck / uncertainty / change_log）。

## 7. 自查清单

- [ ] 每个被改的格子都有 before/after/action/reason？原文件 sha256 没变？
- [ ] 缺失分原因了吗（录入缺失 / 未检测 / `<LOD` / 哨兵 / 越界）？没有把 ND 当 0？
- [ ] 重复删了哪行、留了哪行、为什么，写得出来吗？
- [ ] 异常值是"标记"而不是"悄悄删掉"？
- [ ] 报告里的数字与 cleaned.csv 对得上（`clean_check.json` `ok=true`）？
- [ ] 规则都在 rules.json 里、没有针对某份数据的硬编码特例？
