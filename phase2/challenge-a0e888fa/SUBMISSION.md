# 科研数据清洗（规则外置 + 逐格可追版）· 提交说明

包内文件（全 UTF-8 文本）：`SKILL.md`、`SUBMISSION.md`、`scripts/`（`clean.py`、`cleanlib.py`、`dataio.py`、`verify_clean.py`、`run_all.py`）、
`assets/`（`cleaning_rules.md`、`default_rules.json`）、`examples/`（示例规则、示例质量报告、示例复核、示例 result、对照表、README）。

---

## 1. 好任务

**真实问题**：科研数据进分析前要过一段很脏的路——仪器宽表列名是缩写、缺失有的写空格有的写 -999、同一样品在三张表里出现三次、
单位一处 mg/L 一处 μg/L、异常值可能是真高值也可能是加样失误、质量报告最后一页的数字与清洗后的表对不上。
这些事单看不难，但要求**一次做对、反复做对、别人能核对**。

**为什么值得做**：常见 AI 做法的失误是系统性的——不读数据字典直接给通用脚本；缺失按均值一填了事、把"未检测"与"检测为 0"混为一谈；
去重只删整行完全相同的记录；格式转换丢精度；报告靠自然语言、数字与结果表不一致；失败时覆盖原文件无法回退。
本课题把判断标准定得很清楚：**每个字段的处理是否有规则和依据、清洗后的表能否直接支撑下游统计、整个过程能否按记录复跑并逐字段核对。**

## 2. 好作品

**是什么**：一个 Skill（`SKILL.md`）＋ 5 个脚本，纯标准库（无 pandas/scipy 依赖）：

| 脚本 | 职责 |
|---|---|
| `dataio.py` | 读 CSV/TSV/SQLite；编码回退（utf-8-sig → utf-8 → gbk → latin-1）；分隔符嗅探 |
| `cleanlib.py` | 规则默认值（`DEFAULT_RULES`）＋ 单元格解析：文本归一（去零宽/空白压缩）、`<LOD` 识别、日期多格式解析、`数字+单位` 拆分、分位数 |
| `clean.py` | 逐格清洗 → `cleaned.csv`、`cleaning_log.json`（row/field/before/after/action/reason）、`row_changes.csv`、`dq_report.json`、`dq_report.md`、`manifest.json` |
| `verify_clean.py` | 独立复核 V1–V10（只读原始数据与产出） |
| `run_all.py` | 一条命令串完并写 `result.json` |

**规则（外置 `rules.json`，见 `assets/cleaning_rules.md`）**

| 类别 | 规则 | 动作名 |
|---|---|---|
| 文本归一 | 去零宽字符、trim、压缩内部空白 | `strip_whitespace` |
| 缺失分层 | 空/NA/NaN → `missing_token`；ND/未检出/未检测 → `not_detected`；`<x` → `below_lod`（默认置缺失，`lod_policy=half` 可取 LOD/2）；-999/-9999/9999/-99 → `sentinel`；超 `limits` → `out_of_range` | `set_missing` / `impute_lod_half` |
| 单位 | `units[列] = {target, factors}`：`μ`g/L→mg/L ×0.001、g/L→mg/L ×1000…；已是目标单位不记换算；未知单位记 `unit_unknown` 进 `residual_issues` | `convert_unit` |
| 日期 | `%Y-%m-%d`、`%Y/%m/%d`、`%Y%m%d`（仅日期列名）、`%Y年%m月%d日`… → ISO 8601 | `convert_date` |
| 分类口径 | `lowercase` 列；`categorical_map`（male/M/男 → male） | `lowercase` / `categorical_map` |
| 异常值 | 数值列 n≥8：Tukey 1.5×IQR，只加 `flag_outlier_<列>`（0/1），不删 | `flag_outlier` |
| 去重 | 先全行重复（保留首行）→ 再 `dedup_key` 主键重复（`most_complete` 保留缺失最少行，并列取原行号小） | `drop_row` |

