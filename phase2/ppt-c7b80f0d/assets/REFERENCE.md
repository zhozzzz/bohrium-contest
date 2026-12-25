# 方法说明（REFERENCE）

本文件给"想复用/想改"的人看：为什么这样设计、每个脚本做什么、失败模式如何被拦住。

## 1. 问题拆解：论文→PPT 的三类转换损失

把论文搬上幻灯片，最常见的损失是三类，本 Skill 各有一道对应的闸门：

| 损失 | 典型症状 | 本 Skill 的闸门 |
|---|---|---|
| 事实损失 | 数字被改写、单位丢失、图号张冠李戴、把示意图当数据 | `outline_lint.py` 的 E1（引文逐字）/ E2（数字可追溯）/ E3（图号存在） |
| 主线损失 | 按段落顺序贴摘要与正文，页序讲不通 | `mainline` 四个字段 + 页型顺序（question→method→result→limitation→summary） |
| 讲解损失 | 备注缺失，或备注复述页面文字 | E5（notes 必须存在且 3-gram 重合 ≤0.35） |

另有两条工程闸门：密度预算（E6，防溢出）与页数上限（E7，防超页）。

## 2. 脚本清单

| 脚本 | 作用 | 关键输出 |
|---|---|---|
| `run.py` | 两段式入口：骨架 → ground → 复用/重建 outline → lint → 建稿 → 自检/版式/继承/渲染 → finalize；默认保留手写 outline | `result.json`、全部产物 |
| `paper_ground.py` | `pdftotext -layout` 抽页码化文本；无 `pdftotext` 回退 `pypdf`；识别图/表题注与章节 | `ground.json`、`paper_text.md`、`anchors.md` |
| `outline_draft.py` | 按论文 ground 自动起草 8 页左右大纲；只作 `--fresh` 的脚手架 | `outline.json`（草稿） |
| `outline_lint.py` | 大纲证据闸门（E1–E7） | `selfcheck_lint.json`（errors/warnings/stats） |
| `pptx_probe.py` | 读模板/起始稿：版式、占位符类型、尺寸、已有页 | `template_report.json` |
| `build_deck.py` | 按大纲+模板建 pptx；写备注；导出 PDF/PNG 预览；写证据映射与 result.json | `slides.pptx`、`slides_evidence_map.json/.csv`、`result.json` |
| `check_deck.py` | 成品自检（C1–C7）：可打开、页数、备注、占位符残留、数字、notes 重合 | `selfcheck_check.json` |
| `layout_audit.py` | 版面体检（L1–L8）：越界、图片变形、溢出风险、字号、页脚、显式字体、版式名 | `layout_report.json` |
| `render_check.py` | 渲染核对（R1–R5）：页数、标题可检索、字体、图片、无文本页 | `render_check.json` |
| `template_inheritance.py` | 模板母版/版式/主题逐字节 sha256 对比 | `template_inheritance.json` |
| `adopt_preview.py` | 外部 Office 渲染器导出 PDF 后登记进 result（不重新建稿） | 更新 `render`/`artifacts` |
| `finalize_result.py` | 合并自检/来源/不确定性；写真实契约字段与 `must_keep` | `result.json` |

### 2.1 题目文本的"逐字"口径

`norm()` 把大小写、空白、引号（“”→""）、连字符（–—→-）、行末断词（`-\n`）统一之后再比较；因此
跨行引用可以匹配，但**不能跨页、不能跨栏拼接**（`pdftotext -layout` 会把双栏的左右栏交错，跨栏拼接必然不匹配）。
遇到 arXiv 边栏戳记、脚注打断句子时，引用选在戳记前后的一段完整子句。

### 2.2 数字可追溯口径

对每页可见文字（title/claim/bullets）做 `\d+(?:[.,]\d+)*%?` 抽取，token 必须在论文全文（所有页拼接、同一 `norm`）出现。
这条规则会拦下"把 23% 写成 26%"、"把 1.6× 写成 2×"这类搬运事故。若必须提到论文外的数（如"本次汇报 10 分钟"），写进 notes 而不是页面文字。

### 2.3 题注识别的误报处理

`pdftotext` 会把正文行首的 "Fig. 20 shows ..." 抽成题注样式。`paper_ground.py` 只在以下任一条件成立时认作题注：
标签后带分隔符（`.`/`:`/`|`/`：`），或剩余文本以大写/数字开头且不是 `shows/is/are/we/that...` 这类动词起句。
同页同标签只保留第一条。题注识别只用于"图号是否存在"的核对与 `anchors.md` 的提示，**引文核验仍以整页文本为准**。

### 2.4 版面策略

