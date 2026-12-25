# examples｜合成数据案例（本地试跑，不是官方定测）

这里是一组合成数据案例的输入与输出，用来展示本 Skill（v2）的接口与完整流程。**数据是随机生成的**（`synth-concrete-001`，142 行 × 9 列，故意弄脏），**不是**官方测试案例，也没有任何官方分数。

| 文件 | 内容 |
|---|---|
| `example_case.json` | 合成 `case.json`（`case_id/questions/target/output_contract`；示例包不带 sqlite 文件，已去掉依赖 db 的 `queries`） |
| `example_data.csv` | 合成脏数据：2 条重复行、`NA`/`" NA "`、带空白的 `" north "`、`1,95.0` 千分位字符串、2 个离群值、`remark` 整列为空、`slag` 缺失 20 个 |
| `example_answers.json` | 分析者（Agent）写的逐题作答（`--answers` 输入；Q1–Q4，含 key_numbers/method/sources/uncertainty） |
| `example_report.md` | 该案例的 `report.md`（**第一章「## 逐题结论与依据」** + 七节；含 4.5 假设检查与缺失填补敏感性；数字与 `stats.json` 同源） |
| `example_result.json` | 该案例的 `result.json`（含 `answers`、`summary` 逐题在前、`output_contract` 字段；产物路径改写成 `/app/output/...` 示意） |
| `example_rules.json` | `rules.json`（R1–R6 每步明细） |
| `example_check.json` | `check_output.py` 的自查结果（`ok: true`，数字同源 8 项 + 逐题 4 条） |

复现方式（把 `example_case.json` 改名为 `case.json`、`example_data.csv` 改名为 `data.csv`、`example_answers.json` 改名为 `work/answers.json`）：

```bash
SKILL_DIR="$(dirname "$(find /skills -name run_analysis.py 2>/dev/null | head -1)")/.."
python3 "$SKILL_DIR/scripts/run_analysis.py" --input <输入目录> --out <输出目录> --work <工作目录> --answers <工作目录>/answers.json
python3 "$SKILL_DIR/scripts/check_output.py" --out <输出目录> --input <输入目录>
```

样例 `answers.json` 的 `sources` 里引用了 `stats.json.stats.correlations[0]`、`stats.json.stats.groups[0]`、`rules.json` 等定位；正式作答请对照你自己的 `stats.json` / `query_results/` 填真实数字。
