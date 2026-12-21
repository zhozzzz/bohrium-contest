---
name: publication-figure-with-provenance
description: 把科研数据表（CSV/TSV/SQLite）做成可发表图件并保留计算依据：数据体检（字段类型/缺失/重复/单位）→ 按数据结构选图型（给推荐理由与不推荐图型）→ 出图（组均值±SD、n 标注、带单位标目、Okabe-Ito 色盲安全配色、300dpi PNG + 矢量 PDF、图注含误差线定义与统计方法）→ 复核（从源数据回算数值一致性、标目单位、图注要素、配色亮度差、最小字号、画布与 dpi）→ result.json。适用于"科研数据可视化 / 统计图与图注 / 发表级导出 / 数据到图的可复核链条"类任务。
---

# 科研数据可视化（计算依据可复核版）

把一份科研数据表做成**一张能直接进报告/投稿的图**，并且**图上的每个元素都能回到源数据和计算**。

一条纪律贯穿全程：**图上的高度、误差线、n、刻度全部来自对源数据的现算，数值写进 `figure_meta.json` 供回算复核；不许手改数字、不许给"建议用柱状图"的文字了事。**

## 0. 适用与不适用

- 适用：数据表 → 单图（或按计划多图）；需要：图型选择、编码与配色、误差线/显著性标注、单位与图例、色盲友好与灰度可辨、300dpi/矢量导出、图注、可复跑。
- 不适用：实验设计、统计方法创新、论文写作、图像后期美化。
- 运行时约定：`/input/case.json`、`/input/task.md` 与 `/input/` 下的数据（csv/tsv/xlsx/db）；工作区 `/app/work`；产物 `/app/output`。

## 1. 硬规则

1. **不造数**：数值全部由 `make_figure.py` 从源数据现算；缺失值按组剔除并在 `profile.json` 里写数量。
2. **图上每个数可回算**：`figure_meta.json` 存每组的 `n / mean / sd` 与数据 sha256；`figure_check.py` 会独立重算比对（不一致即 FAIL）。
3. **标目带单位**：列名里的单位（如 `细胞活力(%)`）要写进轴标目。
4. **误差线要说清是什么**：图注里写明 SD / SEM / CI 与 n。
5. **配色可辨**：只用 Okabe-Ito 色盲安全色；相邻色要有足够灰度亮度差（`figure_check` F5）。
6. **导出合规**：300dpi PNG + 矢量 PDF；画布宽 70–190 mm（单栏 85 mm / 双栏 180 mm）。
7. **不做未要求的推断**：只做描述性统计（mean±SD）时，图注里要写"未做假设检验"；要做检验需按题目要求并写明方法与校正。

## 2. 流程（照着做）

脚本都在本 Skill 的 `scripts/`（运行时通常 `/skills/weekly-skill/scripts/`）。下文 `$SKILL`：

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name data_profile.py
```

### 一条命令版（推荐）

```bash
python $SKILL/scripts/run_all.py --data /input/<data>.csv --x <x列> --y <y列> [--hue <分组列>] \
    --question "图想回答的问题" --out /app/output --work /app/work [--table T] [--case /input/case.json]
```

依次跑：`data_profile.py → chart_advisor.py → make_figure.py → figure_check.py`，写 `result.json`。
任一环节失败会写 `result.json`（partial/failed）并在 `uncertainty` 记原因。

### 分步版（需要按题意调图型/改图注时）

```bash
# 1) 数据体检（类型/缺失/重复/单位）→ profile.json + data_dictionary.md
python $SKILL/scripts/data_profile.py --data /input/<data>.csv --out /app/work
# 2) 选图型 → chart_plan.json（可改 title/width_mm/error/annotate_n 后再出图）
python $SKILL/scripts/chart_advisor.py --profile /app/work/profile.json --x <x列> --y <y列> \
    [--hue <分组列>] --question "..." --out /app/work/chart_plan.json
# 3) 出图 → figure.png(300dpi) / figure.pdf / figure_caption.txt / figure_meta.json
python $SKILL/scripts/make_figure.py --plan /app/work/chart_plan.json --out-dir /app/output --stem figure
# 4) 复核 → figure_check.json（F1–F9）
python $SKILL/scripts/figure_check.py --plan /app/work/chart_plan.json --profile /app/work/profile.json \
    --meta /app/output/figure_meta.json --caption /app/output/figure_caption.txt --out /app/output/figure_check.json
