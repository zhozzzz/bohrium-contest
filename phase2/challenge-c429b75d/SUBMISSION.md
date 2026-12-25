# 曲线图片的数据恢复与可编辑重绘 · 提交说明

包内文件（全文本）：`SKILL.md`、`SUBMISSION.md`、`reference.md`、`digitize.py`（包根，单文件自包含）、`example/`（`meta.json`、`data.csv`、`figure.svg`）。

## 1. 好任务

**真实问题**：整理历史研究资料时常常只剩一张 PNG/JPG 曲线图，源数据表和作图文件都找不到；想改坐标轴、配色或字体，没法像原作图文件那样直接编辑。本 Skill 处理的就是这类任务：给一张二维折线图或竖棒图 + 一份 `meta.json`（刻度、轴类型、轴名、系列名称/颜色/图表类型），恢复可辨认的数据表，并重绘成可编辑的 SVG。

**输入**：`<图片>`（PNG/JPG）+ `<meta.json>`（扁平键：`x_ticks`、`y_ticks`、`y_scale`、`xlabel`、`ylabel`、`title`、`series[].{name,color,kind}`；`y_ticks: []` 表示按框高比例底 0 顶 1；`kind` 为 `line`/`sticks`）。
**输出**：`data.csv`（表头 `series,x,y`）、`figure.svg`（原生 `<text>` 文字 + `<polyline>`/`<line>` 真矢量，竖棒为系列色 `<line>`，无 `<image>`），另附 `calibration.json`、`report.md`、`verify.json`、`result.json`。

**不处理**：散点、误差棒、双 y 轴、子图、堆叠/悬空/负值柱。恢复的是"图片上能辨认的曲线数值"，**不等于找回原始测量记录**——SVG 页脚与 `result.json.uncertainty` 都写明。

**为什么值得做**：把"看图读数"从人工估读变成可复核流程：用了哪几个刻度、残差多少（`calibration.json`）、每个系列取了多少点（`report.md`）、SVG 是否真矢量（自检），都能对账。

## 2. 好作品

**入口（平台/评测器调用方式）**

```bash
python digitize.py <图片> <meta.json> <输出目录>
python digitize.py                      # 自动找 /input → 写 /app/output
```

`digitize.py` 是**包根的单文件**（约 1.1k 行，自包含，不 import 本地模块），只依赖 `numpy` + `Pillow`。

| 阶段 | 做法 |
|---|---|
| 归一 meta | 递归找 `x_ticks`/`y_ticks`/`y_scale`/`xlabel`/`ylabel`/`title`/`series`（容忍嵌套字典、中文键、`tab:blue`/`rgb()`/`#rgb` 颜色、`kind=sticks/bar/柱`）；`y_ticks: []` → 比例轴（框底 0、框顶 1） |
| 找坐标框 | 逐行/逐列找 ≥35% 图幅的暗线（允许 2px 断裂）；阈值 110 找不到时依次放宽到 150、190；再不行用内容外接框 `guess_frame` |
| 标定 | 紧贴轴伸出的暗突刺 → 按突刺长度只留主刻度（自动滤掉 log 次刻度、柱子、脊线）→ 与 meta 刻度值配对：等数全量拟合 / 少则连续子集匹配（窗口外刻度按拟合外推到框边的距离消歧）/ **方向不符直接排除**（x 必须向右增值、y 必须向上增值；反向轴按标定失败退回框边并写 uncertainty）/ 线性最小二乘、log 对 log10 拟合 / 都不行退回框边 |
| 分系列 | 按系列色做最近色分类（`--tol` 默认 75） |
| 折线 | 同色**连通域** → 取 x 跨度最大的段作种子 → 按"x 相邻（≤30% 框宽）+ 接缝 y 差 ≤10% 框高"接上其它段（先滤掉又短又平的图例色段）→ 分箱重采样 60 点 |
| 竖棒/细棒 | 逐列取**与基线相连**的那段像素（被曲线/标记点横穿时同列两段先按 ≤2% 框高并回去）→ 按列分组 → 只留落到基线的柱 → 柱顶取"真正落基线列"的中位（marker 不拉偏）；悬空图例色块不会被并进柱 |
| 重绘 SVG | 显示域 = **坐标框边对应的数值**（`limits`；覆盖原图数据范围；数据超出框边才兜底扩 ≤35%）；标题/刻度/轴名/图例都是 `<text>`（刻度文字整数原样/小数去尾零，数值等价即可，逐值对应含 0；比例轴不写刻度数字）；折线 `<g data-series data-kind="line"><polyline>`、竖棒 `<g data-series data-kind="bar">` 内**带系列色 `stroke` 的 `<line>`**（校验器只统计带系列色 stroke 的 `<line>`/`<path>`/`<polyline>`，不认 `<rect>` 填充）；同色图例线段；无 `<image>`/base64 |
| 自检 | `<text>` ≥3、无位图、每系列点数、系列名/颜色/轴名出现在 SVG；FAIL → `status=partial` |

