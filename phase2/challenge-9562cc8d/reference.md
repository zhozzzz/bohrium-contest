# reference.md — 参数、字段、统计与自查细节

## 1. 输入与问题解析

- `--input DIR`：从 `DIR/case.json` 读 `case_id/qa/questions/data_file/table/query/queries/output_contract`；`task.md` 可在无 questions 时解析 Q1/Q2 文本。
- `--case PATH`：显式 case；`--data PATH`、`--table T`、`--x/--y/--hue` 覆盖自动选择；`--question` 只做单题。
- 数据发现：case 的 `data_file/data_files/data/dataset/file/path` 优先；否则取最大 CSV/TSV/TXT/DATA/DB（忽略 case/task/readme）。
- 数值解析：`dataio.to_float` 统一剥尾部 `%`/`％`（`85.2%`→85.2，不乘 100）；`NA/N/A/n/a/null/空/-/—/–` 识别为缺失；千分位逗号剥离。`profile.json` 每列记 `numeric_converted`（成功转数值数）、`percent_values`（带百分号数）、`unconvertible_text`（纯文本按缺失数）、`missing`（含后者）。
- 无表头判定：首行多列数值 → headerless（首行保留为数据）；列名优先 `case.columns/column_names/fields`，其次同 stem 的 `.names`（UCI 编号属性行），最后 `col1..colk`。`profile.json` 记录 `headerless/header_source`。
- SQLite：`profile.json.tables/table_counts/table_columns/table_selection/query`；`case.query`/`case.sql`/`case.queries` 优先，否则 `case.table`/`--table`，否则最大表。支持行级 JOIN SQL（例如 concrete 的 mix_design JOIN strength_test）作为查询结果进入分析。
- 多题：`questions` 每项一个 panel；可显式给 `x/y/hue/chart/method`；否则从问题文本与 `data_dictionary` 的列名/别名匹配。
- 契约映射：`output_contract` 原对象保留；字段名同时识别 `output_contract.fields` 下的键与顶层键（如 `figures`、`report`、`answers`），映射真实路径/list；说明文字不当路径。另给解析后的 `fields` 映射。`required_files` 实存核对。

## 2. 计划（chart_plan.json）关键字段

```json
{
  "case_id": "…", "dataset": "…", "table": null, "query": "…",
  "panels": [{
    "id": "A", "question_id": "Q1", "question": "…",
    "chart": "bar|barh|grouped_bar|line|scatter|hist|heatmap",
    "x": "列名", "y": "列名", "hue": null,
    "x_label": "带单位的轴标目", "y_label": "…",
    "title": "短标题", "method_hint": "auto|welch_t|mann_whitney|anova|welch_anova|kruskal"
  }],
  "width_mm": 180, "height_mm": 65, "dpi": 300, "formats": ["png", "pdf"]
}
```

多面板宽 180 mm（2 个）或 190 mm（3–4 个）；单面板 85 mm；高 60–65 mm。改完计划用 `run_all --plan` 重跑。

## 3. 统计选择（stats_core.py）

- 2 组：n≥3 → Welch t；n<3 → Mann-Whitney U。
- ≥3 组：n≥3 且方差比 ≤4 → one-way ANOVA；方差比 >4 → Welch ANOVA；n<3 或 method_hint=kruskal → Kruskal-Wallis。
- 显著后：两两 Welch t（Kruskal 时 Mann-Whitney）+ Holm-Bonferroni；2–4 组画括号/星号/p，>4 组画紧凑字母（共享字母=Holm 后不显著）。
- 相关：Pearson r + t 双侧 p；Spearman ρ + p；`figure_meta` 保存 n/r/p。
- 图注写方法、误差线 SD、n、校正与面板编号；`figure_check` F10 从源表重算比对。
- 纯 Python 实现（无 scipy 依赖）；p 值走正则化不完全 Beta/Gamma；小样本/常量列会返回 not applicable 并警告。

## 4. 图表完整性

- 误差线 = SD；n 标注；柱状图 y 轴从 0；分类 >8 用 `barh`；禁用 pie/3D；散点标 r/p/n；热图 `vmin/vmax` 与源值 min/max 一致。
- 面板编号 A/B/C；图注独立自包含；中文使用可用 CJK 字体，`figure_meta.missing_cjk_glyphs` 为 true 时告警。
- 导出 300 dpi PNG + 矢量 PDF，`pdf.fonttype=42`；Okabe-Ito；最小字号 7pt；画布宽 70–190 mm。

