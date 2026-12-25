---
name: template-faithful-academic-slides
description: 把已有学术演示稿或论文材料套进给定 PPT 模板/按模板重建：真实继承母版、版式、主题字体与主题色，保留图片等比、原生表格、讲稿备注与页级证据，做版面体检、PDF/PNG 渲染核对与模板继承证明，产出可编辑 pptx 和可复核 result.json。用于"学术 PPT 模板与格式适配 / 迁移已有 deck 到新模板 / 按模板出稿 / 版式约束与批量一致性"类任务。
---

# 学术 PPT 模板与格式适配（迁移 / 按模板出稿）

把**已有起始稿或论文材料**套进**给定模板**（母版、版式、占位符、主题字体与配色、页脚规则），
产出可编辑、可讲解、可复核的学术汇报。核心是三件事：模板有没有被真实继承、内容/图表/数字对不对、导出渲染能不能复核。

## 快速开始（一条命令）

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name run.py
python3 $SKILL/scripts/run.py       # 自动读 /input，产物写到 /app/output 与 /app/work
```

零参数等价于 `--input /input --out /app/output --work /app/work`。`run.py` 会自动识别三类输入：

- **目标模板**（template/模板）：提供母版/版式/主题；已有示例页会先清空再重建（数量记入 `change_log`，`--keep-template-slides` 可保留）。
- **起始稿**（starting deck/起始稿）：已有页、图片、表格、备注、页号的来源 → 走 **migrate** 路线。
- **论文 PDF**（paper）：没有起始稿时 → 走 **generate** 路线，从论文地面真值起草大纲。

有起始稿时**优先 migrate**：起始稿提供版式基础、图片/表格/备注与组织线索；
**论文 PDF 与 `task.md` 是科学事实金标准**——首轮 `run.py` 后必须对照论文核查主线、关键数字、图号与限制；
起始稿缺漏/过时的页面，改 `/app/work/outline.json` 补论文证据后重跑（配合第 4 节的“不覆盖修改”）。
显式指定路线用 `--mode migrate|generate`。

产物（`/app/output`）：
`slides.pptx`、`slides_evidence_map.json/.csv`、`layout_report.json`、`preview/*.pdf|png`（有渲染后端时）、
`template_report.json`、`render_check.json`、`template_inheritance.json`、`result.json`；中间件在 `/app/work`：
`outline.json`、`migration_map.json`、`source_notes.json`、`ground*/`、`sources.json`、`uncertainties.json`。

## 1. 先读输入（30 秒）

```bash
find /input -maxdepth 3 -type f -print
cat /input/case.json; cat /input/task.md
cat environment/resources.yaml 2>/dev/null || true
```

记下：`case_id`、受众/时长/页数上限、模板与起始稿分别是哪个文件、`output_contract` 的字段与文件名。
**按 case.json/task.md 的受众、时长、页数上限调整讲解详略与 notes 长度**，不要只把 audience 写进 outline 元数据。
**不要凭文件名猜角色**——`run.py` 会按 case.json 的文件角色/同级标签、文件名、结构（内容页 vs 版式数）综合判断，
并把判据写进 `result.sources.discovered`。角色判错时用 `--template` / `--deck` / `--pdf` 显式指定后重跑。

## 2. 跑完整流程

```bash
python3 $SKILL/scripts/run.py
# 或显式指定：
python3 $SKILL/scripts/run.py --template /input/target.pptx --deck /input/start.pptx
python3 $SKILL/scripts/run.py --mode generate --pdf /input/paper.pdf --template /input/target.pptx
# 重新生成大纲（忽略 work/ 下旧文件）：
python3 $SKILL/scripts/run.py --fresh
```

`run.py` 依次做：角色判定 →（migrate）`deck_ingest` 读起始稿 /（generate）`paper_ground`+`outline_draft` →
`outline_lint` 证据闸门 → `build_deck` 按模板重建 + 真实渲染 → `check_deck` → `layout_audit` →
`template_inheritance` → `render_check` → `finalize_result`。

**migrate 做了什么**：逐页保留标题/正文/备注/图片/表格，图片原样写到 `work/assets/`，表格重建为原生可编辑表；
超出密度预算的文字移入 notes（不删除）；每页 `evidence` 默认用起始稿该页的逐字文本，页脚显示"起始稿 pN"；
`work/migration_map.json` 记录源页→新页、原版式、图片/表格、被删页及原因。
若输入里还有论文 PDF，`run.py` 会额外抽 `work/ground_paper/ground.json`；Agent 可用
`{"source": "paper", "page": 论文页码, "quote": "论文逐字句"}` 的方式把论文主结论/关键数字补进或更正起始稿
（`outline_lint --paper-ground` 会按论文页核验）。
**generate 做了什么**：从 PDF 抽页码化文本/题注/章节 → 自动起草 claim+逐字引文+讲法备注 → 同一套闸门与建稿。

## 3. 看 result.json 判断能不能交

| 字段 | 看什么 |
|---|---|
| `status` | `success` 只在 deck 建好 + lint/check PASS + layout severe=0 + preview PDF 存在 + render_check 无 error +（有模板时）继承字节不变时保留；否则 `partial`，失败 `failed` |
| `status_reasons` | 为什么降级；`uncertainty` 按 `material_missing/cannot_judge/run_failed` 三类分列 |
| `selfcheck` | lint/check/layout/render/继承的 PASS/FAIL 与计数 |
| `render` | `pdf`、`png`、`engine`、`unavailable_reason`；没有后端时不会假装 |
| `sources` | 角色判定、输入哈希、渲染后端、依赖版本 |
| `output_contract` | case.json 的原契约；顶层 `deck/preview/required_files/missing_required_files/must_keep` 是真实值（没有就 `null`/缺失清单），不再抄契约说明文案 |

## 4. 有渲染后端时：逐页看预览

- `preview/slides.pdf` 与 `preview/slide-*.png` 是真实导出。**至少逐页看**：长标题、最密正文页、图片页、表格页、含中文/公式页。
- 发现溢出/遮挡/图片被裁：先改 `/app/work/outline.json` 的 claim/bullets（删到密度预算内、把细节移到 notes），
  再原样重跑 `python3 $SKILL/scripts/run.py`（不要调大字号硬塞、不要改模板母版）。
- **改 `work/outline.json` 后原样重跑会复用它，不会覆盖**；要重新从起始稿抽取必须显式加 `--fresh`。
  migrate 且 outline 已存在时，`run.py` 只把 `deck_ingest` 的临时输出写到 `work/_ingest_regen.json` 来生成 ground/assets，保留你改过的 outline。
- **首轮后对照论文**：若输入有论文 PDF，`run.py` 会另抽 `work/ground_paper/ground.json`；起始稿缺漏/过时的页，
  在 `outline.json` 里用 `{"source":"paper","page":论文页码,"quote":"论文逐字句"}` 补/改证据，再原样重跑；
  `outline_lint --paper-ground` 与 `check_deck --paper-ground` 会同时搜论文 ground。
- 后端查找顺序：`OFFICE_RENDERER` / `SOFFICE_PATH` 环境变量 → PATH 的 `soffice/libreoffice/lowriter/unoconv` → 常见安装路径。
  找不到时 `render.unavailable_reason="office_backend_not_found"`、`status=partial`；**不得声称导出过 PDF**。
- 若环境把 office 渲染器暴露为自定义命令，设 `OFFICE_RENDERER=/path/to/that-command` 后重跑。
- 若 `result.render.pdf` 为空、但 `environment/resources.yaml` 里有别的 Office 渲染工具（如 office-renderer / document_render）：
  先用它把 `/app/output/slides.pptx` 导出到 `/app/output/preview/slides.pdf`（可选逐页 PNG），然后**只按下面三行恢复**；
  **不要重跑 `run.py` 或 `build_deck.py`**，否则会把刚登记的预览/结果覆盖掉：
  ```bash
  python3 $SKILL/scripts/adopt_preview.py --result /app/output/result.json \
      --pdf /app/output/preview/slides.pdf --png-dir /app/output/preview --engine-label <工具名>
  python3 $SKILL/scripts/render_check.py --deck /app/output/slides.pptx \
      --pdf /app/output/preview/slides.pdf --out /app/output/render_check.json
  python3 $SKILL/scripts/finalize_result.py --result /app/output/result.json \
      --lint /app/work/selfcheck_lint.json --check /app/work/selfcheck_check.json \
      --layout /app/output/layout_report.json --render-check /app/output/render_check.json \
      --inheritance /app/output/template_inheritance.json --template-report /app/output/template_report.json \
      --case /input/case.json --sources /app/work/sources.json \
      --uncertainty-file /app/work/uncertainties.json --outline /app/work/outline.json \
      --migration-map /app/work/migration_map.json
  ```

## 5. 改大纲后如何单步重跑（可选）

> 手动跑 `deck_ingest.py` 会重写 `outline.json`；要保留手工修改，直接重跑 `run.py`（它会复用 outline），
> 只有确定要从起始稿重新抽取时才用第 1 行。若输入含论文 PDF，`outline_lint`/`check_deck` 额外加
> `--paper-ground /app/work/ground_paper/ground.json`。

```bash
python3 $SKILL/scripts/deck_ingest.py --deck /input/start.pptx --out /app/work/outline.json \
  --ground /app/work/ground_deck/ground.json --asset-dir /app/work/assets \
  --map /app/work/migration_map.json --case /input/case.json
