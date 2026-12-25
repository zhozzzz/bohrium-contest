# 方法参考（v3）：学术 PPT 模板与格式适配

给"想复用/想改"的人看：输入怎么判、两条路线各做什么、失败模式怎么被拦住。**SKILL.md 是入口，本文是细节。**

## 1. 三类输入对象

| 对象 | 角色 | 判据（`run.py` 的优先级） |
|---|---|---|
| 目标模板 | 母版/版式/主题字体/主题色/占位符的来源 | 显式 `--template` → case.json 的 template/模板/target 键或同级标签 → 文件名含 template/模板 → 多文件时占位符/版式多而内容页少的那份 |
| 起始稿 | 已有页、图片、表格、讲稿备注、页号来源 | 显式 `--deck` → case.json 的 deck/slide/starting/起始/原稿 键或同级标签 → 唯一/内容页≥2 的 pptx |
| 论文 PDF | 没有起始稿时，页级事实与逐字引文的来源 | 显式 `--pdf` → case.json 的 paper/pdf/论文键 → 体积最大的 PDF |

- 同一份 pptx 同时像模板和起始稿时：有 PDF 且不是显式 `migrate` → 当模板；否则当起始稿（复用它的母版，不再另找模板）。
- 目录里有多份 pptx 时，`run.py` 会把模板/起始稿的角色和判据写进 `result.sources.discovered`，便于复核。
- 不按领域标签补造内容；材料缺失、抽取失败、渲染失败分别写入 `uncertainty` 的 `material_missing` / `cannot_judge` / `run_failed`。

## 2. 路线选择

```
有起始稿（内容页 ≥2） ──► migrate：起始稿 → outline.json → 目标模板重建
否则有 PDF            ──► generate：PDF → ground → outline_draft → 目标模板重建
都没有                ──► 写 failed result.json（material_missing），退出 3
```

`--mode migrate|generate|auto` 可强制；`--fresh` 重做 ground/outline；`--no-draft` 要求 outline 已存在。

- **已改的默认 outline 不会被覆盖**：`work/outline.json` 存在且没加 `--fresh` 时，migrate 只让 `deck_ingest` 把临时结果写到
  `work/_ingest_regen.json` 来生成 ground/assets，保留用户 outline；加 `--fresh` 才重新抽取。
- **lint 失败不再丢整册**：`outline_lint` 报错时 `run.py` 仍继续建稿，`finalize_result` 会把 `outline_lint: FAIL` 与原因写进
  `selfcheck`/`status_reasons`，输出可打开的 partial `slides.pptx`。
- **迁移 + 论文**：有论文 PDF 时 migrate 路线额外抽 `work/ground_paper/ground.json`；`outline_lint --paper-ground` 与
  `check_deck --paper-ground` 同时搜论文 ground；evidence 里 `source="paper"` 的条目按论文页核验，其余按起始稿 ground。

## 3. migrate：起始稿怎么读成大纲（`deck_ingest.py`）

逐页读取（只读源文件，不改它）：

- 标题：title 占位符；无标题时退回首段/图页编号，并记 `source.source_title`。
- 正文：非标题、非页脚/日期/页码的文本框按位置排序；首段 → `claim`，其余 → `bullets`。
- 图片：所有图片对象**原样**写到 `work/assets/slideNN_imgK.*`（同图按 sha256 去重），outline 用相对路径；`source.images` 记录全部；多图走 `images[]`，`build_deck.py` 在正文区等比排 1×N 或 2×N 网格。
- 表格：取第一张表，前 12 行 × 前 8 列上页，其余行/列写进 notes 与 `uncertainty`；表格是原生可编辑表。
- 图表对象（chart）：本页没有真实表格时，读 `chart` 的 categories/series 转成原生可编辑表（截断仍写 notes/uncertainty）；转不了才只留来源记录，不伪造数据。
- 备注：**原备注始终保留**并在 `source.notes_origin="source"` 标明；与页面文字 3-gram 重合 >0.35 时 `outline_lint`/`check_deck` 只记 warning（这是起始稿讲稿，不是自动生成复述）。原备注全文另存 `work/source_notes.json`；自动生成页的备注仍须 ≤0.35。
- 密度：claim 最多 120 单位、每条 bullet ≤110、≤5 条、正文合计 ≤380；**超出的文字不删，移入 notes**（`主张续：` / `要点续：` / `超出密度预算：`）。
- 来源定位：每页 `source = {deck, slide, layout, source_title, notes_origin}`；`evidence` 用该页逐字文本（≥12 字符），`page` 是起始稿页号，`ref="起始稿"`。
- ground：以起始稿页为 page 的 `ground.json`，供 `outline_lint` 做逐字回查和数字可追溯。
- 页数上限：`--slide-limit` 或 case.json 的精确键 `slide_limit/max_slides/max_slide_count/target_slide_count/target_slides/slides_max/max_pages/page_limit/slide_count`（排除含 `source/original/input/start` 的键）；超出时按 section/agenda → 尾部内容 删除，删除清单写 `work/migration_map.json` 的 `dropped` 与 `uncertainty`（不静默）。
- `work/migration_map.json`：源页 → 新页、版本 layout、图片、表格、删除原因，用于逐页核对。
- **论文事实源**：有论文 PDF 时额外生成 `work/ground_paper/ground.json`；起始稿缺漏/过时的页可用 `evidence.source="paper"`（论文页码 + 逐字 quote）更正，`outline_lint --paper-ground` 按论文页核验。