## 5. 输出文件

| 文件 | 内容 |
|---|---|
| `figure.png/.pdf` | 图件 |
| `figure_caption.txt` | 图注（方法/p/n/SD/面板/数据源） |
| `figure_meta.json` | 每个 panel 的 computed（n/mean/sd 或以 r/p 为主）与 stats（检验/事后/字母）、数据 sha、文件/字体/字号 |
| `figure_check.json` | F1–F12 结果 |
| `report.md` | 逐题结论、图注、方法/异常、自查 |
| `result.json` | case_id/status/artifacts/answers/selfcheck/uncertainty/change_log/data/sources；`output_contract` 原对象保留，已知键映射为真实路径 |
| `clean_rows.csv` | 分析用干净表：保留源表所有列，只保留所有作图列均非缺失的行；`result.data.n_clean_rows` 记录 |
| `profile.json` / `data_dictionary.md` | 行数/列型/缺失/重复/单位/表清单/表选择/query |
| `chart_plan.json` | 自动选图/选列/多面板计划 |

`result.json` 的 `required_files`：逐项检查已知产物；`missing_required_files` 非空会降 `partial`。`--case` 的 `output_contract` 说明串不再被当路径复制到顶层。

## 6. figure_check F1–F12

| code | 检查 |
|---|---|
| F1 | PNG 存在、dpi≥300、非单一空白色；PDF >2KB |
| F2 | 每个 panel 轴标目非空、源列单位在标目中 |
| F3 | 图注含 SD/SEM/CI、n、统计方法/相关、Holm；多面板含 A. |
| F4 | 按源表重算每组 n/mean/sd（或散点 n/r）；与 meta 比对 |
| F5 | Okabe-Ito；前 4 色灰度亮度差 ≥0.03 |
| F6 | 最小字号 ≥7pt |
| F7 | 画布 70–190 mm；dpi≥300 |
| F8 | 禁 pie；>8 类竖柱 warning |
| F9 | 缺 CJK 字体 warning |
| F10 | 从源数据重算 p/统计量/相关/post-hoc，和 meta 比对；bar 面板必须有 p 或未检理由 |
| F11 | 多面板 meta 数量、A/B/C 顺序与图注编号 |
| F12 | 源数据 sha256 与 meta 一致 |
| F13 | 渲染后真实 `Text` bbox 两两重叠（`figure_meta.layout.overlaps`；面板 A/B、轴标目、标题、刻度、n、显著性注释都在检查范围）；有重叠即 FAIL |

## 5.1 保底铁闸（run_all）

- 一进入 `run_all.py` 就写 `result.json` 骨架：`status=partial`、`case_id`、`output_contract` 原对象、已知字段映射、`uncertainty=["运行中，结果未最终生成"]`。
- 发现数据/体检/选图/出图任一步异常、返回码非 0 或没有可用数值 y：捕获后写 `report.md`（失败环节、可用中间产物、下一步建议）并覆盖 `result.json` 为 `status=partial`；不清空已有中间文件；`output_contract` 字段键仍齐全（有真实产物就路径，没有则 null/`figures=[]`，并记 `missing_required_files`）；退出码 6（partial）但文件必须齐。

## 7. 错误与边界

- 缺 matplotlib：不能出图，如实 partial；缺 CJK 字体：warning，建议装 Noto Sans CJK/Microsoft YaHei 或改英文标签（不能静默称无乱码）。
- 缺失值：按可用观测（pairwise complete）绘图并标 n；不静默填补。
- 物理异常：明显的非负物理量（强度/生物量/浓度等）出现负值时，`profile.json.anomalies` 记录数量/min，`report.md` 写明“未删除、按原值绘图”；不静默删行。
- 样本量不足：F10 warning / 图注写原因；不使用“随意编一个 p”。
- SQLite 表/查询不明确：在 `profile.json` 保留全部表；先读题再决定，无法判断就写 uncertainty，不装作已关联。
- 多面板超过 6 个只保留前 6 个并提示；不拼接无关图。
