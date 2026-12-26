# SUBMISSION｜多步骤科研数据分析 Skill（data-analysis-flow，v4）

## 好任务

**面向的场景**：科研人员交来一批原始表格/数据库 + 一组具体问题（“把两张表按主键连起来看某组分与强度的关系”“三个品种/三类样本间某指标差异是否显著，给出多重比较校正后的结论”“清洗规则对样本量和相关有多大影响”），要求从原始数据一路推进到可交回的报告。输入在 `/input`：`task.md`、`case.json`（`questions` / `target` / `queries` / `output_contract`）、csv/tsv/json/sqlite 数据文件、可能还有数据字典。

**典型输入 → 期望产出**：脏表（重复行、`NA`/带空格/带单位的字符串、整列为空、离群值、整数编码的类别列、附带 sqlite 多表库）→ `report.md`（**第一章「逐题结论与依据」** + 摘要/数据与字段/清洗/统计（含 4.5 假设检查与敏感性）/图表/局限/复现）+ `stats.json`（全部数字）+ `clean_rows.csv` + `rules.json` + `run_log.txt` + `query_results/*.csv`（分析者写的 SQL 结果）+ `charts/*.svg` + `result.json`（含 `answers`、合并 `output_contract`）。

**不处理**：因果推断、机器学习建模/预测、生存分析/时间序列/贝叶斯；多表自动 join（跨表用分析者写的 SQL）；图片/PDF/Word 解析。相关检验只报原始 p（同时给检验个数与 Bonferroni 阈值），分组检验做 **Holm 校正** 并据此下结论。

**为什么值得做**：v1 的通用批处理“问题抄回去、结论拼套话”，对案例具体问题没有增益（首投 62.33）；v2 把分工改成 **脚本算可复核的数字底座 + 你写 SQL 与分析者逐题作答**，报告第一章直接回答案例问题，并把统计假设校验（Holm、方差齐性、缺失填补敏感性）写出来。

## 好作品

**入口**：`scripts/run_analysis.py`（v2 新增 `--target 列1,列2` / `--group-by 列` / `--sql-file` / `--answers`；默认 `--input /input --out /app/output --work /app/work`）；`scripts/analysis_kit.py` 核心库；`scripts/check_output.py` 自查（硬检查）。

| 组件 | 作用 |
|---|---|
| `run_analysis.py` | 找 `case.json` → 发现数据文件 → 选主表 → 执行 `case.json.queries` 与 `--sql-file`/`work/queries.json` 的 SQL（结果写 `query_results/<id>.csv`）→ 画像（整数编码类别列 `class/label/species/类别/分组` 判 categorical，`--group-by` 可强制）→ 清洗 → 统计（Holm、方差齐性、缺失敏感性）→ 图 → 读 `answers.json` → 报告 → 契约文件名复制 → `result.json`；异常写 partial 并 exit 0 |
| `analysis_kit.py` | `infer_types`（整数编码类别）、`clean_table`（R1–R6 留痕）、`analyze`（描述/相关/分组/Holm/OLS）、`holm`、`complete_case_sensitivity`、`run_queries`、`copy_required_files`、`match_field`（列名归一化+中英别名）、`chart_*`、`build_report`（逐题章 + 4.5 节）、`build_result`（answers、契约字段） |
| `check_output.py` | 核对：result 字段、产物非空、报告章节（含「## 逐题结论与依据」与 4.5 节）、报告数字 = stats 数字、`answers` 非空且每条有 `question_id`/`answer`、每题在报告逐题章有 `### QID｜` 条目、契约字段值不得是说明文字、`required_files` 文件存在、`query_results` 文件存在、图表无 `<image>` 含 `<text>`；partial 降级为提示 |

**关键判断规则**：清洗顺序固定（去空白→去重→数值规整→缺失→离群标记）；因变量识别 `case.target(s)` → 题目文字点名（列名归一化 + 中英别名，如 抗压强度↔compressive strength / 花瓣长度↔petal_length）→ 与其它数值列平均 |r| 最大；分组 = `--group-by` / `case.group_by` → 列名含 class/label/species/类别/分组 且为 2–12 个整数编码 → 普通 categorical；分组检验同时给 ANOVA、Holm p、Welch、Kruskal-Wallis 与组间 SD 比；结论只按 Holm 校正后显著项下判断，原始显著但校正后不显著的单独说明。

