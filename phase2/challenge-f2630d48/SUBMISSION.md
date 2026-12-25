# SUBMISSION｜科研图片文字修正与中英双语排版（figure-text-bilingual-layout）

## 好任务

**面向的场景**：科研图稿里的文字标签出错或需要换语言——拼写错（Temprature → Temperature）、符号/上下标/单位遗漏或写法不规范（℃ / °C、kPa、mg L⁻¹、⁻¹、±）、短标签换长标签（Sampl → Sample ID、缩写展开）、把标签做成中文 / 英文 / 中英双语版本。输入已经给定：原图、目标标签及其位置框或对象说明、准确的替换文字或已确认的中英对照表、字体要求、目标输出语言版本。

**典型输入 → 期望产出**：`/input`（原图 + `case.json` + `task.md`）→ `/app/output` 里：**更新文字后的图片**（只做要求的语言版本）、**标签核对结果** `label_check.json`（逐项：目标标签、实际文字、是否正确、语言版本、字号/行数/是否放得下/是否重叠）、`result.json`（`case_id` + 满足 `output_contract` 的全部真实字段值）、以及可复核的中间件（`label_plan.json`、`edit_spec.json`、`overlay.svg`、`prompt_for_image_model.md`、`report.md`）。

**不处理**：不自行翻译科学术语、不定新译名、不为缩短长度删科学限定语（单位/条件/显著性/上下标）、不改数据或图形与指示关系、不生成未要求的语言版本；不做“文字对不对”的科学判断（给定文字为准）；位图路线不做整图重绘。

**为什么值得做**：生图模型直接“画字”在长标签、符号、上下标、双语混排上错字率高，而且容易把整图风格改掉。科研图稿对**逐字符准确**和**非目标区域不变**是硬要求。把“文字与排版”从生图模型手里拿回来（精确字符串校验 + 换行/字号拟合 + SVG 文字层/本地合成），让生图模型只做它擅长的背景与局部纹理，才能同时满足四个评分点：文字/数字/符号准确、语言版本严格、排版清楚、非目标图形与关系不变。

## 好作品

**入口**：`SKILL.md`（六步流程 + 硬规则）｜**脚本**：`scripts/run_g04.py`（一条命令：读 case → 语言/标签/对照表解析 → 排版拟合 → 落图 → 标签核对 → `result.json`）；`scripts/layout_kit.py`（纯标准库工具箱）；`scripts/check_output.py`（产物硬检查）。**资源**：无外部权重/模型；`reference.md` 记录字段别名、排版规则与路线细节；`examples/` 是合成样例。

| 组件 | 作用 |
|---|---|
| `run_g04.py` | 解析 `case.json`（`language`/`labels`/`glossary`/`fonts`/`output_contract`，兼容多种别名）→ 写 partial 骨架 `result.json` → 逐标签合成目标文字（`text_zh`/`text_en`/`bilingual`/`replacement` 拆分/对照表）→ 换行+字号阶梯拟合 → 按源图类型落图 → `label_check.json` → `edit_spec.json` / `prompt_for_image_model.md` / `report.md` → 契约字段与 `required_files` → 覆盖 `result.json`；异常也 exit 0 |
| `layout_kit.py` | `norm_lang`（语言要求归一）、`split_bilingual`、`build_label_texts`（只取给定文本）、`check_language`（严格版本判定）、`tokenize`（数字+单位成组不拆）、`wrap_lines`、`fit_block`（字号阶梯：16/13→7 pt，宽/高双约束）、`norm_bbox`（xywh/xyxy/多种键名）、`overlap`、`overlay_svg`（同尺寸 `<text>` 文字层）、`svg_replace_text`（只替换唯一匹配的 `<text>`，多行 `<tspan>`，字号同步）、`pil_composite`（可选：框外环带中位色擦字 + TrueType 重绘） |
| `check_output.py` | 校验：`result.json` 必备字段；每标签 `actual == required`（按语言版本）、`exact_match`、`language_ok`、`fits_in_box`、`inside_canvas`、无 `overlaps`；`updated_image` 存在且合法（SVG 需含每行文字）；**源 SVG 的非目标文字未被改动**；`report.md`；`output_contract` 字段齐全且不是说明文字；`required_files` 文件存在 |

