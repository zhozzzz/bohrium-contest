# 学术 PPT 模板与格式适配（模板忠实版 v3）· 提交说明

包内文件（全部为 UTF-8 文本）: `SKILL.md`、`SUBMISSION.md`、`reference.md`、`GITHUB_URL.txt`、
`scripts/`（13 个脚本）、`assets/`（schema、预算、方法说明）、`examples/`（示例大纲、迁移大纲、示例 result、版式报告、渲染核对、继承证明、对照说明）。

---

## 1. 好任务

**真实问题**：组会/答辩/评审的 PPT 很少能"自由发挥"——单位或会议给了模板，要照着它讲：母版、版式、主题字体与配色、页脚规范不能动；页内要装得下、字号有层级、图表不能拉伸、整册要一致；导出 PDF 后还得跟 pptx 对得上。
现实里的失败很集中：

- 已有 deck 要迁到新模板，结果只是换了个配色，**母版/版式没有真正继承**，图片、表格、备注在迁移中丢了；
- 论文内容被贴进默认模板，标题过长顶出边界，文本框溢出后靠把字号压到不可读来硬塞；
- 图表被拉伸变形（宽高比与原始像素比不一致），图号与正文引用错位；
- 只修好封面和前三页，其余页还是旧模板；页脚位置跨页漂移；
- 导出 PDF 后字体被替换、图片丢失、页数不对，无法逐页复核。

**为什么值得做**：模板适配是"看起来像 PPT"和"能进真实科研流程"之间的那道墙。把"套用有没有真发生、版面有没有塌、导出能不能复现"做成**可跑的检查**，评审就能拿报告逐页核对，而不是靠肉眼说"看着还行"。

## 2. 好作品

**是什么**：一个可被 Agent 加载的 Skill（`SKILL.md` 给人/Agent 看流程与硬规则）＋ 13 个标准库脚本：

**判角色 →（迁移）读起始稿 /（生成）抽论文地面真值 → 页级大纲 → 证据闸门 → 按模板重建 → 版面体检 → 渲染核对 → 模板继承证明 → result.json**。

**v3 的核心增量（相对 v2）**：

1. **迁移路线**：输入里有起始稿时，`deck_ingest.py` 逐页读取标题、正文、备注、图片、表格：
   - 图片原样写到 `work/assets/`（按 sha256 去重），`build_deck.py` 在目标模板的图片占位符内**取消裁切、等比居中**；多图排 1×N/2×N 网格；
   - 表格重建为**原生可编辑表**（优先用模板 TABLE 占位符几何），超行/超列截断并记录；
   - 依据密度预算把超出部分移入 notes，**不删除原文**；原备注始终保留（`source.notes_origin="source"`，全文另存 `work/source_notes.json`）；
   - 每页保留 `source.{deck,slide,layout,source_title}` 与逐字 `evidence`（页号=起始稿页号）；
   - `work/migration_map.json` 记录源页→新页、原版式、图片/表格、被删页及原因；
   - 起始稿页的 layout 名在目标模板中存在且占位符够用就优先沿用，再按占位符类型打分兜底。
2. **真实渲染 + 渲染核对**：`build_deck.py` 自动找 `soffice/libreoffice/lowriter/unoconv`（或 `OFFICE_RENDERER`/`SOFFICE_PATH`），导出 PDF + 逐页 PNG；`render_check.py` 逐页核对页数、标题可检索、PDF 字体 vs 主题字体（提示替换）、有图页的图片计数、无文本页。没有后端就如实写 `render.unavailable_reason` 并降 `partial`。
3. **模板继承证明**：`template_inheritance.py` 把目标模板与成品 pptx 的 `slideMasters/slideLayouts/theme/notesMasters` 逐字节 sha256 对比，列 missing/changed/added，并核对画布尺寸与用到的版式名。
4. **result.json 完整性**：`case_id`（多键回退、最终优先 case.json 的 `id`）、`status/status_reasons`、`stage`、`selfcheck`、`render`、`artifacts`、`sources`（角色判定/输入哈希/渲染后端/依赖版本）、`uncertainty`（`material_missing`/`cannot_judge`/`run_failed` 三类分列）、`change_log`；`output_contract` 原样保留，顶层 `deck/preview/required_files/missing_required_files/must_keep` 填**真实值**（没有就 `null`/缺失清单），未知键不抄说明文案。运行初期先写安全骨架 `result.json`。
5. **模板示例页处理**：目标模板自带示例页时默认清空再重建（删了多少页写 `change_log`，`--keep-template-slides` 可保留）；母版/版式/主题不动。
6. **更稳的抽稿**：`paper_ground.py` 在无 `pdftotext` 时回退 `pypdf`（不保留版面，记 `cannot_judge`）；`outline_draft.py` 的标题/claim/bullets 截断改为 lint 的**单位**口径，不会把英文单词切半。