## 4. generate：论文怎么变成大纲

- `paper_ground.py`：优先 `pdftotext -layout`；没有 PDF 文本后端时回退 `pypdf`（不保留版面，写 uncertainty）。输出页码化 `ground.json`、`paper_text.md`、`anchors.md`。
- `outline_draft.py`：按 `问题—方法—结果—局限—小结` 取原文整句（≥60 字符、不含 Fig./Table/URL 等），每页 claim + 逐字 quote + 中文讲法备注；标题/claim/bullets 的截断按 lint 的**单位**口径（汉字=2，英文=1），不会把英文单词切半。
- 只从原文取数字；E2 数字可追溯、E3 图号存在、E5 备注不复述都在 `outline_lint.py` 里硬拦。

## 5. 按目标模板重建（`build_deck.py`）

- **先保留版式名**：起始稿页的 `source.layout` 若在目标模板中存在且占位符类型够用，就用它；否则按占位符类型打分挑（`TITLE`→标题、`TITLE+BODY`→内容、`TITLE+PICTURE`→图、`TITLE+TABLE`→表；多余占位符扣分）。
- **模板已有示例页**：默认先清空再重建（删了多少页写进 `change_log`）；`--keep-template-slides` 可保留。母版、版式、主题部件不动。
- **图片**：单图先进 `PICTURE` 占位符，取消 `insert_picture` 的裁切并等比收进占位符框（居中留白）；无占位符/多图则在正文区等比排网格。不拉伸、不裁掉坐标轴。
- **表格**：优先用 TABLE 占位符几何（删占位符后在该框内建原生表）；无则放在正文区。表头 12pt 加粗、表体 11pt，行高/列宽按框均分。
- **图片页/表页**：claim 缩到顶部一条灰字，给图/表腾位置；题注 `FIG_CAPTION`、证据页脚 `EVIDENCE_FOOTER`（右下，统一几何）。
- **正文**：claim 加粗为第一段、bullets 一级缩进；字号 20/18/16pt 随要点数递减；不显式写字体名（继承主题）。
- **渲染**：`--preview-dir` 下用真实 Office 后端导出 PDF，再优先 `pdftoppm`、否则 PyMuPDF 出逐页 PNG；后端查找顺序：`OFFICE_RENDERER`/`SOFFICE_PATH` → PATH 的 `soffice/libreoffice/lowriter/unoconv` → 常见安装路径。找不到就写 `render.unavailable_reason`，**不假装渲染过**。
- 结果：`slides.pptx`、`slides_evidence_map.json/.csv`、`result.json`（含 `render`、`deck_sha256`、`slide_size_in`、`slide_count`、`uncertainty`），`preview/` 下 PDF/PNG。

## 6. 检查与证明

| 脚本 | 检查 | 失败时 |
|---|---|---|
| `outline_lint.py` | E1 quote 逐字回查（`--paper-ground` 时 `source=paper` 按论文页）；E2 数字可追溯（合并论文全文）；E3 图号存在（题注白名单合并论文）；E4 claim+证据；E5 notes 不复述（3-gram ≤0.35；迁移页 `notes_origin=source` 记 warning）；E6 密度；E7 页数/主线四字段 | 退出 4；`run.py` 仍建 partial deck，问题记进 `selfcheck`/`status_reasons` |
| `check_deck.py` | C1 可打开/页数；C2 每页标题+notes；C3 无残留占位符；C4 可见数字可追溯（`--paper-ground` 时合并论文全文）；C5 notes 复核；C6 密度/页数上限；C7 预览与映射文件（warning） | 退出 4，result 降 partial |
| `layout_audit.py` | L1 越界、L2 图片变形、L3 溢出风险、L4 残留占位符、L5 字号阶梯、L6 页脚一致、L7 显式字体、L8 版式名不在模板 | severe（L1/L2/L4）>0 退出 5 |
| `render_check.py` | R1 PDF 页数=deck 页数；R2 每页标题能在 PDF 文本里找到；R3 PDF 字体 vs 主题字体（列出可能替换）；R4 有图页的 XObject 图片计数；R5 无文本页提示 | 页数不匹配/PDF 不可读退出 5；其余 warning |
| `template_inheritance.py` | 模板的 `ppt/slideMasters|slideLayouts|theme|notesMasters` 逐字节 sha256 对比，列 missing/changed/added；画布尺寸；用到的版式是否来自模板 | changed/missing 非空退出 5 |
| `adopt_preview.py` | 把外部 Office 工具导出的 PDF/PNG 登记进 `result.json`（用于 `build_deck` 找不到 soffice 但 Harness 有渲染工具的情况） | 更新 `render`、`artifacts.preview_*`，去掉"缺预览"的 run_failed |

