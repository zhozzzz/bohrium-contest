# SUBMISSION｜多步骤科研数据分析 Skill（data-analysis-flow）

## 好任务

**面向的场景**：科研人员交来一批原始表格 + 一句需求（“这份记录里缺失值和重复怎么处理、几组之间有没有差异、结果画什么图、给我一份能放进组会材料的说明”），要求从原始表一路推进到可交回的报告。输入在 `/input`：`case.json`（`questions`/`target`/`queries`/`output_contract` 等）+ csv/tsv/json/sqlite 数据文件。

**典型输入 → 期望产出**：脏表（重复行、`NA`/带空格/带千分位的字符串、整列为空、离群值、类别编码不一致、附带 sqlite 库）→ `report.md`（七节：摘要/数据与字段/清洗/统计/图表/局限/复现）+ `stats.json`（全部数字）+ `clean_rows.csv`（清洗后数据与标记列）+ `rules.json` + `run_log.txt` + `charts/*.svg` + `result.json`。

**不处理**：因果推断、机器学习建模/预测、生存分析/时间序列/贝叶斯；多表自动 join；图片/PDF/Word 解析；不做 p 值的多重比较校正（只报告检验个数与 Bonferroni 阈值）。

**为什么值得做**：现有 Agent 在这条链上常见“结论 + 一张截图、清洗规则说不清、数字对不上、换个同结构数据就跑不动”。本题的价值在于把五段串在同一环境里，且**每段都可复核**：清洗有规则表和前后行列数，统计有 `stats.json`，报告数字与它同源，`check_output.py` 能机器核对。

## 好作品

**入口**：`scripts/run_analysis.py`（默认 `--input /input --out /app/output --work /app/work`，一条命令跑完五段）；`scripts/analysis_kit.py` 是核心库（读表/画像/清洗/统计/SVG 图/报告/result，纯标准库）；`scripts/check_output.py` 自查。

| 组件 | 作用 |
|---|---|
| `run_analysis.py` | 找 `case.json` → 发现数据文件（case 点名优先，再看目录）→ 选主表（行数最多）→ 执行 `queries` → 画像 → 清洗 → 统计 → 图 → 报告 → `result.json`；任何异常都写 partial 产物并 exit 0 |
| `analysis_kit.py` | `read_csv/read_json_table/read_sqlite`、`infer_types/profile`、`clean_table`（R1–R6 留痕）、`analyze`（描述/相关/分组/OLS）、`chart_*`（SVG）、`build_report`、`build_result`（合并 `output_contract`） |
| `check_output.py` | 核对：`result.json` 字段、产物非空、报告七节、**报告数字 = stats 数字**（8 项）、`clean_rows` 行数 = `rows_clean`、图表存在且无 `<image>`/含 `<text>`、`output_contract` 字段齐全；partial 时降级为提示 |

**关键判断规则**：清洗顺序固定（去空白→去重→数值规整→缺失→离群标记），每步写进 `rules.json` 与 `stats.json`；因变量识别顺序 `case.target(s)/dependent/y` → `questions` 里出现的列名 → 与其它数值列平均 |r| 最大的列（>0.05）；相关/分组检验全部进表、结论只取显著项并声明未校正；回归只用数值自变量（质量标记列不进模型），设计矩阵奇异时按 |r| 最大的一对逐步剔除并列进 `dropped_collinear`。

**异常与降级**：无 `case.json` 照常分析；无数据/读不了 → `status=partial` + `uncertainty`；空表（只有表头）→ partial；SQL 失败 → 记入 `queries` 并在报告与 `uncertainty` 写明；t/F/χ² 的 p 值用纯 Python 正则化不完全 Beta/Gamma（无 scipy 依赖），n<3 不给 p。

**调用与复用**：`python scripts/run_analysis.py --input <目录> --out <目录> [--target 列名] [--no-charts]`；同一命令可重跑（无随机数，规则固定）；换同结构数据只换 `--input`。字段与公式细节见 `reference.md`。

## 好效果

**本地合成案例（142 行 × 9 列脏表 + 附带 sqlite，见 `examples/`；本地试跑，不是官方定测结果）**：

| 检查 | 结果 |
|---|---|
| 五段全跑通 | `status=success`，142 行 → 140 行（去 2 条重复）、9 列 → 12 列（丢 1 整列空 `remark`，建 2 个标记列） |
| 清洗留痕 | R1 去空白 4 个单元格；R2 删 2 条重复行（142→140）；R3 数值列转浮点 958 个单元格（含 `1,95.0` 这类字符串）；R5 中位数填补 22 处（`slag` 20、`cement` 1、`strength` 1），`remark` 整列空被丢（9→8 列，再建 `flag_missing_slag`、`flag_outlier_strength` 两列）；R6 标记 3 个离群（`strength`） |
| 统计 | 相关 21 对（最强 `cement~strength` r=0.3995，p=1.006e-06）；分组比较 7 组；OLS：`strength ~ cement+slag+flyash+water+age`，R²=0.244，adj 0.2099，n=140，F=7.156（p=1.256e-06） |
| 图 | 5 张 SVG（直方图、按 region 箱线图、region 条形图、相关热力图、最强相关对散点图），全部含 `<text>`、无 `<image>` |
| 自查 | `check_output.py` → **PASS**（0 问题，数字同源核对 8 项）；`examples/example_check.json` |
| SQL | `mix_counts` ok（7 行）；故意写错的 `bad_query` 失败 → 记入 `queries` 与 `uncertainty`，流程不中断 |

**边界测试（6 个本地用例，全部 exit 0）**：空目录（只有 case.json）→ partial；只有 sqlite → success；只有类别因变量（iris 风味）→ success；空表（只有表头）→ partial；坏 `case.json` → success（继续按数据文件分析）；只有 JSON 表 → success。每个用例都跑 `check_output.py`，partial 记 PARTIAL、其余 PASS。

**局限**：不做多重比较校正（只给 Bonferroni 阈值）；OLS 未做共线性/残差正态/异方差检验；多表不自动 join；纯 Python 的 t/F/χ² p 值与 scipy 可能有 1e-6 级差异。**以上均为本地合成数据自测，没有官方对照实验数据，不报任何官方基准分。**
