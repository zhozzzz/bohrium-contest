# 科研数据清洗（规则外置 + 逐格可追 + revision2 安全版）· 提交说明

包内文件（全 UTF-8 文本）：`SKILL.md`、`SUBMISSION.md`、`reference.md`、`GITHUB_URL.txt`、
`scripts/`（`case_rules.py`、`run.py`、`run_all.py`、`clean.py`、`cleanlib.py`、`dataio.py`、`verify_clean.py`）、
`assets/`（`cleaning_rules.md`、`default_rules.json`）、
`examples/`（示例规则、示例质量报告、示例复核、示例 result、对照表、README）。

> 本包是 v2（71.67 档）的候选升级版 v3，尚待 Kimi/用户终审；**不是官方分数**。本地验证均为合成案例。

---

## 1. 好任务

**真实问题**：科研数据进分析前要过一段很脏的路——仪器导出的宽表、缺失写法不一（空格、NA、-999）、同一样品多行、
单位混写、数字被存成文本、日期格式不统一、异常值可能是真高值。更关键的是，数据集往往已经带有一份**数据字典**、
**分指标 unit/QC 规则**和**cleaning workorder**；如果 Skill 不读这些材料，就会用“通用清洗”把错误的表或错误口径洗成一个看似成功的输出。

**revision2 的硬边界**（`task.md` 第 108 行）：
已发表汇总表转录 + 注入存储/编码故障 + 数据字典 + per-metric unit/QC + 显式 workorder；**不推断 population statistics、不 impute missing/invalid source values**。

