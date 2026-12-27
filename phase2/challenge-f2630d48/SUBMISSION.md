# SUBMISSION｜科研图片文字修正与中英双语排版（figure-text-bilingual-layout）

## 好任务

**面向的场景**：科研图稿里的文字标签出错或需要换语言——拼写错（Temprature → Temperature）、符号/上下标/单位遗漏或写法不规范（℃ / °C、kPa、mg L⁻¹、⁻¹、±）、短标签换长标签（Sampl → Sample ID、缩写展开）、把标签做成中文 / 英文 / 中英双语版本。输入已经给定：原图、目标标签及其位置框或对象说明、准确的替换文字或已确认的中英对照表、字体要求、目标输出语言版本。

**典型输入 → 期望产出**：`/input`（原图 + `case.json` + `task.md`）→ `/app/output` 里：**更新文字后的图片**（只做要求的语言版本）、**标签核对结果** `label_check.json`（逐项：目标标签、实际文字、是否正确、语言版本、字号/行数/是否放得下/是否重叠、字体与背景情况）、`result.json`（`case_id` + 满足 `output_contract` 的全部真实字段值）、以及可复核的中间件（`label_plan.json`、`edit_spec.json`、`overlay.svg`、`prompt_for_image_model.md`、`report.md`）。

**不处理**：不自行翻译科学术语、不定新译名、不为缩短长度删科学限定语（单位/条件/显著性/上下标）、不改数据或图形与指示关系、不生成未要求的语言版本；不做“文字对不对”的科学判断（给定文字为准）；位图路线不做整图重绘。

**为什么值得做**：生图模型直接“画字”在长标签、符号、上下标、双语混排上错字率高，而且容易把整图风格改掉。科研图稿对**逐字符准确**和**非目标区域不变**是硬要求。把“文字与排版”从生图模型手里拿回来（精确字符串校验 + 可读字号优先的换行/字号拟合 + 安全外扩框 + SVG 文字层/本地合成），让生图模型只做它擅长的背景与局部纹理，才能同时满足四个评分点：文字/数字/符号准确、语言版本严格、排版清楚、非目标图形与关系不变。

## 好作品

**入口**：`SKILL.md`（六步流程 + 硬规则 + 生图/改图使用纪律）｜**脚本**：`scripts/run_g04.py`（一条命令：读 case → 语言/标签/对照表/字体解析 → 排版拟合（含安全外扩）→ 落图 → 标签核对 → `result.json`）；`scripts/layout_kit.py`（纯标准库工具箱）；`scripts/check_output.py`（产物硬检查）。**资源**：无外部权重/模型；`reference.md` 记录字段别名、排版规则与路线细节；`examples/` 是合成样例。

| 组件 | 作用 |
|---|---|
| `run_g04.py` | 解析 `case.json`（`language`/`labels`/`glossary`/`fonts` 别名、`output_contract`）→ 写 partial 骨架 `result.json` → 逐标签合成目标文字（`text_zh`/`text_en`/`bilingual`/`replacement` 拆分/对照表）→ `fit_block` 拟合，放不下时 `expand_bbox` 安全外扩并重拟合 → 按源图类型落图 → `label_check.json` → `edit_spec.json` / `prompt_for_image_model.md` / `report.md` → 契约字段与 `required_files` → 覆盖 `result.json`；异常也 exit 0 |
| `layout_kit.py` | `norm_lang`、`split_bilingual`（只拆真英文，`(MPa)` 不拆）、`build_label_texts`、`check_language`（允许 °C/MPa/CO₂/±/上下标，纯符号标签语言中性）、`normalize_text`/`compact_text`/`join_rendered`（逐字比较规范化）、`tokenize`（数字+带指数的单位成组不拆）、`wrap_lines`（含行首行尾禁则）、`fit_block`（可读字号下限 `min(base, max(11pt, 0.75×base))`，先 2/3 行再 3/4 行）、`svg_replace_text`（含 `<tspan>` 源按纯文字匹配，写 `font-size`/`font-family`）、`svg_text_boxes`（估计文字框供外扩避让）、`find_font_file`（字体族→文件映射）、`pil_composite`（均匀背景平涂 / 非均匀背景行向渐变填补） |
| `check_output.py` | 校验：`result.json` 必备字段；每标签 `actual == required`（与 `run_g04` 同一规范化，**不删空格**；只差空格会单独报「只差空格」）、`exact_match`、`language_ok`、`fits_in_box`、`inside_canvas`、无 `overlaps`；`updated_image` 存在且合法（SVG 需含每行文字）；**源 SVG 的非目标文字未被改动**（去空白对照，覆盖含 `<tspan>` 的源）；`report.md`；`output_contract` 字段齐全且不是说明文字；`required_files` 文件存在 |

