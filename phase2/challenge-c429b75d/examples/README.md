# 示例与本地试跑（合成案例，非官方定测结果）

两组用 matplotlib 生成的合成图 + 自写 `meta.json`，用来验证 `digitize.py` 的标定与恢复精度：

| 案例 | 图 | 轴 | 系列 |
|---|---|---|---|
| `case_line` | 三联折线 PNG (640×480) | x 线性 [0,2,4,6,8,10]，y 线性 0–8（默认边距，刻度在框内） | 对照组 #1f77b4、低剂量组 #ff7f0e、高剂量组 #2ca02c |
| `case_bar` | 两系列竖棒 PNG (640×480) | x 线性 [1,2,3,4]（A–D），**y 对数** 0.1/1/10/100 | 处理前 #1f77b4、处理后 #d62728 |

复现：

```bash
python scripts/digitize.py case_line/curve.png case_line/meta.json out_line
python scripts/digitize.py case_bar/bars.png  case_bar/meta.json  out_bar
```

## 本地试跑结果

```
折线案例  verify_output: PASS | rows=180 series=3 text=22 errors=0 warnings=0
          x 标定: full (6 刻度, resid 3.6e-15) | y 标定: full (9 刻度, resid 0.010)
          result.json status=success

竖棒案例  verify_output: PASS | rows=8 series=2 text=16 errors=0 warnings=0
          x 标定: subset [1,2,3,4] (resid 0.0023) | y 标定: full [0.1,1,10,100] 对数 (resid 0.0031)
          result.json status=success
```

对照 ground truth（生成图用的数组）：

| 系列 | 恢复的 y | 真值 | 最大相对误差 |
|---|---|---|---|
| 折线-对照组 | 60 点 | 1.2+0.45x+0.7sin x | 0.024（绝对值，y 轴量程 8 → 0.3%） |
| 折线-低剂量组 | 60 点 | 6.0−0.35x+0.6cos(0.8x) | 0.015（0.19%） |
| 折线-高剂量组 | 60 点 | 2.5+0.18·x^1.4 | 0.021（0.26%） |
| 竖棒-处理前 | 0.907, 3.508, 11.954, 40.012 | 0.9, 3.5, 12, 40 | **0.80%** |
| 竖棒-处理后 | 0.500, 1.800, 6.025, 19.806 | 0.5, 1.8, 6, 20 | **0.97%** |
| 竖棒-横坐标中心 | 0.822, 1.825, 2.821, 3.820 | 0.825, 1.825, 2.825, 3.825 | ≤0.005（数据单位） |

## 本目录文件

| 文件 | 说明 |
|---|---|
| `example_meta_line.json` / `example_meta_bar.json` | 两个案例的 `meta.json`（刻度/尺度/轴名/系列） |
| `example_data_line.csv` / `example_data_bar.csv` | `data.csv`（series,x,y） |
| `example_figure_line.svg` / `example_figure_bar.svg` | 重绘的可编辑 SVG（`<text>` + `<polyline>` / `<rect>`，无 `<image>`） |
| `example_calibration_line.json` | 标定结果（a/b/resid/mode/pix/vals/frame） |
| `example_report_line.md` | `report.md`（标定模式 + 每系列点数 + 警告） |
| `example_result_line.json` / `example_result_bar.json` | `result.json`（status/artifacts/selfcheck/uncertainty/change_log） |

**说明**：合成图由脚本生成（`work/make_case.py`，不随包提交）；精度数字是本地实测，**不是官方测试案例的结果**。