**异常与降级**：无 `case.json` 照常分析；无数据/读不了 → partial；空表 → partial；SQL 失败 → 记入 `queries` 与 `uncertainty`；`--sql-file` 但无 SQLite → `uncertainty` 说明；p 值纯 Python 实现；n<3 不给 p。

**调用与复用**：见 `SKILL.md` 第 0 节绝对路径命令；换同结构数据只换 `--input`。字段与公式细节见 `reference.md`。

## 好效果

**本地三类“官方 UCI 同构”夹具（全部合成数据，由本地脚本生成、不在包内；`examples/` 是合成示例；本地试跑，不是官方定测）**

| 夹具 | 形态 | v2 硬验收结果 |
|---|---|---|
| Concrete 型（`concrete`） | SQLite 两表 `mix_design`/`strength_test` 按 `mix_id` 连接（1030 行）；另附脏 CSV（3% 缺失 + 1% 重复 + 带单位字符串） | `--sql-file` 三条查询全部 ok：JOIN 1030 行、两组行、计数；`sensitivity` 完整案例 905/1030；契约文件 `analysis_report.md`、`cleaned_data.csv` 真实存在；answers 3/3；`check_output` PASS |
| Iris 型（`iris`） | 150 行，`species` 为 **整数编码 0/1/2** | 自动判 categorical → `group_by=species`，Holm p=1.607e-94；answers 2/2；PASS |
| Wine 型（`wine`） | 177 行，`class=1/2/3` + 7 个理化指标 | `group_by=class`，Holm p=2.766e-69；answers 2/2；PASS |
| 非包目录 cwd | 在 `work/cwd_v2`（不在 Skill 目录）用绝对脚本路径执行 | 三例 base 0.3–0.4 s、带 answers 重跑同样；单例 <1 s（验收线 30 s） |

**合成示例案例（142 行 × 9 列脏表 + 附带 sqlite，`examples/` 已按 v2 刷新）**

| 检查 | 结果 |
|---|---|
| 清洗留痕 | 142 行 → 140 行（去 2 条重复）；9 列 → 12 列（丢 1 整列空 `remark`，建 1 个缺失标记列 + 1 个离群标记列）；R5 中位数填补 22 处（`slag` 20、`cement` 1、`strength` 1）；R6 标记 3 个离群 |
| 统计 | 相关 21 对（最强 `cement~strength` r=0.3995，p=1.006e-06）；分组比较 7 组：`region` × `age` 原始 p=0.021 **Holm p=0.148 → 校正后不显著**（报告明确不作显著结论）；OLS `strength ~ id+cement+slag+flyash+water+age`，R²=0.244，n=140 |
| 敏感性 | 完整案例 n=121 / 原始 142，6 处口径变化写入 `uncertainty`（见报告 4.5 与 `stats.json.sensitivity`） |
| 逐题作答 | `answers` 4/4（含 SQL 题 `mix_counts` 7 行）；报告第一章为逐题结论与依据；`check_output` PASS（数字同源 8 项 + 逐题 4 条） |
| 边界测试（6 用例，全部 rc=0） | 空目录 → partial；只有 sqlite → success；只有类别因变量 → success；空表 → partial；坏 `case.json` → success；只有 JSON 表 → success；带占位 answers 后 `check_output` 全 PASS/PARTIAL（0 问题） |

**v1 → v2 改了什么（首投 62.33 的病因对照）**：① 报告/result 回答案例具体问题（`answers.json` → 报告第一章 + `result.answers` + `summary`）；② `SKILL.md` 改为绝对路径命令（`$SKILL_DIR` 自动定位），删除“改 `/input/case.json`”；③ 整数编码类别列（Wine `class`、Iris `species`）不再当连续数值，分组比较不再丢；④ 新增 `--sql-file` 让分析者写 JOIN SQL 并在库上执行、结果落盘；⑤ 统计严谨性：Holm 校正、方差齐性粗检、缺失填补敏感性对照，删掉“不做多重比较校正/多表不自动 join”的自我放弃表述。

