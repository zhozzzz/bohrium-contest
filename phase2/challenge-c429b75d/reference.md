# reference.md — 字段、参数与容差

## meta.json 可接受的写法（normalize_meta.py 递归搜索，不挑 schema）

| 信息 | 常见写法（任一） |
|---|---|
| x 轴名 | `x_label` / `xlabel` / `x_title` / `x.name` / `x轴` / `横轴名称` / `axes.x.label` |
| x 刻度 | `x_ticks` / `xticks` / `x.tick_labels` / `x刻度` / `axes.x.ticks`（元素可为数字、数字串、`{"value": 0}`） |
| x 尺度 | `x_scale` / `xscale` / `x.type`（含 `log`/`对数` → log，其余 linear） |
| y 轴名/刻度/尺度 | 同上，`y_` 前缀或 `y` 子字典 |
| 系列 | `series` / `series_list` / `datasets` / `curves` / `bars` / `数据系列`；元素为 `{"name","color","type"}` 或 `{名字: {...}}` |
| 系列颜色 | `#1f77b4`、`#abc`、`rgb(31,119,180)`、`[31,119,180]`、`tab:blue`、`blue`、`C0`… |
| 系列类型 | `type` / `kind` / `chart_type` / `类型`：含 `bar`/`柱`/`竖棒` → bar，否则 line |
| 标题 | `title` / `chart_title` / `标题`（非轴名时） |

归一结果写在 `<out>/meta_norm.json`：

```json
{"x": {"label": "时间 (min)", "scale": "linear", "ticks": [0, 2, 4, 6, 8, 10]},
 "y": {"label": "信号强度 (a.u.)", "scale": "linear", "ticks": [0, 1, 2, 3, 4, 5, 6, 7, 8]},
 "title": "示例：三组信号随时间变化",
 "series": [{"name": "对照组", "color": "#1f77b4", "type": "line"}]}
```

字段没被认出来时：直接改 `meta.json`（推荐用上表左列的键名），或手改 `meta_norm.json` 后重跑
（`digitize.py` 每次会用 `meta.json` 重写 `meta_norm.json`，手改请改 `meta.json` 或另存后 `--meta` 指向它）。

## digitize.py 参数

```
digitize.py <image> <meta.json> <outdir> [--tol 75] [--samples 60] [--cases case.json]
```
- `--tol`：最近色分类的 RGB 欧氏阈值。线细/半透明可升到 90–110；两系列颜色相近要降到 40–50。
- `--samples`：每条折线输出的点数上限（按 x 分箱取中位）。
- `--cases`：额外 JSON 路径（默认找 image 同目录或 meta 同目录的 `case.json`）。

## calibration.json

| 字段 | 含义 |
|---|---|
| `x.a / x.b / x.scale` | 值 = a·像素 + b（log 尺度下为 log10(值) = a·像素 + b） |
| `x.resid` | 拟合最大残差（linear 为数值单位；log 为 log10 单位） |
| `x.mode` | `full`（刻度数相等全量拟合）/ `subset`（连续子集）/ `frame_edge`（退回：框边=刻度区间） |
| `x.direction` | `out`（刻度朝外）/ `in`（朝内）/ `frame` |
| `x.pix / x.vals` | 配对用的像素位置与刻度值 |
| `frame` | 坐标框 left/right/top/bottom |

## verify_output.py 检查（V1–V10）

V1 `data.csv` 表头 `series,x,y`｜V2 数值合法｜V3 每个系列点数（line ≥2，bar ≥1）｜V4 每系列 x 单调不减｜
V5 点落在刻度范围外（软，warning）｜V6 `<text>` ≥3｜V7 无 `<image>`/base64｜V8 SVG 含系列名｜
V9 line 有 `data-kind="line"`、bar 有 `data-kind="bar"`｜V10 轴名在 SVG 文本里、系列色出现（warning）

## 失败兜底（脚本永远 exit 0）

| 情况 | 脚本行为 |
|---|---|
| 参数缺失/传了目录 | 自动在输入目录（默认 `/input`）找 `*.png/jpg/...` 与配对 `meta.json` |
| 有图无 meta | 写 `data.csv`（表头）、占位 `figure.svg`（轴名/标题/图例文字）、`result.json`（`status=partial`） |
| meta 认不出刻度/系列 | 同上（`uncertainty` 写"找不到 x/y 刻度"等） |
| 找不到坐标框 | 退回内容外接框 `guess_frame`，记 `uncertainty`，继续标定 |
| 任意异常 | 捕获后写 partial 三件套并打印 traceback 摘要，**exit 0** |
| `verify_output` FAIL | 仍写全部产物，`result.json.status=partial`，不抛错 |

## 能力边界（写进 result.json.uncertainty 的情况）

- 刻度检测不到 → `frame_edge` 标定（刻度与框边不一致时会有系统偏差）；
- 曲线被其它系列遮挡/出框 → 跟踪轨迹短，点数少；
- 多条同色曲线 → 只跟踪最长的那条；
- 柱状图柱子悬空（不落基线）、堆叠柱、负值柱 → 会被滤掉或算错，需人工核对 `report.md`；
- 散点、误差棒、双 y 轴、子图 → 不处理（超出题目范围）。
