---
name: figure-text-bilingual-layout
description: 科研图片文字修正与中英双语排版（G04）：给定原图、目标标签与其位置框、准确的替换文字或已确认的中英对照表、字体与目标语言版本，产出（1）更新文字后的图片（只做要求的语言版本）、（2）逐标签核对结果 label_check.json（目标标签/实际文字/是否正确/语言版本/字号与换行/是否重叠）、（3）符合平台约定的 result.json。做法是“先算文字与排版、再落图”：精确文字校验（不翻译术语、不删科学限定语、语言版本严格按输入）+ 换行与字号阶梯拟合 + SVG 文字层替换/叠加（矢量源直接改 <text>、位图源给同尺寸 overlay.svg 与 Pillow 可选合成）+ 生图模型只负责背景/局部纹理的最小提示词。适用于改错字、补单位/上下标、短标签换长标签、中文/英文/中英双语版本的图稿文字修正任务。
---

# 科研图片文字修正与中英双语排版（figure-text-bilingual-layout）

## 什么时候用

`/input` 里有：原图（SVG/PNG/JPG/PDF 等）、`case.json`（目标标签列表 + 每个标签的准确替换文字或已确认的中英对照 + 位置框 + 字体要求 + 目标语言版本）、`task.md`。
你要交付：**更新文字后的图片** + **标签核对结果** + `result.json`。适用于拼写/符号/单位修正、短标签换长标签、中文/英文/中英双语版本排版。

## 硬规则（先读，违反即扣分）

1. **文字只取给定内容**：目标文字 = case 给的替换文本 / 分语言字段 / 已确认对照表。**不自行翻译术语、不改写、不缩写、不为缩短长度删限定语**（单位、条件、显著性标记、上下标、±、% 都要原样）。
2. **语言版本严格按输入**：只做案例要求的版本（`zh` / `en` / `bilingual` 三者之一）；**不能因为提示词用中文提问，就把要求保持英文的图稿改成中文**；required=`en` 而给定文本含中文、或 required=`zh` 而文本是拉丁字母时，脚本会如实标 `language_ok=false` 并在 `uncertainty` 写冲突——此时优先用 case 的分语言字段/对照表，仍缺就保持给定文本并报告，**绝不自己翻译补全**。
3. **不动非目标**：只改目标标签；图形、颜色、图例、坐标轴、指示线/箭头关系、其它文字保持原样（SVG 源用脚本只替换匹配的 `<text>`，其它元素零改动；位图路线只擦目标框内区域）。
4. **落盘先保底**：`run_g04.py` 开头先写 `status=partial` 骨架的 `/app/output/result.json`，结束按实际完成度覆盖为 `success`/`partial`，异常也 exit 0。
5. **如实报告**：字宽是估算（±5–10%）；框内放不下、无源图、无 Pillow/字体、语言冲突等都要写进 `uncertainty`，不谎称“已完成渲染核对”。

## 0. 定位 Skill 目录（先只定位，不要在这一步跑分析/自查）

```bash
SKILL_DIR="$(dirname "$(find /skills -name run_g04.py 2>/dev/null | head -1)")/.."
SKILL_DIR="$(cd "$SKILL_DIR" && pwd)"                  # 例如 /skills/weekly-skill
test -f "$SKILL_DIR/scripts/run_g04.py" && echo "skill scripts located: $SKILL_DIR/scripts"
# 注意：此处只定位脚本；check_output.py 要等 run_g04.py 产出后再跑（见第 1 节）
```

`/input` 只读；临时文件写 `/app/work`，产物写 `/app/output`。

## 1. 六步流程（照做）

1. **读题**：`/input/task.md` + `/input/case.json`。确认三件事并写进 `/app/work/task_read.json`：
   - **语言版本**：`case.language` / `output_language` / `target_language` / `语言版本` → `zh` / `en` / `bilingual`；
   - **目标标签**：`labels` / `label_edits` / `edits` / `replacements` …（每条：`id`、`original`、`replacement` 或 `text_zh`+`text_en` 或 `bilingual`、`bbox/box/region`、`font`、`size`）；
   - **对照表**：`glossary` / `bilingual_pairs` / `中英对照表`（只用于查已确认译法，不用于自己造译名）。
2. **跑底座**（一次命令产出计划 + 核对 + 图）：
   ```bash
   python3 "$SKILL_DIR/scripts/run_g04.py" --input /input --out /app/output --work /app/work
   ```
   可选窄参数（识别不对才用）：`--lang zh|en|bilingual`（覆盖语言推断）、`--bbox-mode xywh|xyxy`（位置框写法）、`--font-zh` / `--font-en`（字体名）、`--base-size`（起始字号）、`--canvas W,H`（读不到图片尺寸时）、`--no-raster`（位图不做 Pillow 合成）。
3. **看图与计划**：打开 `/app/output/label_plan.json`（每标签：目标文字、语言、行分割、字号、框、是否放得下）与 `/app/output/overlay.svg`（同尺寸文字层）；若某标签 `fits=false` 或与别的框重叠：先试更合适的字号/框（`--base-size`、改 case 允许的框内字号阶梯），不要删字。
4. **按源图类型落图**（脚本自动选，你只需核对）：
   - **源是 SVG**：脚本直接替换匹配的 `<text>`（多行用 `<tspan>`，字号同步为拟合值）→ `updated.svg`。SVG 里找不到原文字或有多个同名文字 → 该标签改走 `overlay.svg` 并在 `label_check.json.notes` 写明。
   - **源是位图**：脚本输出同尺寸 `overlay.svg`（文字层）+ `prompt_for_image_model.md`；若运行环境有 Pillow 且有字体 → 再合成 `updated.png`（目标框内用框外环带中位色擦旧字再画新字）。**优先用 `updated.png`**；没有 Pillow 时：若 Harness 有生图/改图工具，把 `prompt_for_image_model.md` 当提示词让它只改目标框内文字（或背景局部修复），再把你手上的 `overlay.svg`/文字层作为逐字准确的文字依据；**生图模型画出的字必须逐字符核对**（长标签、符号、上下标常画错），对不上就以本地文字层为准，并在 `uncertainty` 写明。
