# 方法说明（REFERENCE）

本文件给"想复用/想改"的人看：为什么这样设计、每个脚本做什么、失败模式如何被拦住。

## 1. 问题拆解：模板适配的四类损失

| 损失 | 典型症状 | 本 Skill 的闸门 |
|---|---|---|
| 模板损失 | 内容贴进默认母版/版式，主题字体与配色被覆盖 | `template_inheritance.py` 逐字节对比母版/版式/主题；`layout_audit.py` L8 版式名核对 |
| 内容损失 | 迁移时丢图片、丢表格、丢备注、丢原页号 | `deck_ingest.py` 保留图片/表格/备注/来源页；`check_deck.py` C2/C7；`migration_map.json` |
| 版面损失 | 越界、图片拉伸、文本溢出、占位符残留、页脚漂移 | `layout_audit.py` L1–L6；`outline_lint.py` E6 密度 |
| 导出损失 | PDF 页数不对、字体被替换、图片丢失、文件打不开 | `build_deck.py` 真实 Office 渲染；`render_check.py` R1–R5 |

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
| `check_deck.py` | 成品自检 C1–C7 | `selfcheck_check.json` |
| `layout_audit.py` | 版面体检 L1–L8 | `layout_report.json` |
| `render_check.py` | PDF vs deck：页数/标题/字体/图片/文本 | `render_check.json` |
| `template_inheritance.py` | 模板母版/版式/主题字节级继承证明 | `template_inheritance.json` |
| `adopt_preview.py` | 把外部 Office 渲染工具产出的 PDF/PNG 登记进 result.json | 更新 `render`/`artifacts` |
| `finalize_result.py` | 合并自检/来源/不确定性，降级 status，镜像 output_contract | `result.json` |

## 3. 为什么迁移优先

题目核心是"把已有学术演示迁到新模板"：输入里有起始稿时，内容、图片、表格、备注和页号都应来自起始稿，而不是从论文重新挑句子。`deck_ingest.py` 把起始稿读成与 `outline_lint.py` 同一契约的页级大纲；`build_deck.py` 再按目标模板的母版/版式重建。论文 PDF 只在没有起始稿时作为内容来源。

## 4. 版式与字体规则

- 密度：bullets ≤5；单条 ≤110 单位；正文（claim+bullets）≤380 单位；标题 ≤46 单位（汉字/全角=2，英文数字=1）。
- 字号：正文按要点数 20/18/16pt 递减；claim 加粗；题注/页脚 9–11pt 小字。
- 对齐：正文用版式自带缩进；证据页脚统一放右下（`left=0.62W, top=0.93H, w=0.36W, h=0.055H`，shape 名 `EVIDENCE_FOOTER`）。
- 图片：单图进 `PICTURE` 占位符并取消裁切、等比收进框；多图/无占位符在正文区排网格；绝不拉伸或裁掉坐标轴。
- 表格：优先用 `TABLE` 占位符几何；表头 12pt 加粗、表体 11pt；超行/超列在 ingest 阶段截断并写 notes。
- 主题：不写字体名（继承主题）；不新增母版；不改版式占位符几何（仅图/表页把正文占位符缩到顶部一条给内容腾位置，体检会复查）。
- 起始稿页的 layout 名在目标模板里存在且占位符够用就优先沿用，再按类型打分兜底。

## 4.6 返修要点（12-25）

- **A1 不覆盖手工 outline**：默认 `work/outline.json` 已存在且未 `--fresh` 时，migrate 只把 `deck_ingest` 的临时结果写到 `work/_ingest_regen.json` 来生成 ground/assets；`--fresh` 才重新抽取。
- **A2 契约真值**：`output_contract` 原样保留；顶层 `deck` 是真实 pptx 相对路径、`preview` 是真实 PDF 相对路径或 `null`、`required_files`/`missing_required_files` 按实际存在列；契约要求非默认 pptx/pdf 文件名时复制真实产物；`must_keep` 是结构化核对（源页/源图/源表/备注页/证据页/迁移映射），不抄说明文案。
- **A3 不因 lint 失败丢整册**：`outline_lint` 失败仍继续 `build_deck`，产 partial `slides.pptx`；`run.py` 先写骨架 `result.json`，再按阶段增量更新；子进程超时收紧（脚本默认 240s，build_deck 300s，soffice/pdftoppm 180s）。
- **A4 迁移 + 论文**：有论文 PDF 时额外抽 `work/ground_paper/ground.json`；`outline_lint/check_deck --paper-ground` 同时搜论文；`evidence.source="paper"` 按论文页核验；`must_keep` 带源页/保留数/迁移映射。
- **B1/B2/B3/B4**：页数上限只认精确键并排除 source/original/input/start；角色判定按精确键→标签→文件名→结构，`target/source` 单词只作弱提示；原生 chart 在本页无真实表格时转成原生可编辑表；`find_office_backend` 不再把未验证的 office-renderer 当可用后端，外部渲染走三行 `adopt_preview → render_check → finalize_result` 恢复。

## 5. 渲染与导出证明

`build_deck.py` 找真实 Office 后端：`OFFICE_RENDERER`/`SOFFICE_PATH` → PATH 的 `soffice/libreoffice/lowriter/unoconv` → 常见安装路径。导出 PDF 后优先 `pdftoppm`、否则 PyMuPDF 出逐页 PNG。`render_check.py` 用 PDF 文本/字体/XObject 与 deck 逐页对照；`template_inheritance.py` 用 zip 部件 sha256 证明母版/版式/主题未改。没有后端时写 `render.unavailable_reason` 并降 `partial`，不伪造预览。

## 6. 状态与不确定性

`status` 以交付物为准：lint/check/layout/render_check/继承任何一项不通过，或没有预览 PDF，都会从 `success` 降为 `partial`；输入不可读/抽稿失败为 `failed`；预览补齐（真实渲染或外部工具登记）后可恢复 `success`。`uncertainty` 每条带 `category`：`material_missing`（材料缺失）、`cannot_judge`（可降级但无法判定）、`run_failed`（依赖/脚本/渲染失败）。`status_reasons` 汇总降级原因，`sources` 记录角色判定、输入哈希、渲染后端与依赖版本。`stage` 记录骨架/阶段推进，`case_id` 最终优先 case.json 的 `id`。

## 7. 依赖与版本

- 必需：Python 3 标准库 + `python-pptx`（本包用 1.0.2 验证）。
- 可选：`pypdf`（PDF 文本回退与 render_check）、PyMuPDF（PDF 渲染/字体）、`pdftotext`/`pdftoppm`（poppler）、LibreOffice（真实渲染）。
- 不依赖网络；不调用云端模型；不写账号/token/API key。

## 8. 可复用的最小示例

- `examples/example_outline.json`：12 页人工改写大纲（含 claim/evidence/notes）。
- `examples/example_migration_outline.json`：起始稿迁移大纲（带 `source` 与 `migration_map` 结构；第 2 页另带 `source="paper"` 的论文证据）。
- `examples/example_migration_map.json`：源页→新页映射与删除清单。
- `examples/example_result.json`：自定义 `output_contract` 案例的真实 result.json（`deck="deck.pptx"`、`preview=null`、`missing_required_files` 如实列缺失 PDF）。
- `examples/example_layout_report.json/.md`：版式体检输出。
- `examples/example_render_check.json`、`examples/example_template_inheritance.json`：渲染核对与继承证明样例（标为合成/示例）。

**示例均为接口与结构说明，不是官方案例、白板或平台得分。**
