---
name: evidence-anchored-paper-to-slides
description: 把论文 PDF + 模板/起始稿 + 受众/时长/页数约束，转成可编辑、可讲解、可追溯的学术汇报 PPT。先抽论文地面真值（页码化文本、图表题注、章节），再写页级大纲（每页 claim + 证据锚 + 讲稿备注），过证据闸门后按模板版式建 pptx，导出 PDF/PNG 预览、页级证据映射与 result.json。适用于"论文转学术 PPT / 组会或会议汇报 / 把论文或研究材料做成 slides / 按模板改稿"类任务。
---

# 论文转学术 PPT（证据锚定版）

把一篇论文（PDF）和给定约束（受众、时长、页数、模板或起始稿）变成一份**讲得清、查得到、改得动**的学术汇报。

本 Skill 的核心纪律：**页面上的每一句话、每个数字、每个图号，要么能在论文某一页找到，要么就不写。**

## 快速开始（两段式；默认保留手写大纲）

脚本都在本 Skill 目录的 `scripts/` 下。**用绝对路径调用**，不要假设当前目录在 `/app/work`：

```bash
SKILL=/skills/weekly-skill
if [ ! -f "$SKILL/scripts/run.py" ]; then
  SKILL=$(dirname "$(dirname "$(find /skills -name run.py 2>/dev/null | head -1)")")
fi

# 第 1 段：写安全骨架 result.json + 抽论文 ground；没有 outline 会提示 OUTLINE_REQUIRED
python3 "$SKILL/scripts/run.py"

# 读 /app/work/ground/paper_text.md 与 anchors.md，按下面 Step 2/3 写 /app/work/outline.json

# 第 2 段：复用 outline → 证据闸门 → 建稿 → 版式/继承/渲染核对 → result.json
python3 "$SKILL/scripts/run.py"
```

- 第 1 段看到 `OUTLINE_REQUIRED` 是预期：它说明还没有手写大纲，**不是最终失败**；`result.json` 此时记录 `material_missing` 和 `case_id`。
- 第 2 段**不会重新抽取/覆盖 `work/outline.json`**；按预览改完 outline 后原样重跑即可。
- 只有显式 `--fresh` 才会重建 `ground` 并重建**默认** `work/outline.json`（自动草稿，会覆盖手改；显式 `--outline` 仍保留）。**自动草稿只是脚手架，不能直接交**：必须按论文重写 claim/证据/备注；v1 拿到高分靠的是手写大纲。
- `case.json` 是**只读输入**：任何情况下都不要修改它；需要模板/论文路径就传 `--template`/`--deck`/`--pdf`。
- 零参数等价于 `--input /input --out /app/output --work /app/work`；退出码 0=已写出结果（即使 partial），3=输入缺失，4=抽稿失败，5=大纲缺失，7=建稿失败。

## 硬规则（不要绕过）

1. **不编造**：数字、单位、图号、结论只写论文里有的；论文没报告的写 `论文未报告`。
2. **页页有证据锚**：除封面、章节、路线页外，每页至少 1 条 `evidence`（`page` + 逐字 `quote`）。
3. **先大纲、后建稿**：先写 `outline.json` 并让 `outline_lint` 全 PASS 优先；lint 失败时 `run.py` 仍会建 partial 便于诊断，但交付前必须修，不能改检查器。
4. **模板优先**：给了模板/起始稿就用它自带的母版与版式；不改母版、不覆盖配色与页脚规则；模板示例页默认清空后重建。
5. **备注不复述**：`notes` 写"这页怎么讲、为什么、被问到怎么答"，不要抄页面文字；E5 会算 3-gram 重合。
6. **大纲默认不重抽**：改 `work/outline.json` 后原样重跑会复用；只有 `--fresh` 才重建默认 outline（显式 `--outline` 仍保留）。
7. **`case.json` 只读**：任何情况下不修改。

## 0. 先读输入（30 秒）

