# 最小调用示例（合成数据，非平台官方案例结果）

下面用三份**合成**数据跑过同一套流水线，证明接口与各分支能跑通；这些文件只是示意，不是官方固定案例的答案。

| 数据 | 设计 | 走到的分支 | 结果 |
|---|---|---|---|
| `demo_data.csv`（3 组 × 12，2 个缺失） | 3 组独立、近似正态、方差齐 | 单因素 ANOVA + 两两 Welch/Holm | F=354.3, df=(2,31), p=4.4e-22, η²=0.958；`stat_check` PASS |
| `test_skew.csv`（2 组 × 14，指数分布） | 2 组独立、强偏态 | Mann–Whitney U | U 检验 p=1.64e-4，r 由 z/√N 给出；`stat_check` PASS |
| `test_paired.csv`（15 对，干预前后） | 配对 | 配对 t | p=1.25e-8；`stat_check` PASS |

## 复现（一条命令）

```bash
python scripts/run_all.py --data work/demo_data.csv --group 处理组 --value "细胞活力(%)" \
    --question "处理组是否改变细胞活力" --out work/out --work work
```

## 本目录文件

- `example_stats_result.json`：`analysis.py` 的机器可读结果（审计 / 描述 / 假设 / 检验 / 效应量 / 两两比较 / caveats）
- `example_stats_report.md`：可读报告（§1 数据审计 → §2 假设 → §3 检验与效应量 → §4 结论 → §5 局限 → §6 需人工确认）
- `example_stat_check.json`：`stat_check.py` 的复核结果（`ok: true`，groups_checked=3）
- `example_result.json`：`run_all.py` 写出的 `result.json`（示意）

## 示例数据里被显式处理的三件事

- 2 个缺失（空与 `NA`）→ 成对剔除，`n_dropped_missing=2` 并写进报告
- 2 行重复（缺值后撞车）→ 只计数、不删除，`duplicate_rows=2` 并写进"需人工确认"
- 组内 Tukey 1.5×IQR 判异常值 → 全部 0 个；规则与列表字段在 `stats_result.json`
