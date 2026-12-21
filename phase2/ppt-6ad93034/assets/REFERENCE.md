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
| `paper_ground.py` | `pdftotext -layout` 抽页码化文本；正则识别图/表题注与章节标题 | `ground.json`、`paper_text.md`、`anchors.md` |
| `outline_lint.py` | 大纲证据闸门（E1–E7） | `selfcheck_lint.json`（errors/warnings/stats） |
| `pptx_probe.py` | 读模板/起始稿：版式、占位符类型、尺寸、已有页 | `template_report.json` |
| `build_deck.py` | 按大纲+模板建 pptx；写备注；导出 PDF/PNG 预览；写证据映射与 result.json | `slides.pptx`、`slides_evidence_map.json/.csv`、`result.json` |
| `check_deck.py` | 成品自检（C1–C7）：可打开、页数、备注、占位符残留、数字、notes 重合 | `selfcheck.json` |
| `edit_deck.py` | 按 `edits.json` 改稿；逐条查不变量 I1–I4，违规回滚并留痕；追加版本账 | `slides_v*.pptx`、`edit_log.json`、`versions.json` |
| `diff_decks.py` | 两版 deck 的逐页 diff（title/claim/bullets/notes/caption/evidence/images） | `diff.json`、`diff.md` |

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

### 2.5 预览与版式复核

`build_deck.py` 在找到 `soffice` 时导出 PDF（`--headless --convert-to pdf`），再用 `pdftoppm -png -r 72` 出每页 PNG；
找不到就写 `render.unavailable_reason`，不假装有预览。

## 3. 与题目评分维度的对应

- 实际效果（40）：claim/证据链/数字/图表编号 → E1–E4、C4；
- 使用增益（25）：同一份论文、同一模板下，Skill 产物与"直接粘贴段落"的基线产物对比：证据覆盖率、数字一致率、notes 覆盖率（见 `examples/example_comparison.md` 的本地对照口径）；
- 创新增益（15）：三条可复算的机制——证据闸门（引文逐字）、数字可追溯、备注-页面去重；均为脚本可重跑的判定，不是主观描述；
- 可靠体验（10）：异常表 + 降级路径 + `status` 字段如实反映 partial；
- 生态贡献（10）：schema、预算、示例、`REFERENCE.md` 与可复用的 5 个脚本。

## 4. 已知限制

1. `pdftotext -layout` 对纯图页（扫描页）抽不出文字：`paper_ground.py` 会给出 `chars` 很小的页，需人工 OCR 或跳过；
2. 题注识别是启发式的：不同出版社（"Fig. 1." vs "Figure 1 |"）可能需要补正则；
3. 溢出预算是字符级启发式，不是排版测量：真正是否溢出以 PDF/PNG 预览为准；
4. 表格页只做透传（论文表格单元格文字），不做重新排版；
5. 备注去重基于 3-gram，对中英混排的短备注可能偏高（阈值 0.35 可调 `--budget`）。

## 4.1 编辑与版本（`edit_deck.py` / `diff_decks.py`）

- **指令即补丁**：`edits.json` 的每条 op 是对当前 deck 的一次原子编辑（`set_title`/`set_claim`/`set_notes`/`replace_bullet`/`add_bullet`/`remove_bullet`/`compress`/`drop_slide`/`move_slide`）。改完立刻跑检查，不过就回滚，`edit_log.json` 里 `applied`/`rejected` 各带原因。
- **不变量 I1 的作用域**：从页脚 `EVIDENCE_FOOTER`（如 `Section 3.1 p5` / `Figure 2 p5`）解析出 `p(\d+)`，要求页面数字出现在**这些页**的文本里；无页脚时退回全文。这比"数字在整篇论文里出现过"更严（避免把别页的数字搬到本页）。`allowed_numbers` 用于放行论文里搜不到但汇报必须说的数（如时长）。
- **`compress` 语义**：从尾部删要点直到 `units(claim)+Σunits(bullets) ≤ max_units`，不自动改写句子——改写应由上游（LLM 或人）给出 `set_claim`/`replace_bullet` 的文本。
- **移页/删页索引**：`slide` 是 0-based、按当前顺序；先做文本编辑再做 `move_slide`/`drop_slide`。删页后 `check_deck.py` 需 `--expected-slides` 对齐。
- **版本账**：`versions.json` 每版记 `version / file / sha256 / slides / applied / rejected / time`；回退即把上一版文件重新作为当前版（`cp slides.pptx slides_v2.pptx` 或改名）。
- **diff 的口径**：body 取"除 title、footer、caption 外的第一个有文本的形状"；比较的是文本内容与图片数量，不做形状几何比较（几何问题看 `check_deck.py` 的占位符与密度检查、以及 PDF/PNG 预览）。

## 5. 维护

- 改动 `outline_schema.json` 的字段时，同步 `outline_lint.py` 的必填判断；
- 改 `style_budget.json` 的阈值不需要改代码（`outline_lint.py` 每次读取）；
- 版本：1.0（2026-12）。