```bash
ls -la /input
cat /input/case.json
cat /input/task.md
cat environment/resources.yaml 2>/dev/null || true
```

记下：`case_id`、受众（audience）、时长（duration）、页数上限（slide count / limit）、模板/起始稿路径、`output_contract` 要求的字段与文件名。
**`case.json` 只读**。不要凭文件名猜角色：`$SKILL/scripts/run.py` 会按 case.json 的文件角色/标签、文件名与结构综合判断；判错时用 `--template` / `--deck` / `--pdf` 显式指定。

## 1. 抽论文地面真值（第一段 run.py 自动完成）

第 1 段 `run.py` 会调用 `paper_ground.py`，产出：

- `ground.json`：每页文本、`captions`（图/表题注及页码）、`sections`；
- `paper_text.md`：带 `<!-- page N -->` 的全文，**引用时从这里逐字复制**；
- `anchors.md`：候选锚点清单（题注 + 章节），先用它锁定主线证据。

本机没有 `pdftotext` 时会自动回退 `pypdf`（不保留版面，记 `cannot_judge`）；不要因为提示非零就放弃，先看 ground 是否可用。
只读 `anchors.md` 的标题不够，**必须回到 `paper_text.md` 读该页正文**再写 claim。

## 2. 写主线 mainline（各一句，决定页序）

```json
{"question": "...", "method": "...", "key_result": "...", "limitation": "..."}
```

判断标准：去掉任何一句，汇报就缺一块。`limitation` 从论文的 Limitation/Discussion 或失败案例分析里去取；没有就写"论文未明确讨论局限"。

## 3. 写页级大纲 `outline.json`

按 `assets/outline_schema.json`。页型与节奏建议（可按 case 的页数上限缩放）：

| 页型 type | 数量 | 要点 |
|---|---|---|
| `title` | 1 | 论文题目；claim 写一句话定位（含年份/来源） |
| `question` | 1 | 研究问题 + 现有做法的缺口 |
| `method` | 1–3 | 一张图/一个机制一页，claim 是"这套做法解决了什么" |
| `result` | 2–4 | 一组证据一页：数字+单位+对照条件 |
| `figure` | 0–2 | 论文图整页：caption 用原题注，`image` 填图片路径；没有图就删掉这页 |
| `table` | 0–1 | 只在论文确有表格时 |
| `limitation` | 1 | 边界与失败案例（必须有） |
| `summary` | 1 | 三句话带走：问题—方法—证据；可留一个开放问题 |

每页写：
- `claim`：可以念出来的一句话，不超过 1 行半；
- `bullets`：≤5 条，每条 ≤110 单位（汉字算 2，英文算 1）；
- `evidence`：`[{"page": 7, "kind": "text|figure|table|section", "ref": "Fig. 3 / Section 3.2", "quote": "逐字原文"}]`；
- `notes`：60–150 字，写讲法、过渡、被问到时的补充，**不要复读页面**。

**手写大纲是主路径**。如果时间确实不够，才用 `--fresh` 让脚本自动草稿（它按标题/证据/备注规则生成 8 页左右）；拿到草稿后仍必须补齐/改写主线、关键数字、图号与局限。

## 4. 跑第 2 段：证据闸门 → 建稿 → 自检 → 渲染 → result

```bash
python3 "$SKILL/scripts/run.py"
```

它依次自动做：

1. `outline_lint`：E1 引文逐字 / E2 数字可追溯 / E3 图号存在 / E4 claim+证据 / E5 备注不复述 / E6 密度 / E7 页数·主线；
2. `build_deck`：按模板版式建 **可编辑** `slides.pptx`，写页级证据映射/CSV 与备注；
3. `check_deck`（C1–C6）→ `layout_audit`（L1–L8）→ `template_inheritance`（模板母版/版式/主题字节对比）→ `render_check`（有 PDF 时）；
4. `finalize_result`：写 `result.json`（含真实契约值、来源、不确定性、状态）。

