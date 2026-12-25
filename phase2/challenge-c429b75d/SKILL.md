---
name: curve-digitizer
description: 曲线图片（折线图/竖棒图，PNG/JPG）→ data.csv（series,x,y）+ 可编辑 figure.svg（原生 <text> 与矢量图元，无位图）。单文件入口 digitize.py <图片> <meta.json> <输出目录>，按 meta 的 x_ticks/y_ticks/y_scale（linear|log；y_ticks 为空时按框高比例底 0 顶 1）/xlabel/ylabel/title/series[].kind(line|sticks)/color 做像素↔数值标定、按颜色分系列取数并重绘。任何异常都写出占位产物并 exit 0。
---

# 曲线图片 → 数据表 + 可编辑 SVG

## 入口（平台/评测器直接调用）

```bash
python digitize.py <图片> <meta.json> <输出目录>
# 省略参数也可以：自动找 /input 下的图片与 meta.json，写到 /app/output
python digitize.py
python digitize.py <输入目录> <输出目录>
```

`digitize.py` 是**包根的单文件**（自包含，不 import 本地模块）；依赖 Python 3 + `numpy` + `Pillow`（读图和像素运算）。
写进 `<输出目录>`：`data.csv`（表头 `series,x,y`）、`figure.svg`、以及 `calibration.json`、`report.md`、`verify.json`、`result.json`。

## meta.json 契约（扁平键）

```json
{"x_ticks": [0, 40, 80, 120, 160], "y_ticks": [2.5, 3.0, 3.5, 4.0], "y_scale": "linear",
 "xlabel": "Specific capacity (mAh g⁻¹)", "ylabel": "Voltage (V)", "title": "可选",
 "series": [{"name": "0.1 C", "color": "#1f77b4", "kind": "line"},
            {"name": "1 C", "color": "#ff7f0e", "kind": "line"}]}
```

| 键 | 语义 |
|---|---|
| `x_ticks` / `y_ticks` | 刻度值数组（对应图上画的刻度线） |
| `y_ticks: []` | **按坐标框高度比例**：底 = 0、顶 = 1（脚本自动这样标定；x 同理） |
| `y_scale` | `linear` 或 `log`（`x_scale` 也可） |
| `xlabel` / `ylabel` | 轴名（写进 SVG 的 `<text>`） |
| `title` | 可选 |
| `series[].kind` | `line`（折线）或 `sticks`（竖棒/细柱，从基线量到柱顶） |
| `series[].color` | `#rrggbb`（也认 `#rgb`、`rgb()`、`tab:blue`、`blue`、`C0` 等） |

不挑 schema：`x_label`/`xticks`/`x.labels`/中文键（`横轴`/`刻度`/`系列`/`颜色` …）也能认（见 `reference.md`）。

## 流程

1. **归一 meta** → `meta_norm.json`；`y_ticks` 为空 → 标为比例轴。
2. **找坐标框**：最长的暗线（竖线 → 左/右，横线 → 上/下）；找不到时退回内容外接框。
3. **标定**：沿轴找主刻度突刺（按长度只留主刻度，滤掉对数次刻度/柱/脊线），与 meta 刻度值配对（等数全量；少则连续子集并外推框边消歧；**方向不符直接排除**——x 必须向右增、y 必须向上增，反向轴按标定失败退回框边并在 `uncertainty` 说明），线性最小二乘，log 轴对 log10 拟合；比例轴直接用框边；都不行退回「框边=刻度区间」并写 `uncertainty`。
4. **分系列取数**：按系列色最近色分类（`--tol` 默认 75）。
    - `line`：同色**连通域** → 取 x 跨度最大的段作种子 → 只向轨迹左右两侧**由近及远**生长（缺口 ≤30% 框宽，图例压在绘图区里也能跨；与轨迹 x 区间重叠的横向色块跳过，多为图例）→ 接缝取中点 `qmid`，用轨迹最近 6 列与候选段最近 6 列分别向 `qmid` 线性外推，两侧预测差 ≤5% 框高才接（短平色段 ≤2% 框高，挡图例色块）→ 分箱重采样（`--samples` 默认 60）。
   - `sticks`：逐列取**与基线相连**的一段像素（柱子被曲线横穿时同列两段会先并回去；柱子上方悬空的图例色块不会被并进来）→ 按列分组 → **只留落到基线的柱** → 取柱顶。
5. **重绘 SVG**：显示域 = **坐标框边对应的数值**（`limits`；有 `limits` 就直接用，**不按数据外扩**，避免整图平移缩放；无 `limits` 才退回刻度区间并兜底扩）；`<text>`（标题/刻度/轴名/图例；刻度文字整数原样、小数去尾零，数值等价即可，有原文 token 时用原文；比例轴不写刻度数字）、`<polyline>`（折线）、**带系列色 `stroke` 的 `<line>`（竖棒；校验器只统计带系列色 stroke 的 `<line>`/`<path>`/`<polyline>`，不认 `<rect>` 填充）**、同色 `<line>` 图例；**不含 `<image>`/base64**。
6. **自检**：`<text>` 数、无位图、每系列点数、系列名/颜色/轴名在 SVG；FAIL 时 `result.json.status = partial`。

## 规则

1. 数值是**图片估读**：SVG 页脚和 `result.json.uncertainty` 都写明，不是原始测量记录。
2. 刻度值、轴名、系列名、颜色**逐字取 meta** 的。
3. SVG 用原生 `<text>` + 矢量图元，不嵌位图。
4. 任何情况都写出 `data.csv`（至少表头）与 `figure.svg`（至少轴名/图例文字），**exit 0**。
5. 调参就重跑同一条命令（`--tol` 90–110 用于颜色浅/JPEG 噪声；`--samples` 改输出点数）。

## 示例与细节

`example/`（一组合成折线图的 `meta.json`、`data.csv`、`figure.svg`）｜`reference.md`（字段别名、标定模式、兜底、边界）｜`SUBMISSION.md`（设计与本地验证数据）