`render_check` 的 R2/R3/R4 是"提示"：PDF 文本抽取可能受字体/编码影响；有 warning 不等于渲染失败，但要在交付说明里写明人工复核点。

## 7. `result.json` 字段与状态

- `case_id`：从 case.json 的 `case_id/caseId/caseID`、顶层 `id`、`case` 子对象依次取；完全缺失时写 `null` 并记 `material_missing`。最终 `finalize_result` 会优先采用 case.json 的 id（避免 build_deck 用 PDF 文件名的回退值覆盖）。
- `stage`：运行初期先写一份安全骨架 `result.json`（`status=partial`、`artifacts` 为空），之后 outline / deck 阶段增量更新；超时早失败也不会什么都没有。
- `status`：`success` 只在"deck 建好 + lint/check PASS + layout severe=0 + preview PDF 存在 + render_check 无 error +（给了模板时）继承字节不变"时保留；否则 `partial`，失败 `failed`。`status_reasons` 列出降级原因。
- `selfcheck`：lint/check/layout/render/inheritance 的 PASS/FAIL 与计数。
- `render`：`pdf`、`png[]`、`engine`、`engine_version`、`unavailable_reason`、`page_count`、`pdf_sha256`。
- `artifacts`：deck、preview、evidence map、outline、template、starting_deck、migration_map、template_report、layout_report、render_check、template_inheritance。
- `sources`：模式、角色判定过程、每个输入的角色/路径/字节/sha256、渲染后端、依赖版本。
- `uncertainty`：`[{category, detail}]`，category ∈ `material_missing|cannot_judge|run_failed`；另有 `uncertainty_by_category` 方便评审直接看。
- `change_log`：每步 rc、模板示例页清理、渲染原因、来源判定等。
- `output_contract`：case.json 里有就原样保存；顶层只填真实值：`deck`（相对 /app/output 的真实 pptx 路径）、`preview`（真实 PDF 相对路径，没有就 `null`）、`required_files`（实际存在的必需文件）、`missing_required_files`、`must_keep`（结构化核对：源页数/源图/源表/备注页/证据页/迁移映射路径）。契约要求的 pptx/pdf 文件名不是默认名时，`finalize_result` 会把真实产物复制到契约路径；**绝不把契约里的说明文案当结果值**，未知键没有真实值就填 `null` 并记 `cannot_judge`。

## 8. 失败/降级对照

| 情况 | 处置 |
|---|---|
| 模板缺 `TITLE+BODY` 版式 | 用 `TITLE` 版式 + `BODY_FALLBACK` 文本框；记 `cannot_judge` |
| 模板缺 `PICTURE`/`TABLE` 版式 | 用内容版式 + 等比图/原生表；记 uncertainty |
| 起始稿有旧页 | 保留/复用其母版，清空旧页后按大纲重建；清理数量写 `change_log` |
| 模板有示例页 | 默认清空（`--keep-template-slides` 可保留）；记 `change_log` |
| 缺 python-pptx | 交 outline+lint，`status=partial`，写明 `pip install python-pptx` |
| 无 pdftotext | 回退 pypdf；版面丢失记 `cannot_judge` |
| 无 Office 后端 | `render.unavailable_reason="office_backend_not_found"`，`run_failed`，不声称出过预览 |
| 图片/表格超预算 | 移入 notes/记录未上页行数，`cannot_judge`；不删除源文件记录 |
| 页数超上限 | 按 section/agenda → 尾部内容删除，清单入 `migration_map.json` 与 uncertainty |
| PDF 扫描页/加密 | 记录不可读页；只对可读页建页并在 uncertainty 说明 |
| `outline_lint` 失败 | 仍继续 `build_deck`，产可打开 partial `slides.pptx`；lint errors 进 `selfcheck`/`status_reasons` |
| 改过 `work/outline.json` 后重跑 | 默认复用，不被 deck_ingest 覆盖；要重新抽取必须 `--fresh` |
| 契约要求非默认 pptx/pdf 文件名 | 把真实产物复制到 `required_files` 的路径；缺的列 `missing_required_files`；不造空文件、不抄说明文案 |
| 页数上限键里有 `source_slide_count` | 只认 `slide_limit/max_slides/target_*` 等精确键，排除 source/original/input/start |
| 角色文件名/键名混淆 | 精确键名 → 角色标签 → 文件名 → 结构指标；`target`/`source` 单词只作弱提示 |
| 起始稿含原生 chart | 本页无真实表格时转成原生可编辑表；截断/转不了记 `cannot_judge` |
| 只有外部 office-renderer | 不把它当已探测到的后端；按 `SKILL.md` 三行 `adopt_preview → render_check → finalize_result` 恢复，不重跑 `run.py` |