**lint 失败不会丢整册**：E1/E2 等报错时 `run.py` 仍会建出可打开的 partial `slides.pptx`，把 `outline_lint: FAIL` 和原因写进 `selfcheck`/`status_reasons`；交付前优先修到全 PASS。看 `/app/work/selfcheck_lint.json` 的 `errors` 回原文改 claim/引文/数字，不要改检查器。

**无 Office 后端时**：`status=partial`、`render.unavailable_reason="office_backend_not_found"`，不会假装有预览；这是如实记账。

## 5. 看 `result.json` 判断能不能交

- `case_id`（优先 case.json 的 `id`）；`status`（`success/partial/failed`）+ `status_reasons`；`stage`；`slide_count`。
- `artifacts`：`deck_pptx`、`preview_pdf/png`、`evidence_map_json/csv`、`outline`、`layout_report`、`render_check`、`template_inheritance`、`template_report`、`paper_pdf`、`template`/`starting_deck`；`sources` 在顶层。
- `selfcheck`：`outline_lint`、`quotes`（逐字引文）、`numbers`、`evidence_slides`、`check_deck`、`notes`、`layout_audit`、`render_check`、`template_inheritance`。
- `render`：`pdf`、`png[]`、`engine`、`unavailable_reason`；`uncertainty` 按 `material_missing/cannot_judge/run_failed` 三类分列。
- `output_contract`：**原样保留**；顶层 `deck`/`preview`/`required_files`/`missing_required_files`/`must_keep` 只填真实值（路径指向真实产物或 `null`，缺失清单如实列），**绝不把契约说明字符串抄到顶层**；认不出的键写 `null` 并进 `output_contract_notes`。契约要求的非默认 pptx/pdf 文件名会复制真实产物到对应路径。
- `must_keep`（有要求时）：论文页数、证据页、引文/数字核对、图表数、模板继承、渲染状态等结构化核对。
- 开跑即写 `status=partial` 的安全骨架 `result.json`（含 `case_id`）；子进程超时 240s（build 300s），避免外层 900s 耗尽后什么都没有。

`status` 用词要诚实：模板/预览/图片/检查缺了就 `partial` 并写明；只有 deck 建好、lint/check PASS、版面 severe=0、preview PDF 存在、render_check 无 error、（有模板时）继承字节不变，才保留 `success`。

## 6. 有 Office 渲染工具时接管（不重新建稿）

若 `result.render.pdf` 为空、但环境里有外部 Office 渲染工具（如 office-renderer / document_render）：先用它把 `/app/output/slides.pptx` 导出到 `/app/output/preview/slides.pdf`（可选逐页 PNG），然后**只按下面三行恢复**；**不要重跑 `run.py` 或 `build_deck.py`**，否则会覆盖刚登记的预览：

```bash
python3 "$SKILL/scripts/adopt_preview.py" --result /app/output/result.json \
  --pdf /app/output/preview/slides.pdf --png-dir /app/output/preview --engine-label <工具名>
python3 "$SKILL/scripts/render_check.py" --deck /app/output/slides.pptx \
  --pdf /app/output/preview/slides.pdf --out /app/output/render_check.json
python3 "$SKILL/scripts/finalize_result.py" --result /app/output/result.json \
  --case /input/case.json --sources /app/work/sources.json --uncertainty-file /app/work/uncertainties.json \
  --outline /app/work/outline.json --lint /app/work/selfcheck_lint.json --check /app/work/selfcheck_check.json \
  --layout /app/output/layout_report.json --render-check /app/output/render_check.json \
  --inheritance /app/output/template_inheritance.json --template-report /app/output/template_report.json \
  --ground /app/work/ground/ground.json
```

- 渲染工具输出文件名不是 `preview/slides.pdf` 时，把第一/二行路径换成真实文件。
- 没有模板/基底时，最后一行可去掉 `--template-report`；没有 `inherit_out` 时去掉 `--inheritance`。参数名以 `finalize_result.py --help` 为准。
- `status` 可能因 `pypdf` 回退等 `cannot_judge` 仍为 `partial`，这是诚实状态；预览已真实登记，不要为了升 `success` 删不确定性。

