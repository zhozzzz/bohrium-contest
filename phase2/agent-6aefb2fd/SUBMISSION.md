# SUBMISSION｜多步骤科研数据分析 Skill（data-analysis-flow，v2）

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
