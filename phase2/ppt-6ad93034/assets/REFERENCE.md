# 方法说明（REFERENCE）

本文件给"想复用/想改"的人看：为什么这样设计、每个脚本做什么、失败模式如何被拦住。

## 1. 问题拆解：生成与编辑的五类损失

| 损失 | 典型症状 | 本 Skill 的闸门 |
|---|---|---|
| 模板损失 | 内容贴进默认母版/版式，主题字体与配色被覆盖 | `template_inheritance.py` 逐字节对比母版/版式/主题；`layout_audit.py` L8 版式名核对 |
| 内容损失 | 迁移时丢图片、丢表格、丢备注、丢原页号 | `deck_ingest.py` 保留图片/表格/备注/来源页；`check_deck.py` C2/C7；`migration_map.json` |
| 版面损失 | 越界、图片拉伸、文本溢出、占位符残留、页脚漂移 | `layout_audit.py` L1–L6；`outline_lint.py` E6 密度 |
| 导出损失 | PDF 页数不对、字体被替换、图片丢失、文件打不开 | `build_deck.py` 真实 Office 渲染；`render_check.py` R1–R5 |
| 迭代损失 | 改稿时改坏数字/图号、改一页坏全册、说不清哪版是交付版 | `edit_deck.py` I1–I4 回滚；`diff_decks.py` 逐页 diff；`versions.json` |

另有两条事实闸门：`outline_lint.py` E1（引文逐字）/E2（数字可追溯）/E3（图号存在）/E5（自动生成的备注不复述；迁移页原备注保留，重合记 warning）。

## 2. 脚本清单

| 脚本 | 作用 | 关键输出 |
|---|---|---|
| `run.py` | 角色判定 + 路线选择 + 全流程编排 | `result.json` 汇总、`sources.json` |
| `deck_ingest.py` | 起始稿 → 页级大纲 + deck ground + 图片/表格/备注 | `outline.json`、`ground.json`、`assets/`、`migration_map.json` |
| `paper_ground.py` | PDF → 页码化文本/题注/章节（pdftotext 优先，pypdf 回退） | `ground.json`、`paper_text.md`、`anchors.md` |
| `outline_draft.py` | 论文 ground → 自动草稿大纲（单位口径截断） | `outline.json` |
| `outline_lint.py` | 大纲证据闸门 E1–E7 | `selfcheck_lint.json` |
| `pptx_probe.py` | 读模板/起始稿：版式、占位符类型、尺寸、已有页 | `template_report.json` |
| `build_deck.py` | 按 outline + 模板建 pptx；真实渲染；写证据映射与 result | `slides.pptx`、`slides_evidence_map.json/.csv`、`preview/` |
| `edit_deck.py` | 按 edits.json 受约束改稿（I1–I4，违规回滚）；更新证据映射 | `slides_v2.pptx`、`edit_log.json`、`slides_v2_evidence_map.*` |
| `diff_decks.py` | 两版 deck 逐页 diff | `diff.json`、`diff.md` |
| `render_deck.py` | 对编辑后的最终 deck 重新做 Office 渲染 | `preview_v2/`、`render.json` |
| `check_deck.py` | 成品自检 C1–C7 | `selfcheck_check.json` |
| `layout_audit.py` | 版面体检 L1–L8 | `layout_report.json` |
| `render_check.py` | PDF vs deck：页数/标题/字体/图片/文本 | `render_check.json` |
| `template_inheritance.py` | 模板母版/版式/主题字节级继承证明 | `template_inheritance.json` |
| `adopt_preview.py` | 把外部 Office 渲染工具产出的 PDF/PNG 登记进 result.json | 更新 `render`/`artifacts` |
| `finalize_result.py` | 合并自检/来源/不确定性，降级 status，镜像 output_contract | `result.json` |

## 3. 为什么迁移优先

题目核心是"把已有学术演示迁到新模板"：输入里有起始稿时，内容、图片、表格、备注和页号都应来自起始稿，而不是从论文重新挑句子。`deck_ingest.py` 把起始稿读成与 `outline_lint.py` 同一契约的页级大纲；`build_deck.py` 再按目标模板的母版/版式重建。论文 PDF 只在没有起始稿时作为内容来源。

**为什么编辑必须走脚本**：手工改 pptx 很容易丢证据页脚、改坏数字、说不清改了什么。`edit_deck.py` 把每条改稿当"提案"：先改、再查、违规就回滚，并把 applied/rejected 都写进 `edit_log.json`；`diff_decks.py` 把 before→after 留给评审看。

## 4. 版式与字体规则

- 密度：bullets ≤5；单条 ≤110 单位；正文（claim+bullets）≤380 单位；标题 ≤46 单位（汉字/全角=2，英文数字=1）。
- 字号：正文按要点数 20/18/16pt 递减；claim 加粗；题注/页脚 9–11pt 小字。
- 对齐：正文用版式自带缩进；证据页脚统一放右下（`left=0.62W, top=0.93H, w=0.36W, h=0.055H`，shape 名 `EVIDENCE_FOOTER`）。
- 图片：单图进 `PICTURE` 占位符并取消裁切、等比收进框；多图/无占位符在正文区排网格；绝不拉伸或裁掉坐标轴。
- 表格：优先用 `TABLE` 占位符几何；表头 12pt 加粗、表体 11pt；超行/超列在 ingest 阶段截断并写 notes。
- 主题：不写字体名（继承主题）；不新增母版；不改版式占位符几何（仅图/表页把正文占位符缩到顶部一条给内容腾位置，体检会复查）。
- 起始稿页的 layout 名在目标模板里存在且占位符够用就优先沿用，再按类型打分兜底。