5. **自查**：`python3 "$SKILL_DIR/scripts/check_output.py" --out /app/output --input /input` → 要 `CHECK PASS`（逐字一致、语言版本、框内放得下、无重叠、图存在、非目标 SVG 文字未改、契约字段齐全）。
6. **交结果**：`/app/output/result.json`（含 `case_id`、`status`、`language`、`labels[]`、`label_check`、`artifacts`、`output_contract` 字段、`uncertainty`、`change_log`）。

## 产物

| 文件 | 内容 |
|---|---|
| `updated.svg` / `updated.png` / `overlay.svg` | 更新文字后的图（SVG 源：直接改 `<text>`；位图：Pillow 合成 PNG，或同尺寸 SVG 文字层） |
| `label_check.json` | **标签核对结果**：每项 `label_id / position_bbox / original_text / required_text{zh,en} / actual_rendered_text / exact_match / language_required / language_ok / font_size / n_lines / fits_in_box / inside_canvas / overlaps / notes`；顶层 `n_targets / n_exact / n_language_ok / n_fit_ok / all_exact / all_language_ok / all_fit / summary` |
| `label_plan.json` | 排版计划：行分割、每行字号与估算宽度、位置、来源标注（`text_source` 记是否来自 replacement / 双语字段 / 对照表） |
| `edit_spec.json` | 给生图/编辑工具的最小规格（bbox、旧文字、新文字、行、字号、字体、硬约束） |
| `prompt_for_image_model.md` | 给生图/改图模型的逐标签提示词（只改目标框，逐字符等于给定文字，语言版本唯一） |
| `report.md` | 中文处理报告（逐标签核对表 + 文件清单 + 局限） |
| `result.json` | 平台约定的结果元数据（契约字段真实值或 null，绝不填说明文案） |

## 排版规则（脚本内固定，可复算）

- **换行**：拉丁文按词、中文按字；**数字与其单位成组不拆**（`100 °C`、`50 mg L⁻¹`、`37%` 等不会被拆到两行）；单 token 超宽才按字符硬切。
- **字号阶梯**：从 `base_size`（case 给定，或 `min(框高×0.55, 16/13)`）每次 −0.5 pt 往下试到 `0.55×base`（下限 7 pt），直到每行宽 ≤ 框宽且总行高 ≤ 框高。
- **双语排法**：中文行在上、英文行在下，英文 0.9× 中文字号，行距 1.22；中文最多 2 行、英文最多 3 行；只做案例要求的版本（`bilingual` 才两语言都出）。
- **位置**：以给定框为容器——水平居中于框（`x=框中心`，`text-anchor="middle"`）、垂直居中（放不下时顶部对齐）；无框时用左上默认区域并在 `uncertainty` 注明。
- **核对**：逐标签比较“实际文字（拼接各行）”与“要求文字”（去空格后）→ `exact_match`；语言版本 → `language_ok`；框内是否放得下、是否越界、两两框重叠 >15% 记为 `overlaps`。

## 出问题时的自查顺序

1. `check_output.py` FAIL → 看 `check_report.json.issues`：文字不一致 → 看 `label_plan.json` 的 `text_source`（是不是把错字当成了替换文本）；语言不符合 → 看 case 的语言字段是否被 `--lang` 覆盖错；框内放不下 → 缩小 `--base-size` 或核对框是否正确；SVG 缺标签行 → 该标签走 overlay（看 notes）。
2. `result.json.status=partial` → 看 `uncertainty`：无源图 / 语言冲突 / 无 Pillow 字体 / 缺标签列表。
3. 源 SVG 找不到原文字 → 原文字可能带 `tspan` 或空格差异：看 `/app/output/overlay.svg`，必要时在 `case.original` 里换成 SVG 里出现的原样文字后重跑（`original` 只用于定位，不参与输出）。

## 边界（不做什么）

- 不翻译术语、不定新译名、不删科学限定语、不改数据/图形/指示关系；不生成未要求的语言版本。
- 不做科学内容判断（哪条曲线对、数字是否该改）：只改“给定文字”，给定文字本身是否有科学问题由输入负责。
- 位图合成只擦目标框内区域并重绘文字，**不做整图重绘**；需要整图风格的局部修复时才用生图工具，且以本地文字层为逐字准绳。
- 字宽为估算，不等于真实字体度量；PNG 合成需要 Pillow 和可找到的中文字体（环境变量 `G04_FONT_ZH` / `G04_FONT_EN` 可指定字体文件）。

## 依赖

Python 3 标准库（json/os/re/sys/unicodedata/argparse/shutil）；位图合成可选 Pillow（没有则走 SVG 文字层 + 生图提示词）。

## 更多

`reference.md`（case 字段别名、字号/换行细节、SVG/PNG 路线、result.json 字段、常见错误）｜`examples/`（合成样例的输入与输出；本地自测，**不是**官方测试案例）｜`SUBMISSION.md`