**一条命令入口（零参数）**：`python3 scripts/run.py` 自动找 `/input` 下的 case.json / 起始稿 / 模板 / 论文，自动选 migrate 或 generate；`--mode migrate|generate`、`--template`、`--deck`、`--pdf`、`--fresh`、`--keep-template-slides` 可显式控制。

**分步命令**：见 `SKILL.md` 第 5 节与 `reference.md` 第 2 节。

**关键设计**

| 环节 | 做法 |
|---|---|
| 模板套用 | 以目标模板为基底新增页；`pptx_probe`/`build_deck` 读版式占位符类型；**不新建母版、不改主题、不改版式几何**；`template_inheritance.py` 字节级证明 |
| 版式约束 | 密度预算（bullets≤5、单条≤110 单位、正文≤380 单位、标题≤46 单位）；字号 20/18/16pt 递减；`layout_audit` L1 越界 / L3 溢出 / L5 字号阶梯；长标题在 ingest/draft 阶段按单位截断并把余下文字写进 notes |
| 字体颜色 | 不写显式字体名（继承主题字体）；只用主题色与必要灰色小字（页脚/题注），不覆盖模板配色；`layout_audit` L7 统计显式字体 |
| 图表适配 | 图片进 PICTURE 占位符并取消裁切、等比收进框（居中留白），无占位符/多图排网格；`layout_audit` L2 按显示宽高比 vs 原始像素比查变形；题注用原文 |
| 批量一致性 | 页脚 `EVIDENCE_FOOTER` 几何统一（`layout_audit` L6 查跨页极差）；`layouts_used` 可查每版式用了几页；模板示例页清理有记录 |
| 证据与可核验 | 三代生成闸门（引文逐字 E1 / 数字可追溯 E2 / 图号存在 E3）+ 备注复述 E5；`slides_evidence_map.json/.csv` 页级映射；`check_deck` C1–C6；`migration_map.json` 逐页迁移记录 |
| 导出渲染 | 真实 Office 后端出 PDF/PNG；`render_check.py` R1–R5；没有后端时 `partial` + 原因，不伪造 |

**输入输出**：`/input/case.json` + `task.md` + 起始稿/模板/论文 → `/app/output/` 下
`slides.pptx`、`preview/*.pdf|png`、`slides_evidence_map.json/.csv`、`layout_report.json`、
`template_report.json`、`render_check.json`、`template_inheritance.json`、`result.json`
（case_id / status / status_reasons / artifacts / selfcheck / render / sources / uncertainty / change_log / output_contract）。
**适用**：按给定模板/起始稿把论文或已有 deck 做成学术汇报；需要版式一致性、字号层级、页脚规范、图片等比、导出复核。
**不覆盖**：论文精读/综述、科研绘图美化、写作润色、从零重画论文图（原图作为等比对象保留）。
**限制**：`layout_audit` 的溢出（L3）是按字号×框宽估算的启发式，真正是否溢出以 PDF/PNG 预览为准；
原生 chart 在本页没有真实表格时转成原生可编辑表；转不了/截断才记 `cannot_judge`；大表格只透传不重排；无 `python-pptx` 时无法建稿（走 partial 交付）。

## 3. 好效果（只写真实跑过的本地验证）

**本地环境**：Windows + Python 3.12 + python-pptx 1.0.2 + pypdf 6.21.4；**没有真实 LibreOffice/Office 渲染后端**，
没有 `pdftotext`/`pdftoppm`。所有材料均为自造**合成** fixture（`test_v3/`，不随包提交），**不是官方案例，也没有平台基准分**。

