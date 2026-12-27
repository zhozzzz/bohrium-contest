# 最小调用示例（合成示意，不是正式案例结果）

本目录自带 `case.json`、`example_data.csv`（36 行，3 组 × 12，含 2 个缺失）和示意输出；
只用于展示接口与完整流程，**不是**平台固定案例答案。图片/PDF 示例预览不放入提交包，运行后生成。

## 一键复现

```bash
# 在候选包根目录执行；把 examples 当 /input（case.json + example_data.csv）
python scripts/run_all.py --input examples --out /app/output --work /app/work
```

等价于：`data_profile → input_resolver/chart_advisor → make_figure → figure_check → result/report`。
本示例 `case.json` 有两题（组间差异 + 分布），脚本自动产出 A/B 两面板，无需手填 `--x/--y`。

| 文件 | 说明 |
|---|---|
| `case.json` | 示意 `case.json`（问题 + output_contract） |
| `example_data.csv` | 示意数据（3 组 × 12，含缺失） |
| `example_chart_plan.json` | 自动选图计划（带 panels、统计 hint、单位/尺寸/dpi） |
| `example_figure_check.json` | F1–F12 复核（示意 `ok=true`） |
| `example_result.json` | `result.json`（answers/report/输出契约，路径已示意化） |
| `example_result.json` 中的 `clean_rows.csv` | 作图列完整案例表（示意路径 `/app/output/clean_rows.csv`） |
| `example_comparison.md` | 与默认出图/旧包的 F1–F12 对照 |

示意运行要点：

- `data_profile`：36 行，3 组，`细胞活力(%)` → numeric + unit `%`，missing 2；**没有把首行当表头**。
- `chart_advisor`：Q1 → A bar（处理组 × 细胞活力）；Q2 → B hist（细胞活力分布）；自动检验 + Holm。
- `figure_check`：PASS；F4/F10 从源表重算 n/mean/sd 与 p；F11 检查 A/B；F12 数据 sha。
- `result.json`：`status=success`、`answers` 两題、`report.md`、`output_contract` 路径映射真实产物。

四组真实公开数据形态（Concrete 1030 / Iris 150 无表头 / Wine 178 无表头 / SQLite 两表 JOIN）的
本地 A/B 与产物在包外 `diag/v2_local_out/`；`SUBMISSION.md` §3 有汇总。
