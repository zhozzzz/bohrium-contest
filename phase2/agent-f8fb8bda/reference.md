# reference｜输入字段、算法口径、result.json 与常见问题

## 0. v4 人机协同新增：`apply_synthesis.py`

```bash
python scripts/apply_synthesis.py --out /app/output --input /input --synthesis /app/work/synthesis.json
```

`synthesis.json`（Agent 亲手写，不用脚本生成）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `summary` | string | Agent 总综述，非模板句；写入 `result.summary=[summary]` 和 report §6 开头 |
| `conclusions[]` | array | 每个子问题一条；含 `subquestion_id`、`text`、`strength`、`evidence_ids` |
| `conflict_notes` | string，可选 | 冲突机制分析；追加在 report §5 表后（`### 冲突机制分析（Agent）`），不改标题 |
| `research_gaps_prose` | string，可选 | 研究空白展开；追加在 report §7 表后（`### 研究空白展开（Agent）`） |

`apply_synthesis` 先校验：全部 `subquestion_id` 存在且不重复、`evidence_ids` 都存在于 `evidence_matrix`、`strength ∈ {consistent,consistent-negative,conflicting,context-only,none}`、`strength≠none` 时 `evidence_ids` 非空、每个子问题都覆盖、`summary/text` 非空。失败 exit 1 且**不写任何文件**；成功后才原子替换 `result.json`/`report.md`。  
它只更新 `result.summary/conclusions` 和 `report` 的 §6（替换模板）及可选 §5/§7 追加；**绝不改 10 个 `##` 标题、§3 证据矩阵表或 evidence_matrix 内容**，也不重跑检索。`result.output_contract` 写回 case 原理对象；原有顶层契约字段保留。

## 1. 命令行

| 参数 | 默认 | 说明 |
|---|---|---|
| `--input` | `/input` | 输入目录（`case.json`、`sources/`、可选 `records.*`） |
| `--out` | `/app/output` | 产物目录 |
| `--work` | `/app/work` | 临时目录（当前只建目录） |
| `--topk` | `3` | 每个子问题最多取几个来源的证据（每来源 1 条） |
| `--question` | 空 | 覆盖 `case.json`/`task.md` 里的研究问题 |
| `check_evidence.py --out --input [--quiet]` | — | 只读验收；0 = PASS/PARTIAL，1 = FAIL；结果写 `<out>/check_report.json`（含 `backlink_rate`、`backlink_failed`、`missing_citations`） |

## 2. `case.json` 识别（缺哪个都继续）

| 键 | 用途 |
|---|---|
| `case_id` / `id` | 写进 `result.json.case_id`；缺失用输入目录名 |
| `research_question` / `question` / `topic` / `title` | 研究问题；没有就看 `question.txt` / `task.md` 首行；再没有用来源首行标题并记 `uncertainty` |
| `subquestions` / `questions` / `tasks` | 显式子问题（字符串或 `{text/question/title/prompt}`）；没有则自动拆 |
| `sources` / `documents` / `files` / `paths` | 点名来源路径（相对 `--input`）；否则扫描 `sources/` 与 `--input` 下的 txt/md/html/pdf/json（排除 `case.json`/`records*`/`task.md`/`readme*`/`manifest*`） |
| `records` | 文献记录表（list of dict）；否则读 `records.json` / `records.csv` / `records.tsv` |
| `output_contract` | dict 或 list：每个键都必须出现在 `result.json` |

**来源读取**：txt/md/json（json 取 `text/content/body/abstract/fulltext` 字段，列表则逐条拼接）/ html（去 script/style/标签、还原常见实体）/ pdf（`pdftotext -layout` → `pypdf` → `PyPDF2`）；失败记 `source_failures` 与 `uncertainty`，不算证据。

## 3. 拆解规则

1. 有 `subquestions` 就用；`questions` 多条也用。
2. 否则按 `；;？?` 与 `，以及/并且/同时/另外/分别/且/并/和/与/ versus / vs ` 拆句（片段 ≥4 字）。
3. 仍只得到 1 条时，给 4 条带原句前缀的模板 facet：对象与机制 / 效应与方向 / 比较与边界条件 / 局限与冲突。
4. `depends_on`：SQ3→[SQ1,SQ2]，SQ4→[SQ1,SQ2,SQ3]，SQ5+→[SQ1]。
5. `facet_of(text)` 关键词判定：成本/经济/价格/工艺 → 经济性/可行性；局限/冲突/空白 → 局限与空白；条件/环境/长期/时间/比较 → 边界条件；机制/原因/机理 → 机制；效应/大小/方向/影响 → 效应方向与大小。

## 4. 检索与证据口径

