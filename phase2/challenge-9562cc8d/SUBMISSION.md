# 科研数据可视化（计算依据可复核版）· 提交说明

包内文件（全部 UTF-8 文本）: `SKILL.md`、`SUBMISSION.md`、`scripts/`（6 个脚本 + `dataio.py`）、`assets/`（`chart_rules.md`、`style_budget.json`）、`examples/`（示例 plan、示例 check、示例 result、对照表、README）。

---

## 1. 好任务

**真实问题**：科研数据可视化不是"画张图"，而是一条从原始数据表到可投稿图件的链条：确认口径（缺失、重复、单位）→
判断数据结构 → 选图型与编码 → 标注（单位、误差线定义、n、统计方法）→ 可读性（色盲安全、灰度可辨、字号）→
按目标导出（300 dpi / 矢量 / 栏宽）→ 留下可回算的记录。链条上任何一环出错，图仍然"漂亮"，但结论已经变了。

**为什么值得做**：常见的 AI 出图失败都发生在这条链上：图型与数据结构不匹配（无序分类画饼图、时间序列画并列柱）、
坐标轴无单位、误差线不说 SD 还是 SEM、默认配色在灰度/色觉障碍下分不清、`savefig` 默认 100 dpi、没有图注、
换台机器重跑得到另一张图。把"图上每个元素能不能回到源数据"做成可机器复核的检查，正是这批案例的价值所在。

## 2. 好作品

**是什么**：一个可被 Agent 加载的 Skill（`SKILL.md`）＋ 6 个脚本：`data_profile` → `chart_advisor` → `make_figure` →
`figure_check` → `finalize_result`（另有 `run_all.py` 一条命令跑完与 `dataio.py` 读表工具）。

**怎么用**（一条命令版）：

```bash
python scripts/run_all.py --data /input/data.csv --x <x列> --y <y列> [--hue <分组列>] \
    --question "图想回答的问题" --out /app/output --work /app/work [--table T] [--case /input/case.json]
```

分步版见 `SKILL.md` §2。

**关键设计**

| 环节 | 做法 |
|---|---|
| 数据体检 `data_profile.py` | 读 CSV/TSV/SQLite（自动嗅探分隔符、容忍 BOM）；判列型（numeric / datetime / categorical / text）；缺失数、唯一值、重复行；数值统计（min/max/mean/sd/median）；**从列名解析单位**（`xx(%)`、`xx[mg/L]`、`xx / s`）；输出 `profile.json` + 人读 `data_dictionary.md` |
| 选图 `chart_advisor.py` | 规则表（见 `assets/chart_rules.md`）：分类≤8→`bar`、>8→`barh`（排序）、分类×分类→`grouped_bar`、组合过大→`heatmap`、时间→`line`、数值 x ≤12 唯一值→`line` 否则 `scatter`、单数值→`hist`；同时给 `why` 与 `not_recommended`（pie/堆叠柱/双轴/3D 柱）；定轴标目（带单位）、画布宽（85/120mm）、dpi 300、caption 模板 |
| 出图 `make_figure.py` | 现算每组 `n / mean / sd`；均值柱/点 + SD 误差线（capsize 3）+ 柱上 `n=`；Okabe-Ito 色盲安全配色；8/8/7/7pt 字号阶梯；去上右边框、细网格；CJK 字体自动挑选（Noto/文泉驿/雅黑/黑体…）；300 dpi PNG + 矢量 PDF（`pdf.fonttype=42`）；写 `figure_caption.txt`（含误差线定义、n、统计方法、数据来源）与 `figure_meta.json`（computed、配色、字号、字体、数据 sha256） |
| 复核 `figure_check.py` | F1 导出件（dpi≥300、pdf 存在）；F2 轴标目含单位；F3 图注三要素；F4 **从源数据独立重算 n/mean/sd 与 meta 逐组比对**；F5 配色 ⊆ Okabe-Ito 且前 4 色亮度差≥0.03；F6 最小字号≥7pt；F7 画布 70–190mm；F8 图型规则（禁 pie）；F9 CJK 缺字体告警 |
| 收尾 | `result.json`：`case_id`、`status`、`artifacts`、`selfcheck`（figure_check 结果 + dpi/字号/亮度差）、`uncertainty`、`change_log`，并镜像 `case.json` 的 `output_contract` |

**输入输出**：`/input/case.json` + `task.md` + 数据文件 → `/app/output/` 下 `figure.png`、`figure.pdf`、`figure_caption.txt`、
`figure_meta.json`、`figure_check.json`、`result.json`；`/app/work/` 下 `profile.json`、`data_dictionary.md`、`chart_plan.json`。

**适用**：CSV/TSV/SQLite 数据表 → 单图（分组比较、趋势、关联、分布）；需要单位/误差线/图注/导出规格/复核记录。
**限制**：只做一段式静态图（不做多面板拼图、双轴、地图、信号处理）；统计检验只留口（默认描述性，未做检验要在图注写明）；
表格型 Excel（.xlsx）需先转 CSV；CJK 字体取决于容器已装字体（缺则 F9 告警，可改英文标签）。

## 3. 好效果

**本地试跑（合成示例数据：3 组 × 12 重复，含 2 个缺失；本机无第三方依赖，仅 numpy/matplotlib）**

| 步骤 | 输出 |
|---|---|
| `data_profile` | rows=36 cols=3 dup=2 missing_cols=1；`细胞活力(%)` → numeric、unit=`%`、missing 2 |
| `chart_advisor` | `bar`；x=`处理组` y=`细胞活力(%)`；width 85mm dpi 300；why/not_recommended 已写 |
| `make_figure` | `figure.png`+`figure.pdf`；3 组；cjk_font=Microsoft YaHei，无缺字 |
| `figure_check` | `PASS`：errors 0 / warnings 0；groups_checked 3 / mismatch 0；png dpi 300；min_font 7pt；min luminance gap 0.0361 |
| `result.json` | `status=success` |

**与"默认出图"的逐项对照**（详见 `examples/example_comparison.md`）：默认 `plt.bar` + `savefig` 在 F1（dpi 100、无矢量）、
F2（无单位）、F3（无图注）、F4（无 meta 可回算）、F5（默认 `#1f77b4` 非色盲安全表）上都不通过；本 Skill 9 项全过，
并有 `figure_meta.json` 记录每组 n/mean/sd 与数据 sha256，供他人独立重算。

（说明：上述为本地示例运行，非平台固定案例结果；示例数据为合成数据，已标注。）