**局限**：OLS 未做共线性/残差正态/异方差正式检验（只在敏感性里做完整案例对照）；不自动 join 多表；纯 Python 的 t/F/χ² p 值与 scipy 可能有 1e-6 级差异。**以上均为本地合成数据自测，没有官方对照实验数据，不报任何官方基准分。**

## v3 修订（按只读诊断，只改三处 + 最小文档同步）

| 改动 | 改前（v2，66.67） | 改后（v3） |
|---|---|---|
| **F1 无表头识别**（`read_csv` + `.data` 后缀 + 列名线索） | UCI 原始无表头快照（Iris `bezdekIris.data`、Wine `wine.data`）首行被当表头吃掉：150→149 / 178→177 行，列名成 `"5.1"`/`"2.38"`，分组与因变量靠猜；`.data` 后缀不被扫描 | `looks_like_header` 判首行（全数值或 ≥70% 数值+低基数类标 → 无表头）并保留首行；默认列名 `col1..colN`、末列类别字符串 `species`、首列整数编码 `class`；同目录 `.names`/README/`data_dictionary.json`/`case.columns` 列数匹配时用真名；`.data` 纳入扫描（`.names`/字典不误当数据）；有表头文件（Concrete）走原路径 |
| **F2 契约字段映射**（`_contract_value` 顺序/覆盖） | `cleaned_table`→`stats.json`（应 clean_rows.csv）；`sql_results`/`query_results`→`stats.json`；`group_comparison`/`correlation_matrix`/`hypothesis_tests`/`visualizations`→`null` | 顺序改为 query/sql → clean → report → chart/visual → stat/group/compar/test/hypoth/correl/regress/ols/descript → 其余；六类字段均指向真实存在文件/列表（不再 null） |
| **F3 内嵌 SQL 查询**（`read_sqlite`） | case 内嵌 `queries` 只留 `rows[:200]` 前 200 行、不落文件、无 `n_rows`（>200 行会报 200） | 与 `--sql-file` 路线对齐：`n_rows` 记真实行数、完整结果写 `query_results/<qid>.csv`、`rows` 预览仍截 200 行；SQL 报错仍写 `error` 不崩 |

**本地合成自测（全部非官方数据、非官方分数）**：Concrete 1030 有表头不变（字段/行数/相关/OLS/分组数值与改前逐项一致）；Iris 无表头 150 行全保留、列名不再出现数字串、`species` 被当分组变量（带模拟 README 列名时用真名）；Wine 无表头 178 行全保留、`class` 判 categorical、OLS 因变量不再是 `"2.38"`；`.data` + 干扰 `.names`/字典可读且不误判；15 键契约探测全部指向真实文件/列表、顶层无说明串；内嵌查询 500 行落盘 500 行、`n_rows=500`、预览 200 行，坏 SQL 记 `error`；带 `answers.json` 的 Concrete 与 SQLite 例 `check_output` PASS；原 6 项边界用例不回归。脚本/测试数据在本地 `diag`，不在包内。

## v4 修订（按 68 分最佳版 v3.3 的三个方向：规则一致性审计、明细进检验、代码与版本交付）

