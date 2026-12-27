# examples｜合成深度研究案例（本地试跑，不是官方定测）

合成案例 `synth-coating-research-001`：研究问题「Zn-Al 涂层能否降低船用钢的腐蚀速率？效应在哪些条件下成立？长期效果与施工成本如何？」。
**5 个来源文件与 5 条 records 全部是合成文本**（`sources/*.md` 里都标了“合成示例文献”），**不是**真实文献，也不是官方测试案例，没有任何官方分数。

| 文件 | 内容 |
|---|---|
| `example_case.json` | 合成 `case.json`（question、4 个 subquestions、sources、output_contract） |
| `example_records.json` | 5 条文献记录（population/method/condition/outcome/limitation） |
| `sources/*.md` | 5 篇合成来源（s01 浸泡 30 天、s02 EIS 7 天、s03 厦门海洋大气 12 个月、s04 机制综述、s05 SO2 湿热 720 h） |
| `example_report.md` | 该案例的 `report.md`（0 协议与六要点索引 + 1–10 节 + 6.1 有界方案） |
| `example_evidence_matrix.csv` | 8 条证据（18 列：来源/记录/年份、纳排理由 criteria+inclusion_reason、比较字段 population/method/condition/outcome、定位 locator+quote，另 relation/type/scope/limits/score） |
| `example_coverage_matrix.csv` | 子问题×来源覆盖（SQ4 成本一行全 0 → 检索缺口） |
| `example_search_log.json` | 检索日志（子问题检索词、扫描来源数、命中来源与分数、去重、停止条件） |
| `example_protocol.json` | 前瞻性协议 `protocol.json`（IC1–IC5 / EC1–EC5、检索式规则、停止条件、判定规则、claims.not_claimed） |
| `example_screening_log.json` / `.csv` | 20 条（子问题×来源）筛选记录（included 8 / excluded 12，含 reason_code 与 protocol_id） |
| `example_result.json` | `result.json`（含 protocol / screening_log / six_point_index / uncertainty_categories / bounded_proposal；产物路径改写为 `/app/output/...` 示意） |
| `example_check.json` | `check_evidence.py` 自查结果：`ok: true`、`backlink_rate: 1.0`、`raw_backlink_rate: 1.0`、8/8 回链、筛选 20 行（included 8 / context_only 0）、IC6 mismatch 0 |
| （v3.1）证据矩阵新增 `intervention` 字段与 `result.json.intervention_consistency`、报告 §2.1：子问题目标干预与来源主干预明确不一致且无目标处理组时，该证据降级 `context`/`context_only`（本示例 5 个来源均与“涂层”目标一致，mismatch 0；多干预陷阱见 `diag/v3_tests/input_trap`） |

复现：

```bash
# 1) 把 example_case.json、example_records.json、sources/ 放进一个输入目录，分别改名为 case.json、records.json
python scripts/run_research.py --input <输入目录> --out <输出目录> --work <临时目录>
python scripts/check_evidence.py --out <输出目录> --input <输入目录>
```

示例里刻意留了三种情形：**冲突**（SQ1/SQ2：实验室支持 vs 现场暴晒无显著差异；比较表 + 字段差异 + 哪方更可信 + 处理方式）、**背景/单来源**（SQ3：综述 + 现场暴晒）、**检索缺口**（SQ4 成本：没有任何来源给出成本数据 → 结论写“不能回答”，gaps 带 basis.scope=given_sources_only 与 what_would_resolve）。
