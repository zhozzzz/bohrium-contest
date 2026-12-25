# reference.md — 字段、模式、兜底与边界

## meta.json 可识别的写法（归一器递归搜索，不挑 schema）

| 信息 | 认的写法（任一） |
|---|---|
| x 轴名 | `xlabel` / `x_label` / `xLabel` / `xtitle` / `x.name` / `横轴` / `x轴` … |
| x 刻度 | `x_ticks` / `xticks` / `x.tick_labels` / `x刻度`（元素可为数字、数字串、`{"value": 0}`） |
| x 尺度 | `x_scale` / `xscale` / `x.type`（含 `log`/`对数` → log，否则 linear） |
| y 轴名 / 刻度 / 尺度 | 同上，`y` 前缀或 `y` 子字典；`y_ticks: []` → 比例轴 |
| 系列 | `series` / `data_series` / `datasets` / `lines` / `curves` / `bars` / `系列`；元素 `{name, color, kind}` 或 `{名字: {...}}` |
| 系列颜色 | `#rrggbb` / `#rgb` / `rgb(r,g,b)` / `[31,119,180]` / `tab:blue` / `blue` / `C0` … |
| 系列类型 | `kind` / `type` / `chart_type` / `类型`：含 `bar`/`stick`/`柱`/`竖棒`/`column` → sticks，否则 line |
| 标题 | `title` / `chart_title` / `标题` |

归一结果写到 `<out>/meta_norm.json`：
```json
{"x": {"label": "…", "scale": "linear", "ticks": [0, 40, 80], "prop": false},
 "y": {"label": "…", "scale": "linear", "ticks": [0.0, 0.2, …, 1.0], "prop": true},
 "series": [{"name": "0.1 C", "color": "#1f77b4", "type": "line"}], "title": "…"}
```

## digitize.py 参数

```
digitize.py <image> <meta.json> <outdir> [--tol 75] [--samples 60] [--cases extra.json] [--input /input] [--out /app/output]
```
- `--tol`：最近色分类的 RGB 欧氏阈值。颜色浅/JPEG 噪声可升到 90–110；两系列颜色接近降到 40–50。
- `--samples`：每条折线最多输出点数（按 x 分箱取中位）。
- 不给位置参数：在 `--input`（默认 `/input`）里递归找 `*.png/jpg/jpeg/bmp/webp/tif`，每张图配同目录 `meta.json`（或同名 json / 唯一的 json），写到 `--out`（默认 `/app/output`）；多张图时只处理第一张（在 `result.json.uncertainty` 注明），可对每张图分别传位置参数。

## calibration.json

| 字段 | 含义 |
|---|---|
| `x.a / x.b / x.scale` | 值 = a·像素 + b（log 尺度下 log10(值) = a·像素 + b；比例轴 a=1/框宽 或 -1/框高） |
| `x.resid` | 拟合最大残差（linear 为数值单位；log 为 log10 单位） |
| `x.mode` | `full`（刻度数相等）/ `subset`（连续子集）/ `proportion`（框边比例）/ `frame_edge`（退回：框边=首尾刻度） |
| `x.direction` | `out`（刻度朝外）/ `in`（朝内）/ `frame` |
| `x.pix / x.vals` | 配对用的像素位置与刻度值 |
| `x.limits / y.limits` | 标定出的框边数值；**SVG 显示域就取它**（有 limits 就直接用、不按数据外扩；无 limits 才退回刻度区间并兜底扩） |
| `x.invert / y.invert` | 该轴方向与常规相反时为 true（v4.4 起方向不符直接排除标定，反向轴按标定失败退回框边并写 uncertainty，故正常路径下为 false） |
| `frame` | 坐标框 left/right/top/bottom；`image_size` |

## 产物与退出码

`data.csv`（表头 `series,x,y`）、`figure.svg`、`calibration.json`、`meta_norm.json`、`report.md`、`verify.json`（`ok/errors`）、`result.json`（`case_id/status/artifacts/series/rows/selfcheck/uncertainty/change_log`）。
**任何情况 exit 0**；`status=partial` 表示有自检项没过或走了兜底。

## 失败兜底

