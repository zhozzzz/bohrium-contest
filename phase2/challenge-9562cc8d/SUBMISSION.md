# 科研数据可视化（v2：输入自适应 + 统计标注 + 可回算）· 提交说明

本包只收 UTF-8 文本；`examples/` 是合成示意，不含图片/PDF；本地实测产物在提交包外的 `diag/v2_local_out/`。

## 1. 好任务

**真实问题**：科研数据可视化不是“给数据画一张图”，而是一条从 `/input/case.json` 的问题到可投稿图件的链条：先确认问题与数据口径（无表头、缺失、重复、单位、SQLite 多表），再判断分组/相关/分布与图型，补上统计检验、显著性标注、误差线、n、面板编号与自包含图注，最后按 300 dpi + 矢量格式导出并留下可回算记录。

**为什么值得做**：现有 Agent/工具常犯四类错：① 把无表头 `.data` 的首行当表头吃掉；② 让用户手填 `--x/--y`，遇到多表 SQLite 就只选第一张表；③ 只做 mean±SD，不检验、不画显著性、不出多面板；④ 交单图 + `status=success`，但 `report/answers/契约文件` 缺失。本题只有把“问题→列→统计→图→图注→复核”整条链做实，才既让图正确，也让图能经得起复核。

## 2. 好作品

### 2.1 入口

```bash
python scripts/run_all.py --input /input --out /app/output --work /app/work
# 显式覆盖仍可用：--data --table --x --y --hue --question --case
# 改完 work/chart_plan.json 后复用：... --plan /app/work/chart_plan.json
```

`--input` 自动发现数据、读 `case.json` 的问题与 `query/table`，**不再要求 Agent 猜 `--x/--y`**。`--plan` 让 Agent 可在自动底座上微调后重跑。

### 2.2 结构

| 脚本 | 职责 |
|---|---|
| `input_resolver.py` | 读 case/task、发现数据、解析问题、列名/别名匹配、SQLite query/table 选择 |
| `dataio.py` | CSV/TSV/无表头 `.data`/`.names`/SQLite 读取；**首行保护**；保留 headerless/表清单/选择理由 |
| `data_profile.py` | 数据字典：dtype/缺失/重复/单位/表/query/选表理由；人读 `data_dictionary.md` |
| `chart_advisor.py` | 问题驱动选列/选图；多题生成多面板；分类→bar/barh、相关→scatter、分布→hist；记录 why/not_recommended |
| `stats_core.py` | 无 scipy 统计：Welch t、Mann-Whitney、ANOVA/Welch ANOVA/Kruskal、Holm 两两比较、Pearson/Spearman |
| `panel_logic.py` | 出图与复核共用的 n/mean/SD、检验 p、事后比较、紧凑字母计算 |
| `make_figure.py` | 多面板 A/B；均值±SD、n、显著性括号/字母、CJK 字体、Okabe-Ito、色标 vmin/vmax、300 dpi PNG + 矢量 PDF |
| `figure_check.py` | F1–F12：导出/非空白、标目单位、图注、数值回算、p/相关回算、配色/字号/画布、面板编号、数据 sha |
| `run_all.py` | 串起流水线、写 `answers`/`report.md`/`result.json`、把 `output_contract` 已知键映射真实路径并检查 `required_files` |
| `finalize_result.py` | 兼容旧的分步收尾工具（读取 figure_check/case） |

### 2.3 关键改进

1. **输入自适应**：无表头首行保留（Iris 150 行、Wine 178 行）；`.names`/`case.columns` 解析；SQLite 列出表/行数，按 `case.query` 执行行级 JOIN（或 table/最大表）并在 profile 留痕。
2. **问题驱动/多面板**：`case.questions` 多题 → 每題一个 panel（A/B/C）；单题单图；分类 >8 → barh；相关 → scatter；分布 → hist；保留 `--x/--y` 覆盖。
3. **统计补齐**：2 组 Welch t（小样本 Mann-Whitney）；≥3 组 ANOVA/Welch ANOVA/Kruskal + Holm 两两比较；图上括号/星号（只写星号，p 值在 caption/meta）或紧凑字母；n 标签移入柱内底部避免被括号竖线穿过；caption 写清方法、n、误差线定义（SD）与校正；相关给 Pearson/Spearman。
4. **评分完整性**：面板编号、轴标目+单位、图例、误差线、n、显著性、色标 range、图注、比例尺语义（坐标轴）、300dpi/PDF、CJK 字体真实验证、数据 sha、`figure_check` 回算；标签清洗（Component/重复单位说明）；物理异常留痕；**数值解析剥 `%` 后缀**（85.2%→85.2，不乘 100）与常见缺失占位识别；**保底铁闸**（任何失败都写 partial result/report，不空 output）。
5. **SKILL 松绑但有底线**：`SKILL.md` 要求 Agent **实际看 PNG/PDF**、按题读 `chart_plan`、必要时改计划重跑；不能跑一条命令交差。细节放 `reference.md`。
6. **输出契约**：`result.json` 保留 `output_contract` 原对象，但 `figure/caption/report/cleaned_table/...` 映射为真实路径，不再把“图注”等说明串当路径；`required_files` 逐项检查；新增 `report.md` + `answers` + `clean_rows.csv`（作图列完整案例表）；F13 真实文字 bbox 重叠检测；`profile.json`/`report.md` 记录物理异常（例如 Concrete 强度 11 个负值 min=-7.61，按原值绘图、不删行）。