**异常处理**（全部 exit 0，写占位产物）：无参数/目录 → 自动发现；无 meta/坏 meta → 写表头 + 占位 SVG + partial；无坐标框 → 外接框；标定失败 → 框边；任何异常 → partial 三件套。

## 3. 好效果

**本地自测（18 组合成案例；按扁平 meta 契约用 matplotlib 出图，自写 truth；不是官方评测结果）**

| 案例 | 内容 | 最大恢复误差（相对量程） | 自检 |
|---|---|---|---|
| c1_line | 契约示例：2 条折线 + 标题/轴名/图例 | 0.44%（两条各 60 点） | PASS |
| c2_log | 对数 y 轴 2 条折线 | 0.010 decade（≈2.3%） | PASS |
| c3_sticks | 竖棒 2 系列，图例在左上压着第 1 根柱 | 0.20%（10 根柱） | PASS |
| c4_prop | `y_ticks: []` 比例轴 2 条折线 | 0.44% / 0.21% | PASS |
| c5_jpeg | JPEG 质量 55 低清 | 0.62%（两条各 60 点） | PASS |
| c6_multi | 3 序列 + 网格线 + 图例右上压曲线 | 0.44%（3 条各 60 点） | PASS |
| c7_stem | stem 细棒（lw 2.5 + marker，图例左上） | 1.3%（12 根棒） | PASS |
| c8_steep | 电池平台 + 末端陡降 2 系列 | 1.29% | PASS |
| c9_despine | 只留左/下轴（无上/右框线） | 0.77% | PASS |
| c11_small_thin | 480×360、1 px 细线、无图例 | 0.52% | PASS |
| c13_margin | 框边超出刻度范围（xlim 0–120 / ticks 0–80） | 0.51% | PASS |
| c14_black | 单黑曲线、含 0 刻度、非默认范围（标题+图例在绘图区） | 0.29% | PASS |
| c15_stickprop | 曲线 + sticks 混排、`y_ticks: []` 比例轴、图例在绘图区 | 棒 0.10% / 线 0.28% | PASS |
| c16_gridleg | 3 系列 + 网格 + 图例压在绘图区正中（遮挡 15–25% 框宽） | 0.43%（3 条各 60 点） | PASS |
| c17_jpegmark | JPEG q60 + 标记点 + 非默认坐标框 | 0.53% | PASS |
| c18_lowres | 低清 400×300 双系列 | 0.59% | PASS |
| c10_invy / c12_dashed | 反向 y 轴 / 虚线+点线 | **已知失败**（见 `reference.md` 边界） | — |

`example/` 里放的是 c1 的真实产物（`meta.json`、`data.csv` 120 行、`figure.svg`），可直接检查 SVG 的 `<text>`/`<polyline>` 结构。

**v4.3 版本依据（#243 官方回归诊断 → 代码修正）**：① 竖棒由 `<rect fill>` 改系列色 `<line stroke>`；② 恢复标定方向硬过滤（修 1/6 例曲线上下颠倒）；③ 折线由“纯连通域 + 短平过滤”改为“连通域 + 接缝斜率外推续接”（容差 5% 框高，短平色段 2%），接回被遮挡/截断的小段；④ 显示域改回坐标框边数值（`limits`），保留 `y_ticks: []` 不写刻度数字。

**局限**：多条同色曲线只跟踪最长一条；图例遮挡超过 30% 框宽会断；虚线/点线断口多时只接上一段；反向坐标轴与均匀刻度几何上不可区分；悬空/堆叠/负值柱不适用；散点、误差棒、双 y 轴、子图不处理；刻度线检测失败时退回框边会有偏差（会写 `uncertainty`）。**没有做过官方评测的对照实验，不报任何基准分数。**
