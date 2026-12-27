# examples｜合成深度研究案例（本地试跑，不是官方定测）

合成案例 `synth-coating-research-001`：研究问题「Zn-Al 涂层能否降低船用钢的腐蚀速率？效应在哪些条件下成立？长期效果与施工成本如何？」。
**5 个来源文件与 5 条 records 全部是合成文本**（`sources/*.md` 里都标了“合成示例文献”），**不是**真实文献，也不是官方测试案例，没有任何官方分数。

| 文件 | 内容 |
|---|---|
| `example_case.json` | 合成 `case.json`（question、4 个 subquestions、sources、output_contract） |
| `example_records.json` | 5 条文献记录（population/method/condition/outcome/limitation） |
| `sources/*.md` | 5 篇合成来源（s01 浸泡 30 天、s02 EIS 7 天、s03 厦门海洋大气 12 个月、s04 机制综述、s05 SO2 湿热 720 h） |
| `example_synthesis.json` | Agent 亲自写的 v4 综合稿（summary/逐子问题结论/conflict_notes/research_gaps_prose） |
| `example_report.md` | 回填后的 `report.md`（10 节：拆解/检索/证据矩阵/覆盖/冲突/Agent 综合/空白/事实推断/局限/复现） |
| `example_evidence_matrix.csv` | 8 条证据（逐字引文 + 定位 + relation/type + scope/limits） |
| `example_coverage_matrix.csv` | 子问题×来源覆盖（SQ4 成本一行全 0 → 检索缺口） |
| `example_search_log.json` | 检索日志节选（前 2 个子问题；完整版由脚本写出） |
| `example_result.json` | 回填后的 `result.json`（含 `output_contract` 原对象、Agent conclusions/summary；产物路径改写为 `/app/output/...` 示意） |
| `example_check.json` | `check_evidence.py` 自查结果：`ok: true`、`backlink_rate: 1.0`、8/8 回链 |

复现：

```bash
# 1) 把 example_case.json、example_records.json、sources/ 放进一个输入目录，分别改名为 case.json、records.json
python scripts/run_research.py --input <输入目录> --out <输出目录> --work <临时目录>
python scripts/apply_synthesis.py --out <输出目录> --input <输入目录> --synthesis examples/example_synthesis.json
python scripts/check_evidence.py --out <输出目录> --input <输入目录>
```

示例里刻意留了三种情形：**冲突**（SQ1/SQ2：实验室支持 vs 现场暴晒无显著差异）、**背景/单来源**（SQ3：综述 + 现场暴晒）、**检索缺口**（SQ4 成本：没有任何来源给出成本数据 → 结论写“不能回答”）。`example_synthesis.json` 演示 v4 人机协同回填；`example_report.md`/`example_result.json` 是回填后的结果。