python3 $SKILL/scripts/outline_lint.py --outline /app/work/outline.json \
  --ground /app/work/ground_deck/ground.json --paper-ground /app/work/ground_paper/ground.json \
  --out /app/work/selfcheck_lint.json
python3 $SKILL/scripts/build_deck.py --outline /app/work/outline.json \
  --ground /app/work/ground_deck/ground.json --out /app/output/slides.pptx \
  --template /input/target.pptx --preview-dir /app/output/preview \
  --result /app/output/result.json --case /input/case.json
python3 $SKILL/scripts/check_deck.py --deck /app/output/slides.pptx --outline /app/work/outline.json \
  --ground /app/work/ground_deck/ground.json --paper-ground /app/work/ground_paper/ground.json \
  --out /app/work/selfcheck_check.json \
  --preview-dir /app/output/preview --evidence-map /app/output/slides_evidence_map.json
python3 $SKILL/scripts/layout_audit.py --deck /app/output/slides.pptx \
  --out /app/output/layout_report.json --template /input/target.pptx
python3 $SKILL/scripts/render_check.py --deck /app/output/slides.pptx \
  --pdf /app/output/preview/slides.pdf --out /app/output/render_check.json
python3 $SKILL/scripts/template_inheritance.py --template /input/target.pptx \
  --deck /app/output/slides.pptx --out /app/output/template_inheritance.json