**主要判断规则**：
- **语言版本**：`zh`（有中文且无整句拉丁文）/ `en`（有拉丁文或仅数字符号且无中文）/ `bilingual`（中文行 + 英文行）；单位/符号/化学式（`°C`、`MPa`、`CO₂`、`±0.05`、`10⁻³ s⁻¹`）不算语言混用；case 未给时按标签文本推断并写 `uncertainty`；`--lang` 可覆盖。
- **目标文字来源**：条目自带分语言字段 → 一行双语拆成 zh/en → 已确认对照表（`glossary`）按原文/替换文本查 → 否则把给定替换文本原样用于该语言并标注 `*_not_translated`；若与语言版本冲突标 `LANG_CONFLICT_*` 并如实 `language_ok=false`；**绝不自动翻译**。
- **字号与框**：可读字号优先（≥0.75×base 且 ≥11pt，base 本身更小时以 base 为下限），先 2–3 行折行；下限仍放不下才在画布内、避让其它标签/文字框做安全外扩，写进 `box_expanded` 与 `uncertainty`；不靠删字、不一路缩到 7pt。
- **字体**：case 的 `fonts`/`font_requirements`/`font`/`font_family`/`font_name`/`typeface`/`字体`（值可为 `{zh,en}`、`{family:…}`、字符串、列表，标签级可覆盖）→ SVG `font-family`（多行每行 `<tspan>` 可各带字体）、Pillow 字体族映射、`edit_spec.font_requirements`、生图提示词。
- **落图路线**：SVG 源 → 直接改 `<text>`（非目标元素逐字节不动）；位图源 → `overlay.svg` 文字层 + 生图提示词，装了 Pillow 且找到字体时再合成 `updated.png`；无源图 → 只给计划/核对并 `partial`。
- **背景与生图**：目标框外 4px 环带采样判定均匀/非均匀（`background{mode,std,uniform}`）；非均匀改用行向渐变填补，并在 `uncertainty` 与提示词里要求改用生图局部修复 + **生成后逐标签视觉核对（拼写/符号/上下标/位置/背景），最多 3 次重试，仍不行回退本地文字层**。
- **状态**：`success` = 有标签、逐字一致、语言全过、且生成了图；否则 `partial` 并写 `uncertainty`。

**如何调用并复用**：`SKILL.md` 第 0 节用 `$SKILL_DIR` 绝对定位脚本，新案例只换 `--input`；识别错了用窄参数（`--lang`、`--bbox-mode`、`--font-zh/--font-en`、`--base-size`、`--canvas`、`--no-raster`）。

## 好效果

**本地合成样例（自造，**不是**官方测试案例，无任何官方分数）**——`examples/` 是前两例的输入与输出（v2 代码重跑后的实际输出）：

| 样例 | 形态 | 实际结果 |
|---|---|---|
| en_svg（英文错字/单位修正） | SVG 柱状图，3 个错字标签（`Temprature (°C)`→`Temperature (°C)`、`Presure (kPa)`→`Pressure (kPa)`、`Sampl`→`Sample ID`），非目标文字 `Test group` | `exact 3/3`、`language_ok 3/3`、`fit 3/3`；`updated.svg` 只改这 3 个 `<text>`（字号 16.0 / 15.4 / 14.3，均为原字号未缩），`Test group` 原样保留；`check_output` PASS |
| bi_svg（中英双语） | SVG 柱状图，3 个标签：(a) `text_zh`+`text_en` 字段 (b) 单行 `水灰比 \| Water–binder ratio` (c) 只给原文、靠已确认对照表 `龄期→Curing age` | `exact 3/3`、`language_ok 3/3`；`updated.svg` 每标签两行 `<tspan>`，中文字号 13.0/16.0/16.0、英文 0.9×，且每行 `<tspan>` 各带字体（中文 `Noto Sans CJK SC`、英文 `Arial`）；`Group` 原样保留；PASS |
| bi_png（位图双语） | 640×400 PNG 柱状图（Pillow 生成），标签 `Temprature (C)`、`Group A` → 中英双语 | 本机有 Pillow + 字体 → `pil_composite` 产出 `updated.png`（框内擦旧字、重绘中英两行，背景判定 flat），`exact 2/2`、`language_ok 2/2` 全过；同尺寸 `overlay.svg`、`prompt_for_image_model.md`、`edit_spec.json` 一并产出；PASS |
| noimg（无源图） | 只有 `case.json` | `status=partial`、`exact 1/1`、`language_ok 1/1`，写明未生成图片；`check_output` 降级为 PARTIAL（0 问题） |
| conflict（语言冲突） | 要求英文但给定替换文本是中文、无英文来源 | 不自我翻译：`language_ok=false`、`status=partial`、`uncertainty` 记 `LANG_CONFLICT_*`/`*_not_translated`，`check_output` 报 FAIL（提醒人工） |

