# example/ — 一组输入 meta 与真实输出（合成图，本地试跑）

| 文件 | 说明 |
|---|---|
| `meta.json` | 输入 meta（扁平键：`x_ticks` `y_ticks` `y_scale` `xlabel` `ylabel` `title` `series[].kind=line`） |
| `data.csv` | 输出数据表（表头 `series,x,y`，2 系列 × 60 点） |
| `figure.svg` | 输出重绘图（`<text>` 标题/刻度/轴名/图例 + 同色 `<polyline>`，无 `<image>`） |

对应图片是 matplotlib 画的 2 条折线（0.1 C / 1 C 的电压-比容量曲线，640×480 PNG，未随包提交），调用：

```bash
python digitize.py figure.png meta.json out
```

本地恢复误差：两条曲线各 60 点，相对量程最大 0.44%（y 量程 1.5 V）；`verify PASS`。
**说明**：数据为合成图，用于展示接口与产物结构，不是官方案例结果。