**用法**

```bash
python scripts/run_all.py --data /input/raw.csv --out /app/output --work /app/work \
    [--rules /app/work/rules.json] [--key 样品编号,采样日期] [--case /input/case.json]
```

**产物**：`cleaned.csv`（原列 + `flag_outlier_*`）、`cleaning_log.json`、`row_changes.csv`、`dq_report.json`、`dq_report.md`、
`manifest.json`（输入/规则/脚本 sha256、Python 版本、时间、`randomness: none`）、`clean_check.json`、`result.json`。

**适用**：表格型科研数据的清洗与质量报告。
**不适用**：统计检验/建模、图表美化、数据库治理、实验设计、论文写作；不做自动"猜"单位与上下限（缺规则就记未决，交人工确认）。

## 3. 好效果

**本地试跑（合成脏表 25 行 × 7 列，规则在 `examples/example_rules.json`）**

```
clean: rows_in=25 rows_out=23 removed_exact=1 removed_key=1 actions=87
       conversions={'unit': 1, 'date': 3, 'number_text': 0, 'lod_half': 0}
verify_clean: PASS | errors=0 warnings=0 rows_in=25 rows_out=23 actions=87
run_all: status=success
```

动作分布：`lowercase` 26、`categorical_map` 41、`strip_whitespace` 4、`convert_date` 3、`convert_unit` 1、`set_missing` 9、`flag_outlier` 1、`drop_row` 2。

**同一列的对照（`浓度(mg/L)`）**：清洗后 n=18、mean 11.833、sd 3.787；通用脚本（保留 -999、不可解析填 0）得 mean **−32.184**；
缺失按均值填补得 mean 12.150 但 sd 被压到 3.079（不确定性被抹掉）。

**复核项（`verify_clean.py`，10 项，只从原始数据与产出重算）**：V1 行数核对｜V2 哨兵/缺失码清零｜V3 日志可追（161 格 mismatch 0）｜
V4 报告数字自洽（缺失数/缺失率/异常值数/动作计数/转换计数）｜V5 类型与 flag 列合规｜V6 列结构与顺序｜V7 row_changes 行数一致｜
V8 原文件 sha256 未变且未被覆盖｜V9 去重彻底｜V10 上下限。

**与"默认做法"的逐项对照**见 `examples/example_comparison.md`：题面点名的 8 类典型失误（不读字典、均值填补、ND 当 0、
只删整行重复、格式丢精度、报告数字对不上、覆盖原文件、异常值未判）在本 Skill 中均有对应的规则、动作名与复核项。

（说明：以上为本地合成脏数据的试跑，非平台固定案例结果；合成数据已在 `examples/README.md` 标明。）

## v2：一条命令（零参数）

`SKILL.md` 压成一页，新增 `scripts/run.py`：自动找 `/input` 下的 csv → 用 `assets/default_rules.json` 起草 `/app/work/rules.json`（id 列作去重键；某列出现两种以上质量浓度单位时自动建换算表）→ 调 `clean.py` → `verify_clean.py` → `result.json`；规则文件可改后再跑同一条。原版分步命令与说明保留在 `reference.md`。

本地试跑（`work/dirty_demo.csv`，25 行）：

```
draft_rules: cols=7 dedup_key=['样品编号'] units=['浓度(mg/L)']
  - dedup_key=样品编号
  - units[浓度(mg/L)]: ['mg/L', 'μg/L'] -> mg/L
clean: rows_in=25 rows_out=23 removed_exact=1 removed_key=1 actions=20 conversions={'unit': 1, 'date': 3, 'number_text': 0, 'lod_half': 0}
verify_clean: PASS | errors=0 warnings=0 rows_in=25 rows_out=23 actions=20
run_all: status=success
```
即：不写规则文件、一条命令得到 25→23 行、20 个逐格动作、独立复核 PASS。