## 3. 好效果（4 组真实公开数据形态，本地 A/B，非官方分）

旧包 = 原 `submission`（`16 文件 + GITHUB_URL.txt`）；新包 = `candidate_v2`。输入均带 `case.json` 的问题与 `output_contract`；旧包按原 SKILL 需要手填 `--x/--y`（下表旧包为最接近原命令的本地尝试）。

| 案例 | 旧包 | 新包 |
|---|---|---|
| **Concrete 1030 行**（UCI） | `success`，**只 1 张 line**（Age-强度），无显著性、无 `answers`、无 `report.md`；`required_files` 缺 report 仍 success | `success`，**2 panel**：A barh（12 年龄组，ANOVA p=1.62e-74）+ B scatter（Cement r=0.566）；report/answers/契约齐全；figure_check PASS |
| **Iris 150 行，无表头 `.data` + `.names`** | **exit 4**：首行被当表头，只剩 149 行，列名变成 `5.0,3.0,1.5,...`，找不到 `class/petal length` | `success`，保留 **150 行**，列名从 `.names` 解析；A bar（petal length 三物种 ANOVA p=4.64e-124）+ B scatter（sepal r=0.400）；PASS |
| **Wine 178 行，无表头 `.data` + `.names`** | **exit 4**：首行被当表头，只剩 177 行，列名变成 `1,14.23,...` | `success`，保留 **178 行**，A bar（alcohol 三 class ANOVA p=3.32e-36）+ B scatter（flavanoids-proline r=0.494）；PASS |
| **SQLite 2 表**（plants/mix_design+measures/strength_test 形态，行级 JOIN） | `success`，只读最大表 `mix_design`（或单表），**不做 `case.query` JOIN**；1 张 line；缺 report | `success`，读 `case.query` 行级 JOIN 1030 行；A barh（Age-强度 ANOVA p=4.60e-191）+ B scatter（Cement r=0.406）；PASS |

**汇总（本地实测）**：

- 新包 **4/4 案例 `status=success`、`figure_check` PASS**；旧包 2/4 成功（另 2 个 exit 4），且 2 个 success 都缺 `report.md`。
- 新包 **8 个 panel / 4 个组间检验 / 4 个相关**，旧包 **2 个单图 / 0 个显著性**。
- 新包 **8 条 answers / 4 份 report**；旧包 **0 / 0**。
- 无表头案例新包行数 **150/178**，旧包 **149/177**（首行被吃）。
- SQLite 新包执行 **行级 JOIN query**；旧包只选单表。
- 旧包 3 个缺口：headerless、问题驱动多面板、统计标注；新包把这 3 个结构性问题直接补上。所有图片/PDF 在 `diag/v2_local_out/*_new/output/`，旧包日志在 `diag/v2_local_out/logs/`；**本地构造/公开数据形态测试，不是官方三案例分数**。

## 4. 与 170380 / 174408 的关系（本机可核对部分）

- 当前 `submission` mtime 为 2026-12-21 18:02，含 `GITHUB_URL.txt`；提交日志 `submit_github.log` 记录 attempt **174408**（12-21）。
- `work/gh_stage/phase2/challenge-9562cc8d` 是 **16 文件**（无 `GITHUB_URL.txt`）；它与当前 submission 的 **16 个非 GITHUB 文件逐字节相同**，只在 GITHUB_URL 上差一个文件。当前 submission 有 GITHUB_URL，与 12-21 的 174408 对应；`gh_stage` 的 16 文件是 12-19 的 170380 内容的最可能原版（无独立 170380 目录）。`work/` 下未发现别的主体备份。
- 结论：**当前 submission ≈ 170380 的 16 文件代码 + GITHUB_URL.txt（174408）**；两版主体代码一致，不是代码不同导致 72→71 的差异（本机只能核到文件级；无法证明 170380 当时是否另有差别）。

## 5. 限制与边界

- 本地四组为公开数据形态的构造输入（Concrete/Iris/Wine/SQLite），**没有官方三案例和官方白板**，不主张超过任何历史分数。
- 自动检验覆盖 2 组/≥3 组与相关；未实现配对检验、混合模型、生存分析；case 指定非自动方法时通过 `method_hint` 覆盖，但只支持已实现的 Welch/Mann-Whitney/ANOVA/Welch ANOVA/Kruskal。
- 缺 matplotlib 时不出图并如实 partial；缺 CJK 字体只告警，不承诺无乱码（本机 Microsoft YaHei 已实际渲染验证）。
- `.xlsx` 不支持；SQLite 只执行 case 明确给出的 query（不自动猜复杂多表 join）；表/query 不清楚时保留表清单并写 uncertainty。
- `figure_check` 的数值/统计回算基于源表重算，依赖本包统计实现；没有用 scipy 做二次数值比对。