**主要判断规则**：
- **语言版本**：`zh`（必有中文且无拉丁字母）/ `en`（必有拉丁字母且无中文）/ `bilingual`（中文行 + 英文行）；case 未给时按标签文本推断并写 `uncertainty`；`--lang` 可覆盖。
- **目标文字来源**：条目自带分语言字段 → 一行双语拆成 zh/en → 已确认对照表（`glossary`）按原文/替换文本查 → 否则把给定替换文本原样用于该语言并标注 `*_not_translated`；若与语言版本冲突标 `LANG_CONFLICT_*` 并如实 `language_ok=false`。
- **落图路线**：SVG 源 → 直接改 `<text>`（非目标元素零改动）；位图源 → `overlay.svg` 文字层 + 生图提示词，装了 Pillow 且找到字体时再合成 `updated.png`；无源图 → 只给计划/核对并 `partial`。
- **状态**：`success` = 有标签、逐字一致、语言全过、且生成了图；否则 `partial` 并写 `uncertainty`。

**如何调用并复用**：`SKILL.md` 第 0 节用 `$SKILL_DIR` 绝对定位脚本，新案例只换 `--input`；识别错了用窄参数（`--lang`、`--bbox-mode`、`--font-zh/--font-en`、`--base-size`、`--canvas`、`--no-raster`）。

## 好效果

**本地合成样例（自造，**不是**官方测试案例，无任何官方分数）**——`examples/` 是前两例的输入与输出：

| 样例 | 形态 | 实际结果 |
|---|---|---|
| en_svg（英文错字/单位修正） | SVG 柱状图，3 个错字标签（`Temprature (°C)`→`Temperature (°C)`、`Presure (kPa)`→`Pressure (kPa)`、`Sampl`→`Sample ID`），非目标文字 `Test group` | `exact 3/3`、`language_ok 3/3`、`fit 3/3`；`updated.svg` 只改这 3 个 `<text>`（字号同步为 14.4/13.9/12.9），旧错字消失、`Test group` 保留；`check_output` PASS |
| bi_svg（中英双语） | SVG 柱状图，3 个标签：(a) `text_zh`+`text_en` 字段 (b) 单行 `水灰比 \| Water–binder ratio` (c) 只给原文、靠已确认对照表 `龄期→Curing age` | `exact 3/3`、`language_ok 3/3`；`updated.svg` 每个标签两行 `<tspan>`（`抗压强度 (MPa)`+`Compressive strength (MPa)`、`水灰比`+`Water–binder ratio`、`龄期`+`Curing age`）；非目标文字 `Group` 保留；PASS |
| bi_png（位图双语） | 640×400 PNG 柱状图（Pillow 生成），标签 `Temprature (C)`、`Group A` → 中英双语 | 本机有 Pillow + 字体 → `pil_composite` 产出 `updated.png`（框内擦旧字、重绘中英两行），`exact 2/2`、`language_ok 2/0` 全过；同尺寸 `overlay.svg`、`prompt_for_image_model.md`、`edit_spec.json` 一并产出；PASS |
| noimg（无源图） | 只有 `case.json` | `status=partial`、`exact 1/1`、`language_ok 1/1`，写明未生成图片；`check_output` 降级为 PARTIAL（0 问题） |
| conflict（语言冲突） | 要求英文但给定替换文本是中文、无英文来源 | 不自我翻译：`language_ok=false`、`status=partial`、`uncertainty` 记 `LANG_CONFLICT_*`/`*_not_translated`，`check_output` 报 FAIL（提醒人工） |

**已知限制**：① 字宽是 em 系数估算（±5–10%），真实字体更宽时可能略挤——`check_output` 只核“估算宽 ≤ 框宽”，不替代逐图目检；② 位图合成需要 Pillow 与字体文件（找不到中文字体时只给 SVG 文字层）；③ 源 SVG 里 `<text>` 若已含 `<tspan>` 或文字与给定 `original` 不一致会走 overlay 路线并在 notes 写明；④ 生图模型的输出文字**不被信任为逐字准确**，脚本从不让生图结果直接充当核对结果；⑤ 只在本地合成样例上验证过，未在官方隐藏案例上运行，不报任何基准分。
