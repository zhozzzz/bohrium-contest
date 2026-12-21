---
name: curve-image-digitizer
description: 从 PNG/JPG 曲线图 + meta.json（刻度、轴类型、轴名、系列颜色/类型）恢复数据并重绘可编辑 SVG。一条命令 digitize.py <图片> <meta.json> <输出目录> → data.csv（series,x,y）+ figure.svg（<text> 文字、<polyline>/<rect> 真矢量）+ calibration.json + report.md + verify.json + result.json。支持线性/对数 y 轴、折线与竖棒、刻度线少于 meta 刻度时的连续子集匹配。
---

# 曲线图片 → 数据 + 可编辑 SVG

## 调用（平台固定方式）

```bash
python scripts/digitize.py <图片> <meta.json> <输出目录>
# 例：python scripts/digitize.py /input/curve.png /input/meta.json /app/output
```

**记不清输入文件名时直接不传参数**——脚本会自动在 `/input` 里找 `*.png/jpg/...` 与配对的 `meta.json`，写到 `/app/output`：

```bash
python scripts/digitize.py                 # 自动：/input → /app/output
python scripts/digitize.py /input /app/output   # 也可传：输入目录 输出目录
```

> 若在 `/app` 下运行，脚本路径写成 Skill 安装后的绝对路径（Skill 根目录 = 本 `SKILL.md` 所在目录），如 `python /skills/weekly-skill/scripts/digitize.py …`。
> **不要自己手写 CSV/SVG**：脚本失败也会写出 `data.csv`（可能只有表头）、占位 `figure.svg` 与 `status=partial` 的 `result.json` 并 **exit 0**；`/input` 有多张图时，对每张图分别跑一遍（`digitize.py <图片> <meta> /app/output/<名字>`）。

产物（`<输出目录>`）：`data.csv`（表头 `series,x,y`）、`figure.svg`、`calibration.json`、`meta_norm.json`、`report.md`、`verify.json`、`result.json`。
`verify.json` 的 `ok=true`（`digitize.py` 末尾会打印 `verify_output: PASS`）才算过；`verify FAIL` 时 `result.json.status` 是 `partial`，`uncertainty` 里写了原因。

## 流程（全自动）

1. **归一 meta**：`normalize_meta.py` 把 `meta.json`（+ 同目录 `case.json`）归一成 `meta_norm.json` —— `x/y` 的 `label / scale(linear|log) / ticks`，`series` 的 `name / color / type(line|bar)`。
   **先打开 `/app/output/meta_norm.json` 看一眼**：`ticks` 空或颜色空说明字段名没认出来，把 meta 里改成 `x_ticks`/`y_ticks`/`series:[{name,color,type}]` 再跑同一条命令。
2. **找坐标框**：最长的暗线（竖线 → 左/右，横线 → 上/下）。
3. **找主刻度并标定**：紧贴轴伸出的暗突刺，按突刺长度只保留主刻度（自动滤掉对数轴次刻度、柱子、脊线本身）。
   与 meta 刻度值配对：个数相等 → 全量拟合；少 → 连续子集匹配（用"窗口外刻度按拟合外推到框边"消歧）；多 → 丢弃该方向。
   方向约束：x 像素随值升（a>0）、y 像素随值降（a<0）；线性最小二乘，log 轴对 `log10(v)` 拟合。
   都不行 → 退回「框边 = 刻度区间」，并把警告写进 `uncertainty`。
4. **分系列**：按系列色做最近色分类（`--tol` 默认 75）。
   折线：逐列取同色簇中心 + 连续性跟踪（**最长轨迹胜**，可跨小缺口）→ 分箱重采样（`--samples` 默认 60）。
   竖棒：逐列成柱 → **只留落在基线上的柱**（滤掉图例色块）→ 取柱顶。
5. **重绘 SVG**：`svg_out.py` 生成 `<text>` 文字、`<polyline>`/`<rect>` 数据对象、刻度、轴名、图例、页脚注记；**不含 `<image>` / base64**。
6. **独立复核**：`verify_output.py`（V1–V10）查表头、数值合法、各系列点数、x 单调、范围、`<text>` 数、无位图、系列名/轴名/颜色在 SVG。

## 规则

1. **数据是图片估读**，不是原始测量：`result.json.uncertainty` 与 SVG 页脚都写明（本 Skill 自动写）。
2. 刻度值、轴名、系列名、颜色**逐字取 meta 的**，不自己改。
3. SVG 必须 `<text>` 可编辑 + `<polyline>/<rect>` 真矢量；不许把原图位图塞进 SVG。
4. 标定失败就如实写 `uncertainty`，不假装成功；`verify` FAIL 时 `result.json.status` 为 `partial`。
5. 调参数就重跑同一条命令（`--tol`、`--samples`），直到 `verify PASS`。

## 常见情况

| 现象 | 处理 |
|---|---|
| V3 某系列点数不足 | 颜色不对/被遮挡：核对 meta 的十六进制色，或把 `--tol` 加到 100 重跑 |
| 标定 mode=subset 且残差大 | meta 刻度与图上刻度不符：核对刻度个数/首尾是否含在 meta 里 |
| 竖棒只认出部分 | 悬空柱（不落基线）会被滤掉；看 `report.md` 的点数说明 |
| 对数 y 轴 | meta 里 `y.scale` 写 `log` 或 `对数` 均可；次刻度已自动滤除 |
| 框内有图例 | 折线靠"最长轨迹"、竖棒靠"落基线"避开；若图例在主曲线路径上，看 `uncertainty` |
| 刻度线朝内 | 自动同时试外侧/内侧（`out`/`in`） |

## 依赖

Python 3 + `numpy` + `Pillow`（读图/像素运算；其余是标准库 csv/json/math）。不需要 matplotlib/scipy。

## 更多

- 字段与容差细节：`reference.md`；两组合成案例与精度：`examples/README.md`
- 设计说明：`SUBMISSION.md`
