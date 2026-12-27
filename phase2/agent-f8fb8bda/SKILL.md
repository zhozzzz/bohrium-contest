---
name: deep-research-evidence
description: 给定一批来源材料（/input 的 txt/md/html/pdf/json + 可选 records）做可复核的深度研究：先读 case.json/task 把研究问题拆成带依赖的子问题，再按 IDF 加权检索计划逐子问题扫描来源（检索参数、命中、停止条件全程留痕），为每个子问题抽逐字引文作证据（定位到页/段/小节 + 支持或反对 + 事实或推断 + 适用范围与局限），生成证据矩阵、子问题×来源覆盖矩阵、冲突证据比较表、由检索缺口推出的研究空白，以及每条结论都挂证据 id 的报告。check_evidence.py 做引文逐字回链（归一化匹配）与契约自查。绝不联网补文献、不补造引用、不把推断写成事实；run 开始先落骨架 result.json 防预算耗尽。
---

# 深度研究：证据矩阵 + 回链校验（deep-research-evidence）

## 什么时候用

输入目录（默认 `/input`）里有 `case.json`（研究问题 / 子问题 / 约束 / `output_contract`）、一批**给定来源**（`sources/*.txt|md|html|pdf|json`）和可能的 `records.json|csv`（文献记录表：population/method/condition/outcome/limitation），要求你“围绕研究问题做深度研究/文献综述/系统筛选/证据综合”。产物要能被复核：**每条结论回链到具体文献段落，整条路径可按记录复跑。**

## 硬约束（先读再动手）

1. **只综合给定材料**。不联网抓文献、不补造引用或数字；材料没有的就不写。来源里的地名/时间/样本量照抄，不改写。
2. **事实/推断/不确定分开**：`type` 只有 `fact`（带数字、百分比、p 值、n 等）与 `inference`（描述性、机制性表述）；`relation` 只有 `supports`（明确方向性效应）/`opposes`（明确“无显著差异/无效应”）/`context`（背景）。
3. **冲突不取单边、不写“尚存争议”了事**：有支持也有反对时必须出比较表（样本/方法/条件/年份/结果原文）并说明各自成立边界；字段缺就写“原文未写明”。
4. **研究空白必须由覆盖矩阵的检索缺口推出**（哪一行哪一格 `no-hit`），不凭印象写。
5. **不声称全局完整性/新颖性**，不声称做过未做的实验。

## 一条命令

```bash
python scripts/run_research.py                                   # 默认 --input /input --out /app/output --work /app/work
python scripts/run_research.py --input <目录> --out <输出> --work <临时> [--topk 3] [--question "研究问题"]
python scripts/check_evidence.py --out /app/output --input /input   # 回链率 + 契约自查；PASS / PARTIAL / FAIL
```

运行开始就写出骨架 `result.json`（`status=partial`，含 `case_id` 与 `output_contract` 占位），算完再覆盖成终版 —— 预算（900 s / 64 次请求）被耗尽时仍有可交产物。

## 五步（脚本自动做，也要按这个顺序思考）

| 步 | 做什么 | 产物 |
|---|---|---|
| 1 读题 | 读 `case.json` / `task.md`：研究问题、`subquestions`、约束、`output_contract`、点名来源、`queries` | `run_log`/`change_log`、骨架 `result.json` |
| 2 拆解 | 显式子问题优先（`case.subquestions/questions`）；没有就把问句按 `；/？/与/以及/分别` 拆；仍只有一句时给 4 个带原句前缀的模板 facet（对象机制 / 效应方向与大小 / 边界条件 / 局限冲突）。每个子问题写 `depends_on`（SQ3 依赖 SQ1–SQ2，SQ4 依赖前三）与 facet 标签 | `subquestions`、`retrieval_plan` |
| 3 检索 | 词面检索：拉丁词（≥3，去停用词）+ 中文 2–3 字切片；按来源稀有度 IDF 加权、按文档长度归一化；取 score ≥ 0.25×最高分的前 `topk` 个来源；每来源逐子问题取匹配最强的一句（跳过标题行与“未评估成本”类否定句）。每次检索记：检索词、扫描来源数、命中与分数、去重、停止条件 | `search_log.json`、`coverage`（子问题×来源：covered/no-hit） |
| 4 证据矩阵 | 引文=原文逐字切片（≤320 字）；`locator`=页 / 段 / 最近小节；`relation` 用 NO_EFFECT / EFFECT 词表；`type` 看数字统计标记；`scope`/`limits` 取记录字段或“原文未写明” | `evidence_matrix.csv`、`result.json.evidence_matrix` |
| 5 综合 | 冲突组（同子问题同时有 supports 与 opposes）→ 比较表 + 边界说明；缺口 → `gaps`；每子问题一条结论（强度 `consistent`/`consistent-negative`/`conflicting`/`context-only`/`none`）+ 证据 id 列表；报告 10 节 | `report.md`、`result.json` |