python3 $SKILL/scripts/finalize_result.py --result /app/output/result.json \
  --lint /app/work/selfcheck_lint.json --check /app/work/selfcheck_check.json \
  --layout /app/output/layout_report.json --render-check /app/output/render_check.json \
  --inheritance /app/output/template_inheritance.json --case /input/case.json \
  --sources /app/work/sources.json --uncertainty-file /app/work/uncertainties.json \
  --migration-map /app/work/migration_map.json
```

`outline.json` 每页：`{id, type, title, claim, bullets[], evidence[{page,quote,ref,kind}], notes, source?}`；
迁移页另有 `source.{deck,slide,layout,source_title}`。证据闸门规则见 `reference.md` 第 6 节。

## 6. 硬规则（不要绕过）

1. **不编造**：数字、单位、图号、结论只写输入材料里有的；没有就写"材料未报告"。
2. **模板优先**：不改母版/版式/主题字体/主题色；内容只往占位符里填。`template_inheritance.json` 必须 PASS。
3. **论文是科学事实金标准**：起始稿提供版式基础、图片/表格/备注与组织线索；论文 PDF 与 `task.md` 才是数字、图号、结论的依据。
   有论文时首轮后必须对照论文核查主线/数字/图号/限制；缺漏或过时页用 `source:"paper"` 证据补/改后重跑；删除页必须留清单。
4. **证据可回溯**：除封面/章节/路线页外，每页 ≥1 条 `evidence`（`page` + 逐字 `quote`）；数字能回溯。
   自动生成的备注不复述页面（3-gram ≤0.35）；迁移页保留的起始稿原备注允许重合（`source.notes_origin="source"`），
   `outline_lint`/`check_deck` 会把这种重合记为 warning 而不是错误。
5. **密度预算**：≤5 条 bullet、单条 ≤110 单位、正文合计 ≤380 单位（汉字=2，英文=1）；超了移 notes，不压字号硬塞。
6. **体检先于交付**：`outline_lint` 全 PASS 优先；不过时 `run.py` 仍会建 partial deck 并把问题记在 `selfcheck_lint`，
   交付前要修；`layout_audit` severe=0、`check_deck` C1–C6 尽量 PASS。
7. **如实记状态**：没有渲染后端就写 `partial` + 原因；不伪造基准分、不声称未做的检查通过。

## 7. 异常处理

- 缺 `python-pptx`：`pip install python-pptx`（1.0.2 验证）；装不上就交 outline+lint 并在 result 里 `partial`。
- 缺 `pdftotext`：`paper_ground` 自动回退 `pypdf`（不保留版面，已记 `cannot_judge`）。
- 缺 Office 后端：见第 4 节；`result.render.unavailable_reason` 写明。
- 模板缺 `PICTURE`/`TABLE` 版式：用内容版式 + 等比图/原生表，记 `cannot_judge`。
- 起始稿含 chart 对象：尝试把 chart 的 categories/series 转成原生可编辑表（本页没有真实表格时）；转不了/截断记 `cannot_judge`，不伪造数据。
- 图表/表格超行超列：截断并写 notes 与 `cannot_judge`；源文件不改。
- 页数超上限：按 section/agenda → 尾部内容删除，清单在 `migration_map.json` 的 `dropped`。

## 8. 文件与参考

- `scripts/`：`run.py`、`deck_ingest.py`、`paper_ground.py`、`outline_draft.py`、`outline_lint.py`、`pptx_probe.py`、
  `build_deck.py`、`check_deck.py`、`layout_audit.py`、`render_check.py`、`template_inheritance.py`、
  `adopt_preview.py`、`finalize_result.py`。
- `reference.md`：判据、字段、检查项、失败对照、local regression 详情。
- `assets/`：`outline_schema.json`、`style_budget.json`、`REFERENCE.md`（设计说明）。
- `examples/`：示例 outline / result / layout_report / migration outline / render_check / inheritance。
- 设计说明与效果：`SUBMISSION.md`；GitHub：`GITHUB_URL.txt`。

**示例均为接口说明（合成数据），不是官方案例、白板或平台得分。**