## 9. 本地回归

`test_v3/`（不随包提交）里用合成材料跑了：

- 迁移（模板+起始稿，8 页，含图片页/表格页/章节页）→ 8 页、图片 1、表格 1、notes 8/8、lint PASS、check PASS、layout severe=0、继承 PASS；
- 生成（合成 PDF+模板）→ 8 页、lint PASS、check PASS；
- 中文迁移（6 页中文起始稿+模板）→ 6 页、图片 1、表格 1、lint PASS（quotes 5/5、numbers 3/3）、check PASS（numbers 9/9）、layout severe=0、继承 PASS；中文短标题页的证据自动回退到 notes；
- 只有起始稿（复用自身母版）、文件名无角色线索（结构判角色）、模板带 2 张示例页（清空后 8 页）、`slide_limit=5`（删除 3 页并留清单）均按预期；
- 本机没有真实 Office，渲染分支用测试替身（明确标注不是渲染证据）验证了 `build_deck → render_check` 的代码路径；真实环境会用 `soffice/libreoffice` 导出。没有渲染后端时 `status=partial` 并写原因。
- **12-25 返修回归**：
  - A1：手工改默认 outline 的 claim → 原命令重跑，修改保留；加 `--fresh` 才重新抽取；
  - A2：`case.json` 只有 `id=abc-123` + 自定义 `required_files`（含 `deck.pptx` 与缺失的 `preview/slides.pdf`）→ `case_id=abc-123`、`deck="deck.pptx"` 且文件真实存在、`preview=null`、`missing_required_files=["preview/slides.pdf"]`、`must_keep` 为结构化核对；
  - A3：人为把 `source="paper"` 引文改错 → `outline_lint FAIL`，仍产出可打开 `slides.pptx`、`status=partial`、`status_reasons` 记录 E1；
  - A4：迁移 + 论文 PDF → `work/ground_paper/ground.json` 生成；加正确 `source="paper"` 证据 → `paper_quotes=1/1` lint PASS；改错 → E1 报 `(paper)` 并仍建 partial pptx；
  - B1：`source_slide_count=6` + `slide_limit=8` + 8 页起始稿 → 仍 8 页；
  - B2：`source_template.pptx` / `target_deck.pptx` → 模板/起始稿角色正确；
  - B3：含原生 chart 的起始稿 → 该页 `table_origin="chart"`，成品 4×3 原生表；
  - B4：`find_office_backend` 不再认 office-renderer；只有它时按 SKILL 三行恢复，不重跑 `run.py`；
  - 原有 7 个主回归（migrate/generate/中文迁移/只有起始稿/角色交换/模板示例页/页数上限）全部重跑通过。

## 10. 自查清单

- [ ] 每页 layout 名来自目标模板（`layout_audit` L8 为空）？
- [ ] `layout_audit` severe=0？`check_deck` C1–C6 PASS？
- [ ] 迁移时图片/表格/备注在（`migration_map.json` 可逐页对）？
- [ ] 每个数字、图号、引文可回溯（lint quotes/numbers 全过）？
- [ ] 自动生成的备注不复述页面（3-gram ≤0.35）；迁移页原备注已标 `notes_origin=source`（重合记 warning）？
- [ ] 有渲染后端时 PDF/PNG 真的生成了，`render_check` 无 error？
- [ ] 模板母版/版式/主题字节没变（`template_inheritance.json`）？
- [ ] `result.json` 有 case_id/status/artifacts/selfcheck/render/sources/uncertainty/change_log/output_contract？
- [ ] 有论文 PDF 时，迁移页的主线/数字/图号已对照论文核查；`source="paper"` 的引文经 `--paper-ground` 核验？
- [ ] `result.json` 顶层 `deck/preview/required_files/missing_required_files/must_keep` 是真实值，不是契约说明文案？
- [ ] 改过 `work/outline.json` 后重跑没有 `--fresh`，修改还在；只有显式 `--fresh` 才重新抽取？