**对抗压测（v2 精修，样本在任务目录 `diag/stress_tests/`，不进本包；均为本地合成数据）**：

| 压测 | 设置 | 实际结果 |
|---|---|---|
| S1 短→长 | `T` → `Temperature (°C)`，框 80×22，邻近标签框在下方 | 折行 1 行 + 安全外扩到 83.8×22；字号 11.1 pt（base 12.1，比值 0.92，下限 11 pt）；`fits=true`；与邻框重叠 0%；`font-family="Times New Roman"` 写入 SVG；check PASS |
| S2 符号/上下标 | SVG 源 5 标签：`10-3 s-1→10⁻³ s⁻¹`、`CO2→CO₂`、`uM→μM`、`+-0.05→±0.05`、`37 C→37 °C` | `exact_match` 全 true 且 `actual_rendered_text` 与要求逐字符相同；`updated.svg` 含五个目标符号串；非目标 `rate` 保留；check PASS |
| S2b `<tspan>` 源 | 源里写作 `10<tspan>-3</tspan><tspan> s-1</tspan>` | 走 `svg_text_replace` 命中，更新为 `10⁻³ s⁻¹`；非目标 `Control` 保留；check PASS |
| S3 三语言 | 同一图分别要求 `zh` / `en` / `bilingual`，标签给 `text_zh`+`text_en` | zh 版只出中文（不含英文），en 版只出英文，bilingual 两语言都有；`language_ok` 全 true；各自 check PASS |
| S4a 渐变背景 PNG | 垂直渐变底图 + Pillow 合成 | 环带判定 `mode=gradient`（std 5.64、上下中位色差 >8）；行向渐变填补产出 `updated.png`；`uncertainty` 写明非均匀与生图纪律；check PASS |
| S4b 密集 SVG + 别名字体 | 每标签框紧邻非目标文字；`font_requirements={"zh":{"family":"SimHei"},"en":"Times New Roman"}` | 非目标 3 个 `<text>` 逐字节不变；安全外扩后与邻近文字框重叠 0%；`font-family="SimHei"` 写入 SVG；`edit_spec.font_requirements` 识别为 `{zh: SimHei, en: Times New Roman}`；提示词含字体与「最多 3 次」；check PASS |
| S5 空格闸 | 人为删掉 `actual_rendered_text` 的空格后跑 check | `check_output` rc=1，报「只差空格（exact_match 应为 false）」——去空格比较不再掩盖真实空格差异 |
| U 单元 | 规范化/拼接/token 直接断言 | `温度+梯度→温度梯度`；`0.1% + DMSO→0.1% DMSO`；`normalize` 不删空格；`10⁻³ s⁻¹`、`50 mg L⁻¹` 各为单 token |
| 回归 | 旧 5 例（en_svg / bi_svg / bi_png / noimg / conflict） | 全部与预期一致，`FAILS: 0` |

**已知限制**：① 字宽是 em 系数估算（±5–10%），真实字体更宽时可能略挤——`check_output` 只核“估算宽 ≤ 框宽”，不替代逐图目检；② 位图合成需要 Pillow 与字体文件（找不到中文字体时只给 SVG 文字层）；Pillow 用系统字体，case 指定字体在环境中不存在时用替代字体（`run_log.txt`/`uncertainty` 写明）；③ 源 SVG 的 `<text>` 若带 `<tspan>`，会按去标签纯文字匹配并整体替换为新文字（旧的 tspan 样式不再保留）；仍匹配不上才走 overlay 路线并在 notes 写明；④ 外扩框只避让其它标签框与（SVG 源）估计文字框，**不避让矢量图形元素**，位图路线完全看不到图形，可能与图形相邻，需人工微调或生图局部修复；⑤ 生图模型的输出文字**不被信任为逐字准确**：脚本要求逐标签视觉核对、预算内最多重试 3 次，仍不行回退本地文字层并写明，生图结果从不直接充当核对结果；⑥ 只在本地合成样例与对抗压测上验证过，未在官方隐藏案例上运行，不报任何基准分。