- 版式选择：按占位符类型集合打分（`TITLE`→标题、`TITLE+BODY`→内容、`TITLE+PICTURE`→图、`TITLE+TABLE`→表）；多余占位符扣分，避免选到复杂版式。
- 内容页：正文第一段 = 加粗 claim（字号按要点数 20/18/16pt 递减），要点为一级缩进；不新建母版、不改主题字体。
- 图页：若有图片占位符则 `insert_picture`，否则内容区 `add_picture`；题注单独小字文本框；页脚为 `p<页码> · <ref>`（shape 名 `EVIDENCE_FOOTER`，自检时不计入内容）。
- 起始稿（`--deck`）：保留母版，清空旧 sldId 后重建页面——"改稿"而不是"重做一份"。
- 模板自带示例页：默认清空后重建（数量写 `change_log`；母版/版式/主题不动）。

### 2.5 预览与版式复核

`build_deck.py` 在找到 `soffice` 时导出 PDF（`--headless --convert-to pdf`），再用 `pdftoppm -png -r 100` 出每页 PNG；
找不到就写 `render.unavailable_reason`，不假装有预览。`layout_audit.py` 另查可编辑几何，`render_check.py` 核对 PDF/PNG，
`template_inheritance.py` 用 zip 部件 sha256 证明母版/版式/主题未改。

### 2.6 run.py 两段式与大纲保留

- 第 1 段：`run.py` 先写安全骨架 `result.json`（`case_id`/`status=partial`/`stage=started`），再抽 paper ground；
  若默认 `work/outline.json` 不存在，提示 `OUTLINE_REQUIRED` 并退出 5（写 `material_missing`，不是空手而归）。
- 第 2 段：复用已有 `work/outline.json`，跑完 lint/建稿/自检/版式/继承/渲染/finalize。
- **默认不自动起草、不覆盖手写 outline**；只有 `--fresh` 才重建 ground 并重建默认 outline（自动草稿）；
  显式 `--outline` 永不被覆盖。自动草稿只是脚手架，必须按论文重写 claim/证据/备注。

### 2.7 契约与 result 真值

`output_contract` 原样保留；顶层 `deck`/`slides`/`pptx` 指向真实最终 deck，`preview` 指向真实最终 PDF/PNG 预览或 `null`；
`required_files`/`missing_required_files` 按实际存在列；契约要求非默认 pptx/pdf 文件名时把真实产物复制到对应相对路径；
`must_keep` 是结构化核对（论文页数、证据页、引文/数字核对、图表数、模板继承、渲染状态）；
认不出的键写 `null` 并进 `output_contract_notes`，绝不把契约说明文案抄到顶层。
`case_id` 兼容 `case_id`/`caseId`/`caseID`/`id`；开跑先写骨架，收尾写 `stage=finalized`。

### 2.8 无 Office 与外部接管

没有 `soffice` 时：`status=partial`、`render.unavailable_reason="office_backend_not_found"`，不伪造预览。
若环境提供外部 Office 渲染工具：先把 `slides.pptx` 导出到 `preview/slides.pdf`，再按 SKILL 第 6 节三行
`adopt_preview.py → render_check.py → finalize_result.py` 登记/核对/收尾；**不要重跑 `run.py`/`build_deck.py`**。
`pypdf` 回退等 `cannot_judge` 可能让状态仍为 `partial`，这是诚实状态。

## 3. 与题目评分维度的对应

- 实际效果（40）：claim/证据链/数字/图表编号 → E1–E4、C4；
- 使用增益（25）：同一份论文、同一模板下，Skill 产物与"直接粘贴段落"的基线产物对比：证据覆盖率、数字一致率、notes 覆盖率（见 `examples/example_comparison.md` 的本地对照口径）；
- 创新增益（15）：三条可复算的机制——证据闸门（引文逐字）、数字可追溯、备注-页面去重；均为脚本可重跑的判定，不是主观描述；
- 可靠体验（10）：异常表 + 降级路径 + `status` 字段如实反映 partial；
- 生态贡献（10）：schema、预算、示例、`REFERENCE.md` 与可复用的 12 个脚本。

## 4. 已知限制

1. `pdftotext -layout` 对纯图页（扫描页）抽不出文字：`paper_ground.py` 会给出 `chars` 很小的页；无 `pdftotext` 时回退 `pypdf`（不保留版面），需人工核对或跳过；
2. 题注识别是启发式的：不同出版社（"Fig. 1." vs "Figure 1 |"）可能需要补正则；
3. 溢出预算是字符级启发式，不是排版测量：真正是否溢出以 PDF/PNG 预览为准；
4. 表格页只做透传（论文表格单元格文字），不做重新排版；
5. 备注去重基于 3-gram，对中英混排的短备注可能偏高（阈值 0.35 可调 `--budget`）。

## 5. 维护

- 改动 `outline_schema.json` 的字段时，同步 `outline_lint.py` 的必填判断；
- 改 `style_budget.json` 的阈值不需要改代码（`outline_lint.py` 每次读取）；
- 版本：1.1（2026-12，新增 run.py 两段式/骨架/契约真值/版式与渲染核对/外部预览接管）。
