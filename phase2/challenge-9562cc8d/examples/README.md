# 最小调用示例（示例，不是正式案例结果）

下面这套示意输入/输出用一份**合成**的 36 行 CSV（三组 × 12 个重复，`细胞活力(%)` 含 2 个缺失）跑了
`run_all.py`，仅用于展示接口与完整流程；**不是**平台固定案例的答案。

| 文件 | 说明 |
|---|---|
| `example_chart_plan.json` | `chart_advisor.py` 的输出（图型、轴标目、尺寸、dpi、caption 模板、why、not_recommended） |
| `example_figure_check.json` | `figure_check.py` 的输出（F1–F9，`ok: true`） |
| `example_result.json` | `run_all.py` 写出的 `result.json`（示意） |

## 复现步骤（示例）

```bash
# 一条命令版
python scripts/run_all.py --data work/demo_data.csv --x 处理组 --y "细胞活力(%)" \
    --question "处理组对细胞活力的影响" --out work/out --work work
# 或分步版
python scripts/data_profile.py --data work/demo_data.csv --out work
python scripts/chart_advisor.py --profile work/profile.json --x 处理组 --y "细胞活力(%)" --out work/chart_plan.json
python scripts/make_figure.py --plan work/chart_plan.json --out-dir work/out --stem figure
python scripts/figure_check.py --plan work/chart_plan.json --profile work/profile.json \
    --meta work/out/figure_meta.json --caption work/out/figure_caption.txt --out work/out/figure_check.json
```

本地试跑输出：

- `data_profile: demo_data.csv rows=36 cols=3 dup=2 missing_cols=1`（`细胞活力(%)` numeric，unit `%`，missing 2）
- `chart_advisor: chart=bar x=处理组 y=细胞活力(%) width=85mm dpi=300`
- `make_figure: bar | files=['png','pdf'] | groups=3 | cjk_font=Microsoft YaHei | missing_glyphs=False`
- `figure_check: PASS | errors=0 warnings=0 groups=3 mismatch=0`（png dpi 300、min_font 7pt、min luminance gap 0.036）
- `run_all: status=success`