## 输入长什么样（都容错）

- `case.json` 键：`case_id`、`question`/`research_question`/`title`、`subquestions`/`questions`、`sources`（路径表）或直接放 `sources/` 目录、`records`（或 `records.json`/`records.csv`）、`output_contract`。
- 来源：txt / md / html（去标签）/ json（取 text/content 字段）/ pdf（`pdftotext`，失败回退 `pypdf`/`PyPDF2`）。读不出的来源记入 `uncertainty`，不算证据。
- 没有 `records` 时每个来源生成一条空记录（样本/方法/条件/局限按“原文未写明”）。
- 没有 `case.json` 用目录名作 `case_id`、用来源首行标题当研究问题（并在 `uncertainty` 写明）。

## 交付物

| 文件 | 内容 |
|---|---|
| `report.md` | 1 研究问题与拆解（表：id/子问题/依赖/检索角度）｜2 检索计划与可复跑记录（命中分数、检索词）｜3 证据矩阵（全字段）｜4 覆盖矩阵与检索缺口｜5 冲突证据比较（样本/方法/条件/年份/结果 + 边界说明）｜6 综合结论（每条挂证据 id）｜7 研究空白（由缺口推出）｜8 事实/推断/不确定｜9 局限｜10 复现与来源清单（sha256 前 12） |
| `result.json` | `case_id / status / question / subquestions / retrieval_plan / search_log / sources / records / evidence_matrix / coverage / conflicts / gaps / conclusions / summary / artifacts / uncertainty / change_log` + `output_contract` 字段 |
| `evidence_matrix.csv` | 证据矩阵（带 score 列，可复算） |
| `search_log.json` | 检索参数、命中、停止条件、来源 sha |
| `coverage_matrix.csv` | 子问题×来源命中计数 + 证据数/来源数 |
| `check_report.json` | 回链率、结论挂证、契约自查 |

`output_contract` 合并：按契约 key 名指到真实字段（report/evidence_matrix/search_log/subquestions/conclusions/conflicts/gaps/uncertainty/…）；认不出的写“见 report.md 与 result.json 对应字段”并列进 `output_contract_notes`。

## 自查（`check_evidence.py`）

- 每条 `quote` 归一化（去空白与标点、小写）后必须在对应来源原文里逐字找到；`backlink_rate` 应为 1.000，失败会列出 id。
- `relation`/`type`/`locator`/`subquestion_id` 合法；证据 `source_id` 都在来源清单里（无凭空来源）。
- 每条结论（`strength≠none`）至少挂 1 个存在的证据 id；冲突组两边 id 有效；`gaps` 非空；覆盖矩阵行=子问题、列=来源。
- 报告 10 节齐全、每条证据 id 出现在报告表里；报告里若出现材料之外的链接会提示。
- `status=partial`（无来源/异常）时缺产物与空缺口降级为提示，输出 CHECK PARTIAL。

## 局限（写进报告，也写在 `uncertainty`）

- 检索是**词面匹配**（IDF 加权 + 长度归一化），不是语义检索：同义表述、缩写、跨段论证会漏检；`no-hit` 只表示这些检索词在该来源没命中。
- `relation` / `type` 是词表启发式判定，需按引文人工复核；`locator` 的页码依赖 PDF 文本里的分页符或 “Page N” 标记，否则只给段落序号。
- 只用给定来源，不做外部联网；不做定量合并（meta 分析）、不做统计再分析。

## 依赖

Python 3 标准库（json/csv/math/re/hashlib/subprocess/csv）；PDF 可选 `pdftotext`（poppler）或 `pypdf`。`reference.md` 有字段表、算法与 `result.json` 结构；`examples/` 是合成示例（本地试跑，**不是**官方定测）。
