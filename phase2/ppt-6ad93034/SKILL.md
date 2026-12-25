---
name: evidence-safe-academic-slides-editing
description: 论文/起始稿 + 模板 → 证据锚定、可编辑、可回退的学术 PPT，并按指令做受约束的多轮改稿：一条命令完成抽稿、页级大纲、证据闸门、按模板建稿、真实渲染核对；`edits.json` 支持换标题/主张/备注/要点、压缩、移页/删页，违规改稿回滚并留痕；输出逐页证据映射、edit_log、versions、diff.md 与 result.json。适用于"学术 PPT 生成与编辑 / 按指令压缩改写 / 多轮迭代留痕 / 按模板改稿"类任务。
---

# 学术 PPT 生成与编辑（证据安全版）

把**论文或起始稿**和给定约束（受众、页数、模板或起始稿）变成一份**讲得清、查得到、改得动、可回退**的学术汇报。
两条纪律贯穿全程：

1. **不编造**：页面上的每句话、每个数字、每个图号，要么能在论文/起始稿某一页找到，要么就不写。
2. **改稿走脚本**：任何编辑都经 `edit_deck.py`（`run.py` 自动调用）。它在改前/改后跑不变量检查，违规编辑**被拒绝并回滚**，留下 `edit_log.json`；不手工改 pptx 里的文字。