- **检索词**：拉丁词 `[A-Za-z][A-Za-z0-9-]{2,}`（小写、去停用词）+ 中文连续段 2–3 字切片（去含虚词/停用字的切片），去重后取前 60 个（长词优先）。
- **IDF 权重**：`w = (ln((N+1)/(df+1)) + 1) × (1.2 若长度≥3 否则 0.8)`；`df` = 含该词的来源数。
- **判别性词**：`0 < df < N`（只在部分来源出现）；若为空（如只有 1 个来源）回退到 `df > 0` 的词；再空用全部检索词。
- **来源打分**：`Σ w·min(tf,5)`，再除 `sqrt(max(200, 来源字符数))`（长度归一化，短来源不被长文档挤掉）。
- **命中**：score > 0 且 ≥ 0.25×最高分，按分数降序取前 `topk`（候选多取 2 个，取不满就少）。
- **句选择**（每来源每子问题 1 句）：按 `。！？!?；;` 换行切句；跳过 `#` 开头标题行、长度 <12 的碎片、含 `未评估/未考察/未涉及/未报告/not evaluated/…` 的否定句；句内得分 >0；在句内得分 ≥ 0.35×最高句分的句子里取得分最高、再取最长的那句；超过 320 字在词边界截断并加 ` …`。
- **locator**：`p.<页码> / para <段号> / §<最近小节标题>`；页码来自分页符 `\f` 或最近 40 行里的 `Page N` / `p.N`。
- **relation**：先看 `NO_EFFECT`（无显著/无差异/no significant/no effect/…→ `opposes`），再看 `EFFECT`（降低/提高/倍/显著/increase/reduced/…→ `supports`），否则 `context`。
- **type**：句中有数字、`%`、`p<`/`p=`、`n=`、`±`、CI、统计类字样 → `fact`，否则 `inference`。
- **scope / limits**：取该来源对应 record 的 `condition` 或 `population` / `limitation`；空则“原文未单列适用范围（见引文上下文）”/“原文未写明局限”。

## 5. 冲突、缺口与结论

- **冲突组**：同一子问题证据里同时有 `supports` 和 `opposes`；输出 `supports`/`opposes` 的 id、比较表（样本/人群、方法、条件、年份、结果原文）、`explanation`（字段取值不同的项 + “各自成立边界”；若三字段都无可比差异 → 明说不能判定哪方更可信）。
- **缺口**：0 条证据 → `检索缺口`；只有 1 个来源 → `单来源`；有冲突 → `冲突未决`；都没有 → 全局 `检索边界` 一条。
- **结论强度**：同时有支持与反对 → `conflicting`；只有支持（含背景句）→ `consistent`；只有反对（含背景句）→ `consistent-negative`；仅背景 → `context-only`；无证据 → `none`（并写明不能回答）。
- **结论文本**：子问题前 80 字 + 证据条数与 fact/inference 计数 + 最强证据（来源、定位、引文 ≤160 字、relation/type）+ 判定句。

## 6. 产物与 `result.json`

| 文件 | 关键内容 |
|---|---|
| `report.md` | 10 节：拆解表 / 检索计划+检索词 / 证据矩阵表 / 覆盖矩阵 / 冲突比较 / 结论 / 空白 / 事实推断 / 局限 / 复现+来源清单（sha） |
| `result.json` | `case_id, status, question, subquestions[], retrieval_plan[], search_log[], sources[], records[], evidence_matrix[], coverage{sq:{sid:"covered"/"no-hit"}}, conflicts[], gaps[], conclusions[], summary[], artifacts{}, uncertainty[], change_log[], output_contract{}` + 原契约顶层字段 + `output_contract_notes` |
| `evidence_matrix.csv` | `evidence_id, subquestion_id, source_id, record_id, locator, quote, relation, type, scope, limits, score`（UTF-8-SIG） |
| `search_log.json` | question、subquestions、retrieval_plan、log（检索词/扫描数/命中/去重/停止条件）、sources（字符数、sha）、source_failures |
| `coverage_matrix.csv` | 子问题 × 来源命中计数 + n_evidence + n_sources_hit |
| `check_report.json` | `ok, issues, notes, backlink_rate, n_evidence, n_backlinked, backlink_failed, n_conclusions, missing_citations, n_conflicts, n_gaps` |

`status`：`success`（有来源且全流程完成）｜`partial`（无来源或异常；骨架 result.json 也是 partial）。

**结论字段**：`subquestion_id / text / evidence_ids / strength`；`summary` 是字符串数组（v4 回填后为 `[Agent 总综述]`）；`output_contract` 保留 case 原对象。

## 7. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `status=partial`，uncertainty 写“没有可读的来源材料” | `--input` 下没有 txt/md/html/pdf/json；确认来源在 `/input/sources` 或 `/input` |
| 证据 0 条，缺口全是“检索缺口” | 问题用了来源里没有的词（词面检索）；在 `case.subquestions` 写来源里的术语，或用 `--question` 换成来源措辞 |
| 来源 PDF 读不出（`pdf-unreadable`） | 环境无 `pdftotext` 且无 `pypdf`；把来源换成 txt/md 或安装其一 |
| 冲突比较表全是“原文未写明” | 输入没有 `records`；提供 `records.json/csv`（source_id 与来源文件名对应）即可填上样本/方法/条件/局限 |
| `check_evidence.py` FAIL “引文回链失败” | 有人手改了 `evidence_matrix.csv`/`result.json` 的 quote；重跑 `run_research.py`（quote 必须是原文切片） |
| 检索词显示很多碎片 | 中文问句没有分词器，切片是 2–3 字 n-gram；报告只列“命中过来源的检索词”，完整列表在 `search_log.json` |
| 来源页数/页码不对 | 页来自 `\f` 或 “Page N” 标记；纯文本无分页时只有 `p.1 / para k` |

## 8. 依赖

Python ≥3.7 标准库；PDF 可选 `pdftotext`（poppler）或 `pypdf`/`PyPDF2`。不依赖 numpy/pandas。