| 情况 | 行为 |
|---|---|
| 参数缺失 / 传了目录 | 自动发现输入（默认 `/input` → `/app/output`） |
| 有图无 meta / meta 坏了 | 写 `data.csv`（表头）、占位 `figure.svg`（标题/轴名/图例文字 + 空坐标轴）、`result.json`（partial） |
| 找不到坐标框 | `guess_frame`（内容外接框）继续，写 `uncertainty` |
| 深色阈值 110 找不到框 | 依次放宽到 150、190（浅色线条/JPEG） |
| 刻度检测失败 | 退回 `frame_edge`（框边=首尾刻度值），写 `uncertainty` |
| 任意异常 | 捕获 → 写 partial 三件套 → 打印摘要 → exit 0 |

## 能力边界（写进 uncertainty）

- 刻度线检测不到时用框边，若图有留白会有系统偏差；
- 多条同色曲线只跟踪 x 跨度最长的一条；被图例/网格/标记点遮断的段：以 x 跨度最大的段作种子，只向轨迹左右两侧由近及远生长（缺口 ≤30% 框宽；与轨迹 x 区间重叠的横向色块跳过），接缝取**中点** `qmid`，轨迹最近 6 列与候选段最近 6 列分别向 `qmid` 线性外推，预测差 ≤5% 框高才接（短而平的色段 ≤2% 框高，用来排除图例色块）；
- 柱子/细棒必须从基线（y=0 附近或框底）起，悬空柱/负值柱/堆叠柱不适用；
- 散点、误差棒、双 y 轴、子图不处理（只取主框）；
- 图例色块若正好盖在同色曲线上，会当成数据段（多轨迹按跨度取胜，一般选的是真曲线）；
- **虚线 / 点线**：各小段能识别，但断口多时外推会把小段接错/接不全（本地 c12：虚线 cov 1.00 但误差大、点线 cov 0.21；`data.csv` 仍结构合法）；**反向坐标轴**（数值向下/向左增大）：方向硬过滤后按标定失败退回框边，数值方向会错（本地 c10 失败，`data.csv` 仍结构合法）；
- 单条 1 px 细线在小图（<500 px 宽）中仍可跟踪；断点超过框宽 30% 会断。

## 本地自测（18 组合成案例，见 SUBMISSION.md）

| 案例 | 内容 | 最大恢复误差（相对量程） |
|---|---|---|
| c1_line | 契约示例折线 2 系列（含标题/轴名/图例） | 0.44%（cov 0.99） |
| c2_log | 对数 y 轴 2 系列 | 0.011 decade（cov 0.99） |
| c3_sticks | 竖棒 2 系列（图例在左上，压着第 1 根柱） | 0.16%（5/5 + 5/5 根） |
| c4_prop | `y_ticks: []` 比例轴 2 系列 | 0.44% / 0.21%（cov 0.99） |
| c5_jpeg | JPEG 质量 55 | 0.46% / 0.36%（cov 0.98 / 0.99） |
| c6_multi | 3 系列 + 网格 + 图例右上压曲线 | 0.59% / 0.44% / 0.39%（cov 0.89 / 0.97 / 0.99） |
| c7_stem | stem 细棒（linewidth 2.5，带 marker） | 1.3%（6/6 + 6/6 根） |
| c8_steep | 电池平台 + 末端陡降 2 系列 | 1.29%（cov 0.99） |
| c9_despine | 只留左/下轴（无上/右框线）2 系列 | 0.77% / 0.37%（cov 0.99） |
| c10_invy | 反向 y 轴（**已知失败**） | — |
| c11_small_thin | 480×360、1 px 细线、无图例 | 0.85% / 0.48%（cov 0.98 / 0.99） |
| c12_dashed | 虚线 + 点线（**已知失败**） | — |
| c13_margin | 框边超出刻度范围（xlim 0–120 / ticks 0–80；ylim 0–3.2 / ticks 0–3） | 0.51% / 0.43%（cov 0.96 / 0.98） |
| c14_black | 单黑曲线、含 0 刻度、xlim/ylim 比刻度宽（标题+图例在绘图区） | 0.29%（cov 0.99） |
| c15_stickprop | 曲线 + sticks 混排、`y_ticks: []` 比例轴、图例在绘图区 | 棒 0.14%（5/5 根）/ 线 0.28%（cov 1.00） |
| c16_gridleg | 3 系列 + 网格 + 图例压在绘图区正中（遮挡 15–25% 框宽） | 0.43% / 0.23% / 0.24%（cov 0.99） |
| c17_jpegmark | JPEG q60 + 圆形/方形标记点 + 非默认坐标框 | 0.70% / 0.30%（cov 1.00） |
| c18_lowres | 低清 400×300 双系列 | 0.59% / 0.35%（cov 0.99） |

**以上为本地合成案例，不是官方评测结果。**