# 5) 合并进 result.json
python $SKILL/scripts/finalize_result.py --result /app/output/result.json --check /app/output/figure_check.json --case /input/case.json
```

## 3. 选图规则（写进 `chart_advisor.py`，也见 `assets/chart_rules.md`）

| 数据结构 | 图型 | 做法 | 不推荐 |
|---|---|---|---|
| 分类 x（≤8 类）+ 数值 y | `bar` | 组均值 + SD 误差线 + 柱上 `n=`；按数据首次出现顺序排 | pie（角度夸大）、3D 柱 |
| 分类 x（>8 类） | `barh` | 横向条形，按均值降序 | 竖向柱（标签重叠）、饼图 |
| 分类 x + 分类 hue（≤8×4） | `grouped_bar` | 并排分组柱，同色系按 hue | 堆叠柱、双轴 |
| 分类 x × hue 过大 | `heatmap` | 组均值热图 + 数值标注 + 色标 | 堆叠柱 |
| 时间 x + 数值 y | `line` | 均值折线 + SD 误差线 | 并列柱、饼图 |
| 数值 x（≤12 唯一值）→ `line`；否则 `scatter` | `scatter` 标 Spearman ρ | 连续 x 不用柱 | 柱状（暗示离散）、面积图 |
| 单个数值 y | `hist` | 直方图（自动分箱）+ n 标注 | 一般不用饼图 |

## 4. 复核项（`figure_check.py`）

| code | 查什么 | 判据 |
|---|---|---|
| F1 | 导出件 | png 存在且 dpi ≥300；pdf 存在且 >2KB（矢量） |
| F2 | 轴标目 | x/y 标目非空；源列有单位时标目必须带单位 |
| F3 | 图注 | 非空；含误差线定义（SD/SEM/CI）、`n =`、统计方法说明 |
| F4 | 数值一致 | 从源数据按 (x,hue) 重算 n/mean/sd，与 `figure_meta.computed` 逐组比对（rel 1e-6） |
| F5 | 配色 | 所有颜色 ∈ Okabe-Ito；前 4 色两两相对亮度差 ≥0.03（灰度可辨） |
| F6 | 字号 | 最小字号 ≥7pt |
| F7 | 画布/分辨率 | 宽 70–190mm；dpi ≥300 |
| F8 | 图型规则 | 禁 pie；类别 >8 仍用竖向 bar 给 warning |
| F9 | 中文字体 | 缺 CJK 字体（matplotlib 无可用中文字体）→ warning，并提示安装/指定字体 |

## 5. 异常处理（写进 `uncertainty` 再继续）

| 情况 | 处置 |
|---|---|
| 列名带单位/括号 | `data_profile` 自动解析 unit（`xx(%)`、`xx[mg/L]`、`xx / s`）；轴标目自动带上 |
| 缺失值（空/NA/NaN） | 按组剔除并在 `profile.json` 记缺失数量；图注注明 n 为可用样本数 |
| 重复记录 | `profile.json` 的 `duplicate_rows` 记录；不静默去重（要不要去重由题目说明，需在 uncertainty 写清） |
| SQLite 多表 | `--table T` 指定；`profile.json` 的 `tables` 列出全部表名 |
| 类别太多（>8） | 自动换 `barh`；>8×4 组合换 `heatmap` |
| 数值列被读成分类型（含 `%`、逗号、单位） | `dataio.to_float` 会剥逗号；读不出来的值当缺失；若整列都读失败 → 在 data_dictionary 里看到 `dtype=text` → 需在 uncertainty 说明并请人工确认 |
| 没有 matplotlib | `pip install matplotlib numpy`；装不上 → 只交 profile + chart_plan + 说明，`status=partial` |
| 没有 CJK 字体（中文变方块） | `figure_check` F9 会 warning；提示装 Noto Sans CJK / 文泉驿，或在 `chart_plan.json` 用英文标签 |
| 缺 PIL | F1 无法核 png dpi → warning，仍交付 |
| 样本量不足（某组 n<3） | 图注写明；不画误差线时在图注说明（`sd=None` 时 `make_figure` 不画误差线） |

## 6. 交付清单

- `figure.png`（≥300dpi）、`figure.pdf`（矢量）
- `figure_caption.txt`（图注：图型/变量/单位/误差线定义/n/统计方法/数据来源）
- `figure_meta.json`（每组 n/mean/sd、配色与字号、数据 sha256、字体）
- `profile.json` / `data_dictionary.md`（数据字典）
- `chart_plan.json`（图型选择理由 + 不推荐图型 + 尺寸/格式）
- `figure_check.json`（F1–F9 复核结果）
- `result.json`（case_id / status / artifacts / selfcheck / uncertainty / change_log）

## 7. 自查清单

- [ ] 图上每个数能在 `figure_meta.json` 里找到并回算一致？
- [ ] 轴标目的单位与列名单位一致？图注含 SD/SEM 定义 + n + 统计方法？
- [ ] 用了 Okabe-Ito 配色且灰度可辨？最小字号 ≥7pt？300dpi + 矢量 PDF？
- [ ] 图型选择有理由、有"不推荐"？
- [ ] `figure_check.json` `ok=true`？`result.json` 有 case_id/status/uncertainty？