## 7. 密度与版面预算（脚本强制）

- bullets ≤ 5；单条 ≤ 110 单位；正文（claim+bullets）合计 ≤ 380 单位；标题 ≤ 46 单位（汉字=2，英文=1）。
- 一页只讲一个主张；claim 不是标题的重复，而是"结论句"。
- 图页：`caption` 用论文原题注（截断到一行），`evidence.ref` 写 `Figure N`，页脚自动写页码。
- 模板有 `TITLE+BODY` / `TITLE+PICTURE` / `TITLE+TABLE` 版式就优先用它们；模板自带示例页默认清空后重建（母版/版式/主题不动）。

## 8. 异常处理（先写进 `result.json` 的 uncertainty，再继续）

| 情况 | 处置 |
|---|---|
| 没有 `pdftotext` | `paper_ground.py` 自动回退 `pypdf`（不保留版面，记 `cannot_judge`）；引用页码仍需人工核对 |
| PDF 加密 / 扫描件（抽不出字） | 记录不可读页；只对可读页建页并标注缺口，不编造文字 |
| 找不到图号/题注 | `ref` 改成 `p<页码> Section X`，不要编 "Fig. N" |
| 模板没有对应版式 | `build_deck.py` 自动退化（文本框 / 图片加在内容区）；`pptx_probe.py` 里看版式清单 |
| 页数上限不够 | 合并 result 页、删 figure 页；保留 question / method / limitation / summary |
| 没有 Office 后端 | 见第 6 节；`status=partial`，用三行登记外部预览，不重跑建稿 |
| lint 不过 | 仍会产出 partial pptx；按 `selfcheck_lint.errors` 修 claim/引文/数字后重跑 |
| 大纲缺失 | 第 1 段会提示 `OUTLINE_REQUIRED`；按 Step 2/3 写 `/app/work/outline.json`，或显式 `--fresh` 生成草稿 |
| 缺 python-pptx | `pip install python-pptx`；装不上交 outline+证据映射，`status=partial` |
| 字体缺失/乱码 | 模板用主题字体时不改字体名；换机预览用 LibreOffice 生成 PDF 来锁定字形 |

## 9. 交付清单

- `outline.json`（页级大纲，含 claim/bullets/evidence/notes）
- `slides.pptx`（可编辑；按模板母版）
- `preview/slides.pdf` 与 `preview/slide-*.png`（渲染预览，若有 Office/外部工具）
- `slides_evidence_map.json` / `.csv`（页级证据映射）
- `layout_report.json`、`render_check.json`、`template_inheritance.json`、`template_report.json`
- `result.json`（状态、产物、自检、来源、不确定性、变更记录、契约真值）
- `work/selfcheck_lint.json`、`work/selfcheck_check.json`

单步调试命令、字段细节与失败对照见 `assets/REFERENCE.md`；**不要每轮把所有检查逐条重跑**，以 `run.py` 一次跑完为准。

## 10. 自查清单（交付前逐条打勾）

- [ ] 每页 claim 是一句"结论"，不是标题改写？
- [ ] 每个数字都能在 `paper_text.md` 里搜到？每个 `Fig./Figure/Table N` 都在题注清单里？
- [ ] `outline_lint` 与 `check_deck` 都 PASS（或已记录 partial 原因）？
- [ ] 模板母版/配色未改？`pptx` 能打开、能编辑、有备注？
- [ ] 有渲染后端时 PDF/PNG 真的生成了，`render_check` 无 error？
- [ ] `result.json` 有 `case_id`（含 `id` 回退）、`status`、真实产物路径、uncertainty？
- [ ] 顶层契约字段是真实路径/`null`，不是说明文案？改过 outline 后重跑没有被覆盖？
- [ ] `case.json` 没有被修改？