v3 的目标不是“多写洗表代码”，而是：
1. 先读 case/task/字典/workorder，**选对目标表**；
2. 只执行有来源的规则（去重/单位/QC 必须显式）；
3. 每个改动都有 before/after/action/reason/**rule_source**；
4. result 的契约字段、required_files、must_keep、sources、uncertainty 全部反映真实产物与真实值。

## 2. 好作品

**是什么**：一个 Skill（`SKILL.md`）＋ 7 个脚本，纯标准库（无 pandas/scipy 依赖）。

| 脚本 | 职责 |
|---|---|
| `case_rules.py`（v3 新增） | **Step 0 预检**：读 case/task/字典/workorder；按 materials 角色 → workorder → 字典字段匹配选表；从字典/workorder 起草有来源的 rules；无法判定时写 uncertainty/partial。绝不静默取第一个 CSV。 |
| `run.py` | 一条命令入口：预检 → 写安全骨架 result（status=partial）→ 写 rules.json → clean → verify → run_all；异常时骨架/partial 已落盘。 |
| `clean.py` | 逐格清洗；v3 默认关闭 IQR/自动去重/填补；每个 action 带 `rule_source`；报告/日志自洽。 |
| `cleanlib.py` | 默认规则与单元格解析；v3 默认 `sentinels=[]`、`outlier_iqr_k=null`、`dedup_enabled=false`、`lod_policy=keep`、`date_convert=auto`；默认缺失记号收窄；支持千分位数字文本（存储故障）修复。 |
| `dataio.py` | 读 CSV/TSV/SQLite，编码回退（utf-8-sig → utf-8 → gbk → latin-1），分隔符嗅探。 |
| `verify_clean.py` | 独立复核 V1–V11；V9 只在规则显式启用去重时要求无重复；V11 逐格 before→after 铁闸（有差异必有日志、日志链吻合、rule_source 非空）。 |
| `run_all.py` | clean → verify → 契约真值 result：required_files 校验/非默认名复制、must_keep 结构化、sources、三类 uncertainty、未知契约键 null+notes。 |

**v3 相对 v2 的三组修复**

A. **选对表 + 读规则**：`SKILL.md` 强制 Step 0；`case_rules.py` 实现 materials/workorder/字典字段匹配的优先级；`run.py` 不再用 `find("*.csv")` 取第一个文件。找不到/像字典/行数过少/字段不匹配 → partial + uncertainty。

B. **不做未授权推断 + 单元格保全**：默认 `sentinels=[]`、`dedup_key=[]`、`dedup_enabled=false`、`outlier_iqr_k=null`、`impute_policy=none`、`lod_policy=keep`、`date_convert=auto`；默认 `missing_tokens=["","na","n/a","nan","null","missing"]`、`not_detected_tokens=[]`。IQR/去重/单位/上下限/哨兵只有在 workorder/字典明确给出时才启用；**字典的 `missing_code`/sentinel 只作用于该列**，不污染备注文本列；`<LOD` 默认原样保留，只有显式规则才 `missing`/`half`；日期默认只有同列混格式或显式规则才转 ISO；数值格未命中规则时原样保留（`2.0`/`001`/`12 mg/L` 等不静默改写）。`rules.json`、`dq_report.json`、`cleaning_log`、`row_changes.csv` 都记录 `rule_source`（字典行/workorder/默认值），**所有 action 的 rule_source 非空**。

C. **结果契约真值 + 文档一致**：`run_all.py` 不再把 `output_contract` 的说明串 setdefault 到顶层；契约键映射到真实产物（如 `quality_report` → 复制出的 `quality_report.json`），未知键 `null` + `output_contract_notes`；`required_files` 逐项检查并写 `missing_required_files`；`must_keep` 结构化；`sources` 记录输入/字典/workorder/rules/脚本路径与 sha256；`run.py` 先写 partial 骨架。

**用法**

```bash
python3 scripts/run.py
python3 scripts/run.py --input /input --out /app/output --work /app/work
python3 scripts/run.py --rules /app/work/rules.json   # 已编辑规则时复用
```

退出码：0 success；3 找不到可用数据表/输入缺失；6 partial（结果已落盘）。

## 3. 好效果（本地合成 revision2 风格 A/B，非官方分数）

**同一个合成案例**：`00_dictionary.csv`（字典，字母序第一）+ `data.csv`（GBK 编码，11 行，混写 mg/L 与 μg/L、
`1,000` 千分位、`-999` 哨兵、`NA` 缺失、重复行、极端值 9999）+ `workorder.md`（禁止 IQR/去重/填补、要求按字典换算单位）。
**这是本地合成测试，不是平台固定案例结果，也不是官方分数。**

| 运行 | 选中的表 | 行数 | 动作 | 未授权推断 | 顶层契约 | status |
|---|---|---|---|---|---|---|
| v2 自动 | `00_dictionary.csv`（错表） | 4→4 | set_missing 2 | 未处理 data.csv | `must_keep`/`notes` 是说明串 | success（静默错表） |
| v2 强制 `--data data.csv` | data.csv | 11→10 | unit_unknown 8, convert_date 10, strip 3, set_missing 3, **flag_outlier 2**, **drop_row 1** | 默认 IQR/自动去重 | 说明串仍在顶层 | success |
| v3 自动 | **data.csv** | 11→11 | convert_date 10, strip 3, **convert_unit 2**, set_missing 2；无 flag_outlier/drop_row/impute | 无 | `must_keep` 结构化；契约真值 | success |

v3 只实际换算 2 个带 `μg/L` 的格；已经是目标单位的数值格保留原串（`12.5 mg/L` 等），未被规则命中的数值不 `fmt()` 静默改写；
`clean_check` V11 的 `changed_without_log`/`empty_rule_source_actions`/`log_chain_mismatch` 均为 0。

v3 其它合成验证：

- **契约说明串例**（`id="abc"`；`required_files` 改为 `cleaned_data.csv`/`quality_report.json`/`audit.json`/`result.json`；未知键 `unknown_thing`）：
  `case_id="abc"`；4 个 required_files 全部真实存在、0 missing；三个契约键映射到真实复制文件；顶层无描述串；
  `unknown_thing=null` 且写入 `output_contract_notes`；`case.json` 前后 sha256 不变。
- **显式 dedup/unit 例**（workorder 点名 `样品编号` 去重 + 按字典换算）：12→10 行（全行重复 1、主键重复 1）；
  `drop_row=2`、`convert_unit=2`；无 `flag_outlier`、无填补；`verify_clean PASS`。
- **缺 workorder/字典例**（case 只有 data_table）：不崩；clean 仍产出；`status=partial`、rc=6；uncertainty 写明
  `material_missing`（缺 workorder/字典）；没有把 -999 擅自当哨兵、没有去重/填补。
- **Kimi 单元格保全反例**（5 行：`2.0`/`001`/`007`/`<0.01`/`12 mg/L`、备注 `nd`/`-`/`none`/`-999`；字典只给 `value` 的 `missing_code=-999`；
  `task.md` 含官方原句）：`clean_check PASS`；V11 `changed_cells_checked=2`、`changed_without_log=0`、
  `empty_rule_source_actions=0`、`log_chain_mismatch=0`；cleaned 中 `2.0`/`001`/`007`/`<0.01`/`12 mg/L` 与备注列全部原样，
  `value` 列 `-999`→空、备注列 `-999` 不动；actions=`strip_whitespace 1 + set_missing 1`；
  无 `lod_half`/`flag_outlier`/impute。`status=partial` 只因为这 1 个 `12 mg/L` 未定义单位的 residual（`uncertainty` 已说明）；
  补 `units` 后 `--rules` 复跑即可消除该 residual。
- **显式 LOD 冲突**（workorder 写 `Set <LOD to missing`，task.md 有 revision2 no-impute 原句）：以 workorder 显式条款执行，
  `lod_policy=missing` 且 `uncertainty.cannot_judge` 记录冲突；默认未写 LOD 时 task 红线强制 `keep`，不会默认 `half`。
- **V1–V11**：上述 v3 例均 `verify_clean PASS`；V9 在未授权去重时不再误报，显式去重时仍严格检查；V11 铁闸全部 0 差异漏记/0 空来源。

**限制**：本地案例是合成的，不能替代平台固定案例；官方 case.json 字段名不固定时，`case_rules.py` 的预检可能只能给
partial + uncertainty，需要 Agent 按 `reference.md` 手工补 rules 再跑；本包不声称任何官方提升分数。

（v2 的本地 25 行 dirty_demo 旧记录仍在，作为早期示例；本表为 v3 revision2 风格对照。）
