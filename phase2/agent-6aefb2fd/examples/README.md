# examples｜合成数据案例（本地试跑，不是官方定测）

这里是一组合成数据案例的输入与输出，用来展示本 Skill 的接口与完整流程。**数据是随机生成的**（`synth-concrete-001`，142 行 × 9 列，故意弄脏），**不是**官方测试案例，也没有任何官方分数。

| 文件 | 内容 |
|---|---|
| `example_case.json` | 合成 `case.json`（`case_id/questions/target/output_contract`；示例包不带 sqlite 文件，已去掉依赖 db 的 `queries`） |
| `example_data.csv` | 合成脏数据：2 条重复行、`NA`/`" NA "`、带空白的 `" north "`、`1,95.0` 千分位字符串、2 个离群值、`remark` 整列为空、`slag` 缺失 20 个 |
| `example_report.md` | 该案例的 `report.md`（七节，数字与 `stats.json` 同源） |
| `example_result.json` | 该案例的 `result.json`（产物路径改写成 `/app/output/...` 示意） |
| `example_rules.json` | `rules.json`（R1–R6 每步明细） |
| `example_check.json` | `check_output.py` 的自查结果（`ok: true`，数字同源核对 8 项） |

复现方式：

```bash
python scripts/run_analysis.py --input <放 example_case.json + example_data.csv 的目录> --out <输出目录> --work <临时目录>
python scripts/check_output.py --out <输出目录> --input <输入目录>
```

（把 `example_case.json` 改名为 `case.json`、`example_data.csv` 改名为 `data.csv` 即可直接跑。）