## 4.5 编辑与版本账

- ops：`set_title/set_claim/set_notes/replace_bullet/add_bullet/remove_bullet/compress/move_slide/drop_slide`；`slide` 0-based、按当前页序；先文本编辑，再 move/drop。
- 不变量：I1 数字可追溯（该页证据页或 `allowed_numbers`）、I2 密度、I3 notes 非空、I4 原证据页脚不丢；违规回滚并写 `rejected`。
- 证据映射：move/drop 后 `slide` 号与 `slide_title` 自动更新；被删页证据单列；`run.py` 最终 `artifacts.evidence_map_json` 指向更新后的映射。
- 版本账：`run.py` 先把初版登记为 `versions.json` v1（sha256/页数/时间），`edit_deck.py` 追加 v2（applied/rejected 条数）；`diff.md` 给逐页 before→after；回退就是换回上一版文件。
- 编辑后 `check_deck` 用 `--expected-slides` 与 `--allowed-numbers-file`；`layout_audit`/`render_check`/`template_inheritance` 全部针对最终 `slides_v2.pptx`。

## 4.6 返修要点（12-25，按 SciMaster 008/013）

- **A1 outline 不覆盖**：默认 `work/outline.json` 已存在且非 `--fresh` 时，migrate 只让 `deck_ingest` 写临时 `work/_ingest_regen.json` 生成 ground/assets；`--fresh` 才重新抽取。
- **A2 契约真值**：`output_contract` 原样保留；顶层只填真实值——`deck`/`slides`/`pptx` → 最终 `artifacts.deck_pptx`、`preview` → 真实最终预览、`edit_log`/`versions`/`diff`/`report` → 对应 artifact、`required_files`/`missing_required_files` 按实际存在列、`must_keep` 结构化；非默认 pptx/pdf 名复制真实产物；未知键 `null` + `output_contract_notes`；绝不抄说明文案。
- **C 保底骨架**：`run.py` 读完 case.json 即写 `status=partial` 骨架 `result.json`，之后按阶段增量更新；脚本超时 240s、build_deck 300s、soffice/pdftoppm 180s。
- **013 同类防线**：`case_id` 认 `id`；`case_slide_limit` 排除 `source/original/input/start`；有论文 PDF + 起始稿时额外抽 `ground_paper`、`--paper-ground` 支持 `source="paper"`（outline_lint / check_deck / edit_deck 都按论文页核验 I1/E1/C4）；`case.json` 只读，改稿只写 `work/edits.json`；原生 chart 在本页无真实表格时转原生可编辑表。

## 5. 渲染与导出证明

`build_deck.py` 找真实 Office 后端：`OFFICE_RENDERER`/`SOFFICE_PATH` → PATH 的 `soffice/libreoffice/lowriter/unoconv` → 常见安装路径。导出 PDF 后优先 `pdftoppm`、否则 PyMuPDF 出逐页 PNG。编辑后用 `render_deck.py` 重新渲染最终版。`render_check.py` 用 PDF 文本/字体/XObject 与 deck 逐页对照；`template_inheritance.py` 用 zip 部件 sha256 证明母版/版式/主题未改。没有后端时写 `render.unavailable_reason` 并降 `partial`，不伪造预览。

## 6. 状态与不确定性

`status` 以交付物为准：lint/check/layout/render_check/继承任何一项不通过，或没有预览 PDF，都会从 `success` 降为 `partial`；输入不可读/抽稿失败为 `failed`；预览补齐（真实渲染或外部工具登记）后可恢复 `success`。`uncertainty` 每条带 `category`：`material_missing`（材料缺失）、`cannot_judge`（可降级但无法判定）、`run_failed`（依赖/脚本/渲染失败）。`status_reasons` 汇总降级原因，`sources` 记录角色判定、输入哈希、渲染后端与依赖版本。`case_id` 最终优先 case.json 的 `id`；`stage` 记录骨架/阶段推进。

## 7. 依赖与版本

- 必需：Python 3 标准库 + `python-pptx`（本包用 1.0.2 验证）。
- 可选：`pypdf`（PDF 文本回退与 render_check）、PyMuPDF（PDF 渲染/字体）、`pdftotext`/`pdftoppm`（poppler）、LibreOffice（真实渲染）。
- 不依赖网络；不调用云端模型；不写账号/token/API key。

## 8. 可复用的最小示例

- `examples/example_outline.json`：12 页人工改写大纲（含 claim/evidence/notes）。
- `examples/example_edits.json`：受约束编辑指令示例；`examples/example_diff.md`：逐页 before→after。
- `examples/example_edit_log.json` / `example_versions.json`：编辑留痕与版本账示例。
- `examples/example_migration_outline.json`：起始稿迁移大纲（带 `source` 与 `migration_map` 结构）。
- `examples/example_migration_map.json`：源页→新页映射与删除清单。
- `examples/example_result.json`：真实本地“生成+编辑”result.json；顶层 `deck` 指向真实最终 `slides_v2.pptx`，无渲染时 `preview=null`、`missing_required_files` 如实列缺失 PDF，`edit_log`/`versions`/`diff` 等映射为真实路径或 null。
- `examples/example_layout_report.json/.md`：版式体检输出。
- `examples/example_render_check.json`、`examples/example_template_inheritance.json`：渲染核对与继承证明样例（标为合成/示例）。

**示例均为接口与结构说明，不是官方案例、白板或平台得分。**