| 能力 | 改前（v3.3，最佳 68） | 改后（v4） |
|---|---|---|
| **显式清洗规则优先 + 声明=执行审计** | `case.json` 写了清洗口径也会被默认 R1–R6 覆盖（默认去重、>40% 丢列、中位数/众数填补、IQR 1.5 只标记）；`rules.json` 只有动作，无规则来源，无「声明 vs 实际」核对 | `case_clean_spec` 读 `cleaning`/`cleaning_rules`/`rules`/顶层 `missing`/`outliers`/`dedup`（白名单：`missing.strategy=listwise/none/median/mean`、`missing.drop_threshold`、`dedup:false`、`outliers.k`/`action=flag|drop`），`clean_table(..., spec)` 按声明执行；`rules.json` 每条规则记 `source`（case/default）+ `params` + `effective_params` + `declared_from_case`；`result.json.selfcheck.rule_consistency` 逐项比对并给 `ok`；未识别键写进 `uncertainty` 不崩、不改默认行为 |
| **SQL 明细可进统计分析（`--analysis-csv`）** | SQL 结果只进 `queries`/`query_results` 供描述引用，不进画像/相关/分组检验/OLS——「组间是否有显著差异」类问题拿不到 p 值 | `run_analysis.py --analysis-csv <行级明细 CSV>`（可给相对 `--out` 的 `query_results/<id>.csv`）：明细表成为主分析表（`rows_raw` 变为明细行数），跑画像、Pearson/Spearman、ANOVA/Welch/Kruskal+Holm、OLS；`result.json.analysis_csv` 记来源；SKILL 第 3 步给出「行级 JOIN SQL → `--analysis-csv` → 用检验数字作答」的可操作步骤 |
| **代码/版本交付与可复跑** | 只写 `evidence.code = scripts/run_analysis.py` 与 sha256；`/app/output` 里没有实际执行的脚本，别人难以复算 | 每次运行把实际执行的 `run_analysis.py`/`analysis_kit.py`/`check_output.py` 快照到 `/app/output/code/`；`result.json.artifacts.code_dir`/`code_files` 指向真实文件，`result.json.reproduce` 给可复跑命令行、Python 版本、依赖声明、脚本 sha256；`check_output.py` 核对 `code_dir` 下两个核心脚本存在 |

**本地合成 A/B（v3.3 备份包 vs v4，同一输入、非官方数据、非官方分数；测试脚本在本地 `diag\v4_tests`，不在包内）**

| 夹具 | v3.3（68 分版） | v4 |
|---|---|---|
| 显式规则例：72 行（12 条完全重复 + 5 行含缺失 + 1 个强离群），`case.json` 写 `"dedup": false` + `"missing":{"strategy":"listwise"}` + `"outliers":{"k":3.0,"action":"flag"}` | `clean_rows` 62 行（默认去重删 12 行、其余中位数填补，**与声明不符**）；`rules.json` 无 `source`、无一致性核对字段 | `clean_rows` **67 行**（72 − 5 行含缺失，重复行保留）；`rules.json` 三条规则 `source=case`；`selfcheck.rule_consistency.ok=true`（3/3 match）；k=3.0 时离群值只标记不删除；`uncertainty` 与报告局限按**实际生效参数**动态生成（listwise 下不再出现「中位数填补」「IQR 1.5」字样，`R5_missing.params` 标 `not_applied_listwise`） |
| SQLite 明细例：DSH 盲测同构 `plant_lab.db`，行级 JOIN 明细 240 行（`salt_level` 3 组） | `groups` **0 条**、`salt_level` 分组检验 0（只有描述性汇总，无 p 值） | `--analysis-csv` 后 `rows_raw=240, cols_raw=6`；`salt_level` 分组 **k=3**、ANOVA **F=1748.75**、**p=1.25e-142**、**Holm p=8.77e-142**；写 `answers.json` 后 `check_output` PASS |
| 代码与版本 | `output` 无 `code/`、`result.json` 无 `reproduce` | `output/code/` 3 个脚本（sha256 与包内一致）；`artifacts.code_dir/code_files` 真实存在；`reproduce` 含命令、Python 3.12.14、依赖、3 个脚本 sha256 |
| 未识别显式规则（`missing.strategy=magic`、`outliers.method=zscore`） | 忽略 | rc=0 不崩；`uncertainty` 写「未识别项（已忽略并用默认参数）」；`rule_consistency.ok=false`、`unrecognized` 列出键 |

回归：Concrete 1030×9、Iris `.data`+`.names` 150 行与分组检验、Wine 178 行、契约 15 键、内嵌 SQL 500 行、DSH 两盲测输入（未作答 `check_output` FAIL / 带 answers PASS）、6 项边界用例全部与 v3.3 一致；新增只改变 `rules.json`/`result.json.selfcheck`/`reproduce`/`code/` 与 `--analysis-csv` 路径，默认清洗行为与原统计口径不变。