## 快速开始（一条命令）

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name run.py
python3 $SKILL/scripts/run.py       # 自动读 /input，产物写到 /app/output 与 /app/work
```

`run.py` 自动识别输入并按顺序跑：

1. **判角色**：目标模板 / 起始稿 / 论文 PDF / `edits.json`；
2. **migrate**（有起始稿）：起始稿 → 页级大纲（保留图片、表格、备注、页号）→ 按目标模板重建；
   或 **generate**（没有起始稿）：论文 PDF → ground → 自动草稿大纲 → 按模板重建；
3. `outline_lint` 证据闸门；`build_deck` 按模板建稿 + 真实渲染；
4. 若存在 `edits.json`：`edit_deck` 受约束改稿 → `diff_decks` → 重新渲染最终版；
5. `check_deck`（对最终 deck）→ `layout_audit` → `template_inheritance` → `render_check` → `finalize_result`。

有起始稿又有论文 PDF 时：**起始稿提供版式基础、图片/表格/备注与组织线索；论文 PDF 与 `task.md` 是科学事实金标准**。
首轮 `run.py` 后要对照论文核查主线、关键数字、图号与限制；起始稿缺漏/过时的页，改 `work/outline.json` 用
`{"source":"paper","page":论文页码,"quote":"论文逐字句"}` 补/改证据后重跑。

**产物（`/app/output`）**：`slides.pptx`（初版）、`slides_v2.pptx`（有编辑时）、
`slides_evidence_map.json/.csv`（有编辑时为 `slides_v2_evidence_map.*`）、`edit_log.json`、`versions.json`、
`diff.json`、`diff.md`、`layout_report.json`、`render_check.json`、`template_inheritance.json`、
`template_report.json`、`preview*/`（有 Office 后端时）、`result.json`；中间件在 `/app/work`。

## 1. 先读输入

```bash
find /input -maxdepth 3 -type f -print
cat /input/case.json; cat /input/task.md
cat environment/resources.yaml 2>/dev/null || true
```

记下：`case_id`、受众/页数约束、模板/起始稿/论文分别是谁、`output_contract` 要哪些字段、有没有 `edits`。
**`case.json` 是只读输入，任何情况下都不要修改它**；要改稿就写 `work/edits.json`（或 `--edits` 指定），
不要通过改 `case.json` 来传编辑指令。

- **目标模板**：母版/版式/主题字体与配色的来源；模板自带示例页会先清空再重建（数量记 `change_log`）。
- **起始稿**：已有页、图片、表格、备注、页号的来源 → 走 **migrate**。
- **论文 PDF**：没有起始稿时 → 走 **generate**；和起始稿同时存在时，额外抽 `work/ground_paper/ground.json`，
  `outline_lint`/`check_deck` 用 `--paper-ground` 同时搜论文，起始稿只是结构与资产线索。
- **edits.json**：改稿指令；`run.py` 会自动在 `/input/edits.json`、`/app/work/edits.json`、`case.json.edits` 里找，也可 `--edits` 指定；`--no-edit` 忽略。
  其中 `case.json.edits` 只是读取 case.json 里已有的 edits，**不会修改 case.json**；要新增/改稿请写 `work/edits.json`。

显式指定：`--template`、`--deck`、`--pdf`、`--mode migrate|generate`、`--fresh`、`--slide-limit N`。
角色判错时用显式参数重跑；判据写进 `result.sources.discovered`。

**已改的默认 `work/outline.json` 不会被覆盖**：存在且没加 `--fresh` 时，migrate 只让 `deck_ingest` 写临时
`work/_ingest_regen.json` 来生成 ground/assets；`--fresh` 才重新抽取。

## 2. 要改稿：写 `work/edits.json`，再跑同一条命令

```json
{
  "allowed_numbers": ["8"],
  "edits": [
    {"slide": 2, "op": "set_claim", "text": "..."},
    {"slide": 2, "op": "set_notes", "text": "..."},
    {"slide": 3, "op": "compress", "max_units": 100},
    {"slide": 4, "op": "set_title", "text": "..."},
    {"slide": 5, "op": "replace_bullet", "index": 1, "text": "..."},
    {"slide": 5, "op": "add_bullet", "text": "..."},
    {"slide": 5, "op": "remove_bullet", "index": 2},
    {"op": "move_slide", "from": 5, "to": 3},
    {"op": "drop_slide", "slide": 7}
  ]
}
```

- `slide` 是 **0-based、按当前页序**；**先做文本类编辑，再做 `move_slide`/`drop_slide`**（它们会改变后续索引）。
- 字段与 ops 见 `assets/edits_schema.json`；`allowed_numbers` 是"论文里搜不到但允许上页"的数字（如汇报时长）；`budget` 可覆盖默认密度预算。
- 改完**再跑同一条 `run.py`**：自动产出 `slides_v2.pptx`、`edit_log.json`、`versions.json`（v1 初版 + v2 改后版）、`diff.json/.md`、更新后的证据映射，最终 `result.artifacts.deck_pptx` 指向改后版。
- 改完 `/app/work/outline.json` 后原样重跑会复用它；只有显式 `--fresh` 才从起始稿重新抽取。
- 违规编辑（新数字不在该页证据里、正文超密度、备注被清空、原证据页脚被改丢）**被拒绝并回滚**；看 `edit_log.json` 的 `rejected` 与 `edit_summary`，不要以为改成功了。

### 编辑不变量（每条都查）

| 编号 | 查什么 | 违规处置 |
|---|---|---|
| I1 | 页面可见文字（title/claim/bullets）里的数字必须在**该页证据锚指向的原文页**里出现（`source="paper"` 用论文页；无锚则 deck+paper 全文），外加 `allowed_numbers` | 拒绝并回滚 |
| I2 | 密度预算：bullets≤5、单条≤110 单位、正文≤380 单位 | 拒绝并回滚 |
| I3 | 备注非空 | 拒绝并回滚 |
| I4 | 原来的证据页脚 `EVIDENCE_FOOTER` 不能丢（原本没有页脚的标题/章节/路线页不要求） | 拒绝并回滚 |

**已知限制**：I1 是数字级校验，对 1–9 这类高频小整数没有鉴别力；语义级错误（把"12 个编码块"改成"13 个"而同页恰好有 13）需看 `diff.md` 人工核对。

## 3. 检查与 result.json

| 检查 | 作用 |
|---|---|
| `outline_lint.py` | E1 引文逐字 / E2 数字可追溯 / E3 图号存在 / E4 claim+证据 / E5 备注不复述（迁移页原备注例外，warning）/ E6 密度 / E7 页数·主线 |
| `check_deck.py` | C1 页数（编辑后传 `--expected-slides`）/ C2 标题+notes / C3 占位符残留 / C4 数字可追溯（编辑用 `--allowed-numbers-file`）/ C5 备注重合 / C6 密度·页数上限 / C7 预览与映射（warning） |
| `layout_audit.py` | L1 越界 / L2 图片变形 / L3 溢出风险 / L4 占位符残留 / L5 字号阶梯 / L6 页脚一致 / L7 显式字体 / L8 版式名不在模板 |
| `render_check.py` | R1 PDF 页数=deck 页数 / R2 标题可检索 / R3 字体替换提示 / R4 图片计数 / R5 无文本页 |
| `template_inheritance.py` | 模板 `slideMasters/slideLayouts/theme/notesMasters` 逐字节 sha256 对比 |

`result.json` 至少包含：`case_id`（优先 case.json 的 `case_id`/`id`）、`status`（`success/partial/failed`）+ `status_reasons`、`stage`、`edited`、`slide_count`、
`artifacts`（`deck_pptx` 最终版、`deck_initial_pptx`、`edit_log`、`versions`、`diff_json`、`diff_md`、`evidence_map_json/.csv`、
`preview_pdf/png`、`layout_report`、`render_check`、`template_inheritance`、`template_report`）、
`selfcheck`、`edit_summary`（applied/rejected/slides_after）、`versions`、`diff_summary`、`render`、
`sources`、`uncertainty`（`material_missing/cannot_judge/run_failed` 三类）、`change_log`/`change_records`、`output_contract`。
`output_contract` 原样保留；顶层只填真实值：`deck` → 最终 deck 相对路径，`preview` → 真实最终预览（PDF 或 PNG 列表，没有就 `null`），
`required_files`/`missing_required_files` 按实际存在列，`edit_log`/`versions`/`diff`/`report` 等映射到真实 artifact（没有就 `null`）；
认不出的键写 `null` 并把键名列进 `output_contract_notes`。**任何顶层字段都不得等于契约说明原文。**
`run.py` 开跑先写安全骨架 `result.json`（`status=partial`、`artifacts={}`），之后按阶段更新；超时早失败也留底。

**status 以交付物为准**：deck 建好 + lint/check PASS + layout severe=0 + preview PDF 存在 + render_check 无 error +
（有模板时）继承字节不变 才保留 `success`；否则 `partial`，原因写 `status_reasons` 与 `uncertainty`。
预览补齐后（真实渲染或外部工具登记）可恢复 `success`；任何检查失败仍会降 `partial`。

## 4. 渲染与预览

- `build_deck.py` 自动找真实 Office 后端（`OFFICE_RENDERER`/`SOFFICE_PATH` → `soffice/libreoffice/lowriter/unoconv` → 常见路径）；
  有后端就出 `preview/slides.pdf` 与逐页 PNG。编辑后用 `render_deck.py` 重新渲染最终版到 `preview_v2/`。
- 没后端：`render.unavailable_reason="office_backend_not_found"`、`status=partial`，**不声称渲染过**。
- 若 `environment/resources.yaml` 有别的 Office 渲染工具：先用它把最终 deck 导出到 `preview*/slides*.pdf`（可选 PNG），
  然后**只按下面三行恢复**；**不要重跑 `run.py` 或 `build_deck.py`**，否则会覆盖刚登记的预览/结果：
  ```bash
  python3 $SKILL/scripts/adopt_preview.py --result /app/output/result.json \
      --pdf /app/output/preview_v2/slides_v2.pdf --png-dir /app/output/preview_v2 --engine-label <工具名>
  python3 $SKILL/scripts/render_check.py --deck /app/output/slides_v2.pptx \
      --pdf /app/output/preview_v2/slides_v2.pdf --out /app/output/render_check.json
  python3 $SKILL/scripts/finalize_result.py --result /app/output/result.json \
      --lint /app/work/selfcheck_lint.json --check /app/work/selfcheck_check.json \
      --layout /app/output/layout_report.json --render-check /app/output/render_check.json \
      --inheritance /app/output/template_inheritance.json --template-report /app/output/template_report.json \
      --case /input/case.json --sources /app/work/sources.json \
      --uncertainty-file /app/work/uncertainties.json --outline /app/work/outline.json \
      --final-deck /app/output/slides_v2.pptx --edit-log /app/output/edit_log.json \
      --versions /app/output/versions.json --diff-json /app/output/diff.json --diff-md /app/output/diff.md \
      --evidence-map /app/output/slides_v2_evidence_map.json --evidence-map-csv /app/output/slides_v2_evidence_map.csv \
      --render-json /app/output/preview_v2/render.json --migration-map /app/work/migration_map.json
  ```
  上面的三行针对“有编辑、最终版是 `slides_v2.pptx`/`preview_v2/slides_v2.pdf`”；若没有编辑，把 PDF 换成
  `/app/output/preview/slides.pdf`、deck 换成 `/app/output/slides.pptx`，并去掉 `--final-deck` 等编辑参数即可。
- **逐页看预览**：长标题、最密正文页、图片页、表格页、含中文/公式页。发现溢出就改 `outline.json` 或 `edits.json`，不要压字号硬塞、不要改模板。

## 5. 硬规则（不要绕过）

1. **不编造**：数字、单位、图号、结论只写论文/起始稿里有的；没报告就写 `论文未报告`。
2. **页页有证据锚**：除封面、章节、路线页外，每页 ≥1 条 `evidence`（`page` + 逐字 `quote`）；页脚可见。
3. **先大纲后建稿**：`outline_lint` 全 PASS 优先；不过时 `run.py` 仍会建 partial deck 并把问题记在 `selfcheck_lint`，交付前要修。
4. **模板优先**：不改母版/版式/主题字体与配色；`template_inheritance.json` 必须 PASS。
5. **改稿只走 `edit_deck.py`**：`edits.json` → `run.py`；被拒的编辑看 `edit_log.json`，别手工改 XML。
6. **备注不复述**：自动生成的 notes 与页面 3-gram 重合 ≤0.35；迁移页原备注允许保留（标 `notes_origin=source`）。
7. **每版留痕**：`versions.json`（sha256/页数/时间）、`diff.md`（before→after）、`edit_log.json`（applied/rejected）。
8. **如实记状态**：没有预览/模板/图片就 `partial` 并写明；不伪造基准分、不声称未做的检查通过。

## 6. 异常处理

- 缺 `python-pptx`：`pip install python-pptx`（1.0.2 验证）；装不上交 outline+lint，`result.status=partial`。
- 缺 `pdftotext`：`paper_ground.py` 自动回退 `pypdf`（不保留版面，记 `cannot_judge`）。
- PDF 扫描页/加密：记录不可读页；只对可读页建页并标注缺口。
- 模板缺 `PICTURE`/`TABLE` 版式：用内容版式 + 等比图/原生表，记 `cannot_judge`。
- 缺 Office 后端：见 §4；`result.render.unavailable_reason` 写明，不伪造预览。
- 页数超上限：改 `edits.json` 的 `drop_slide`/`move_slide`，或 `run.py --slide-limit N`；删页后 `--expected-slides` 自动对齐。
- 起始稿含 chart 对象：本页没有真实表格时，读 categories/series 转成原生可编辑表；转不了/截断记 `cannot_judge`，不伪造数据。
- 页数上限：只认 `slide_limit/max_slides/target_slide_count/...` 精确键，排除含 `source/original/input/start` 的键；`source_slide_count` 不会被当上限。

## 7. 文件与参考

- `scripts/`：`run.py`、`deck_ingest.py`、`paper_ground.py`、`outline_draft.py`、`outline_lint.py`、`pptx_probe.py`、
  `build_deck.py`、`edit_deck.py`、`diff_decks.py`、`render_deck.py`、`check_deck.py`、`layout_audit.py`、
  `render_check.py`、`template_inheritance.py`、`adopt_preview.py`、`finalize_result.py`。
- `reference.md`：判定、编辑不变量、字段、检查项、失败对照、local regression 详情。
- `assets/`：`outline_schema.json`、`edits_schema.json`、`style_budget.json`、`REFERENCE.md`（设计说明）。
- `examples/`：示例大纲、示例 edits、示例 diff、示例迁移大纲/映射、示例 result、版式报告、渲染核对、继承证明。
- 设计说明与效果：`SUBMISSION.md`；GitHub：`GITHUB_URL.txt`。

**示例均为接口说明（合成数据），不是官方案例、白板或平台得分。**
