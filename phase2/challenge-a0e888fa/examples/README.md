# 最小调用示例（合成脏数据，非平台官方案例结果）

`dirty_demo.csv` 是为试跑构造的 25 行合成脏表（7 列：样品编号、采样日期、组别、性别、浓度(mg/L)、pH、备注），
故意含：大小写/空格不一致、三种日期写法、`μg/L` 与 `mg/L` 混用、`<0.5`、`ND`、`-999`、`NA`、超上限 1500 mg/L、
越界 pH 15.1、整行重复、主键重复（保留更完整的一行）、一个 26.0 的可疑高值。**不是官方案例答案。**

## 复现

```bash
python scripts/run_all.py --data work/dirty_demo.csv --rules work/rules.json --out work/out --work work/run
```

本地试跑输出（`PYTHONIOENCODING=utf-8`）：

```
clean: rows_in=25 rows_out=23 removed_exact=1 removed_key=1 actions=87
       conversions={'unit': 1, 'date': 3, 'number_text': 0, 'lod_half': 0}
verify_clean: PASS | errors=0 warnings=0 rows_in=25 rows_out=23 actions=87
run_all: status=success
```

`clean_check.json` 的 stats：rows_in 25 / rows_out 23 / removed_exact 1 / removed_key 1 / residual_bad_cells 0 /
log_vs_cleaned_fields_checked 161 / mismatch 0 / actions_total 87 / duplicate_rows_after 0。

## 本目录文件

| 文件 | 说明 |
|---|---|
| `example_rules.json` | 本次试跑用的外置规则（单位表、上下限、大小写、分类映射、去重键、保留策略、小数位） |
| `example_dq_report.md` | 数据质量报告（字段级问题清单、重复记录、转换记录、规则依据、残余问题） |
| `example_dq_report.json` | 同一份报告的数字版（机器可读） |
| `example_clean_check.json` | `verify_clean.py` 的复核结果（`ok: true`） |
| `example_result.json` | `run_all.py` 写出的 `result.json`（示意） |

## 这张脏表里发生了什么（摘要）

| 处理 | 数量 | 例子 |
|---|---|---|
| `convert_unit` | 1 | `"12500 μg/L"` → ×0.001 = `12.5`（目标单位 mg/L）；`"11.0 mg/L"`、`"8.0 mg/L"` 已是目标单位不记换算；`"1500 mg/L"` 换算后越上限 → 置缺失 |
| `convert_date` | 3 | `2026/3/2`、`20260303`、`2026年3月4日` → `2026-03-02`、`2026-03-03`、`2026-03-04` |
| `set_missing` | 9 | `ND`→not_detected、`<0.5`→below_lod、`-999`→sentinel、`NA`/空/`-`→missing_token、pH 15.1 与 1500 mg/L→out_of_range |
| `categorical_map` | 41 | 男/M/male→male；女/F/female→female；对照/ctl/control→对照组；处理/trt→处理组 |
| `lowercase` | 26 | `S01`→`s01`（样品编号），组别小写化 |
| `strip_whitespace` | 4 | `" Control "`、`"7.2 "`、`" 基线 "`、`"S12 "` |
| `flag_outlier` | 1 | 浓度 26.0 超出 [6.625, 16.03] → `flag_outlier_浓度(mg/L)=1`（保留） |
| `drop_row` | 2 | 整行重复 1 行（行 14）；主键 `s12` 重复 1 行（行 11，保留含 10.2 的更完整行 12） |