| 合成案例 | 输入 | 真实结果 |
|---|---|---|
| 迁移（模板 + 起始稿，8 页：标题/背景/方法/章节/图片/表格/结果/局限） | 4:3 起始稿 → 16:9 目标模板 | 8 页；图片 1/1 保留；表格 1/1 重建为原生表；notes 8/8；`outline_lint` PASS（quotes 6/6、numbers 6/6）；`check_deck` PASS（numbers 12/12）；`layout_audit` issues=0 severe=0；`template_inheritance` PASS（模板 25 个部件 0 缺失 0 改动，新增 3 个 notesMaster/theme 部件）；源页 layout 名在目标模板中存在时被沿用（Title Slide / Title and Content / Section Header / Picture with Caption） |
| 生成（合成 PDF 6 页 + 模板） | 无起始稿 | 8 页；`paper_ground` 用 pypdf 回退抽到 6 页/2 条题注/6 个章节；`outline_lint` PASS（quotes 7/7、numbers 6/6）；`check_deck` PASS（numbers 6/6）；`layout_audit` severe=0；`template_inheritance` PASS |
| 中文迁移（模板 + 6 页中文起始稿，含图页/表页） | 中文模板与中文 deck | 6 页；图片 1、表格 1；`outline_lint` PASS（quotes 5/5、numbers 3/3）；`check_deck` PASS（numbers 9/9）；`layout_audit` severe=0；`template_inheritance` PASS；中文短标题（9 字）的证据自动改用 notes，避免 E1 的 <12 字符失败 |
| 只有起始稿（无模板） | 复用自身母版 | 8 页；lint PASS；check PASS；layout severe=0；`template_inheritance` 标 n/a |
| 文件名不带角色线索（`alpha.pptx`/`beta.pptx`） | 按结构判角色 | 正确识别模板=alpha、起始稿=beta；迁移 8 页；继承 PASS |
| 模板自带 2 张示例页 | 模板 + 起始稿 | 示例页先清空再重建，成品 8 页；`change_log` 记录"template had 2 sample slide(s)"；继承 PASS |
| 页数上限 `slide_limit=5` | 8 页起始稿 | 删除 3 页（section/尾部内容），成品 5 页；`migration_map.dropped` 与 `uncertainty` 留清单；lint/check PASS |
| 备注与页面文字重复 | 起始稿第 2 页备注=页面文字 | 原备注保留并标 `notes_origin=source`；lint/check 把重合记为 warning 而非错误；全文另存 `work/source_notes.json` |
| 超预算文字 | 方法页首条 bullet 很长 | claim 按 120 单位截断，余下文字进 notes（`主张续：`/`超出密度预算：`），不删除原文；lint PASS |

**12-25 返修验证（A1–A4 / B1–B4）**：

| 返修点 | 真实结果 |
|---|---|
| A1 改 outline 后重跑 | 手工改默认 `outline.json` 的 claim → 原命令重跑修改保留；加 `--fresh` 才重新抽取 |
| A2 契约真值 | `id=abc-123` + 自定义 `required_files`（含 `deck.pptx` 与缺失的 `preview/slides.pdf`）→ `case_id=abc-123`、`deck="deck.pptx"` 且真实存在、`preview=null`、`missing_required_files=["preview/slides.pdf"]`；`must_keep` 是结构化核对；顶层无契约说明文案 |
| A3 lint 失败仍留 pptx | 人为改错引文 → `outline_lint FAIL`，仍产出可打开 `slides.pptx`、`status=partial`、`status_reasons` 记录 E1；`run.py` 返回 0 |
| A4 迁移 + 论文事实源 | 有论文 PDF 的迁移 → 生成 `work/ground_paper/ground.json`；加正确 `source="paper"` 证据 → `paper_quotes=1/1`、lint PASS；改错 → E1 报 `(paper)` 并仍建 partial pptx |
| B1 页数上限 | `source_slide_count=6` + `slide_limit=8` + 8 页起始稿 → 成品仍 8 页 |
| B2 角色混淆 | `source_template.pptx` 判模板、`target_deck.pptx` 判起始稿 |
| B3 原生 chart | 含 chart 起始稿 → 该页转 4×3 原生可编辑表（`table_origin="chart"`） |
| B4 office-renderer | 不再把未验证的 office-renderer 当可用后端；外部工具按三行 `adopt_preview → render_check → finalize_result` 恢复，不重跑 `run.py` |

**渲染分支**：本机无真实 Office，`result.render.unavailable_reason="office_backend_not_found"`、`status=partial`（如实）；
用**测试替身**（`test_v3/fake_office/soffice.cmd`，明确标注不是渲染证据）验证了 `build_deck → render_check` 的代码路径：
8/8 页、8/8 标题在 PDF 文本中找到、字体核对给出 Calibri/Helvetica 的提示、`render_check` 无 error、`status=success`。
在评测环境有 `soffice` 时，同一条命令会走真实导出与逐页 PNG；若只有外部 Office 渲染工具，按 `SKILL.md` 第 4 节三行恢复。

**与 v2 对比（本地同口径）**：v2 只支持"论文 + 模板"，遇到起始稿会把内容页当模板/忽略已有图片表格与备注；
v3 增加了迁移路线、真实渲染核对、模板继承证明与按类别记录的不确定性。没有官方分数可引用，故不写任何基准分。

**说明**：示例模板为 python-pptx 默认模板改 16:9；示例仅作接口说明，不代表任何正式案例的结果。
