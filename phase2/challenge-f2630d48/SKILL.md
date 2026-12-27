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
2. **语言版本严格按输入**：只做案例要求的版本（`zh` / `en` / `bilingual` 三者之一）；**不能因为提示词用中文提问，就把要求保持英文的图稿改成中文**；required=`en` 而给定文本含中文、或 required=`zh` 而文本是整句拉丁文时，脚本会如实标 `language_ok=false` 并在 `uncertainty` 写冲突——此时优先用 case 的分语言字段/对照表，仍缺就保持给定文本并报告，**绝不自己翻译补全**。单位/符号/化学式（`°C`、`MPa`、`CO₂`、`±0.05`、`10⁻³ s⁻¹`）不算语言混用；只有数字与符号的标签视为语言中性；括号里的单位（如 `抗压强度 (MPa)`）不会被当成英文拆出去。
3. **不动非目标**：只改目标标签；图形、颜色、图例、坐标轴、指示线/箭头关系、其它文字保持原样（SVG 源用脚本只替换匹配的 `<text>`，其它元素零改动；位图路线只擦目标框内区域）。
4. **落盘先保底**：`run_g04.py` 开头先写 `status=partial` 骨架的 `/app/output/result.json`，结束按实际完成度覆盖为 `success`/`partial`，异常也 exit 0。
5. **如实报告**：字宽是估算（±5–10%）；框内放不下、框已外扩、无源图、无 Pillow/字体、背景非均匀、语言冲突等都要写进 `uncertainty`，不谎称“已完成渲染核对”。**生图/改图模型给出的字必须逐字符核对**（拼写、大小写、数字/单位、上下标、希腊字母、位置、背景），错字或擦花就在预算内重试（最多 3 次），仍不行回退本地文字层并写明；不得把错字结果当成功交付。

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
3. **看图与计划**：打开 `/app/output/label_plan.json`（每标签：目标文字、语言、行分割、字号、`font_size_ratio`、`box_original`/`box_expanded`、`fits`、`text_source`）与 `/app/output/overlay.svg`（同尺寸文字层）。脚本已按“可读字号优先 + 2–3 行折行 + 安全外扩框”求解；若仍 `fits=false` 或与别的框重叠：看 `box_expanded` 是否被邻近标签挡住，必要时用 `--base-size` 或人工指定框/位置，**不要删字、不要把字号压到 7 pt**。
4. **按源图类型落图**（脚本自动选，你只需核对）：
   - **源是 SVG**：脚本直接替换匹配的 `<text>`（多行用 `<tspan>`，字号同步为拟合值）→ `updated.svg`。SVG 里找不到原文字或有多个同名文字 → 该标签改走 `overlay.svg` 并在 `label_check.json.notes` 写明。
   - **源是位图**：脚本输出同尺寸 `overlay.svg`（文字层）+ `prompt_for_image_model.md`；若运行环境有 Pillow 且有字体 → 再合成 `updated.png`（目标框内擦旧字再画新字）。擦除前先采目标框外 4 px 环带：亮度 std ≤10 且上下/左右中位色差 ≤8 判为**均匀背景** → 平涂中位色；否则判为**非均匀背景** → 按行用左右环带中位色线性插值的**渐变填补**，并把 `background.mode=gradient`、`std` 记入 `label_check.json`/`label_plan.json` 与 `uncertainty`。
     **优先用 `updated.png`**。若背景非均匀且合成后仍见色斑、或擦坏图形线条：若 Harness 有生图/改图工具，把 `prompt_for_image_model.md` 当提示词让它**只改目标框局部**，然后逐标签视觉核对（拼写、大小写、数字/单位/上下标/希腊字母、语言版本、位置、背景），发现错字或擦花就重试，**最多 3 次**；每次只修目标框、其余像素保持原样。3 次后仍不能逐字正确 → 回退本地文字层（`updated.png` / `overlay.svg`），并在 `uncertainty` 写明“生图文字不可靠，已回退本地文字层”。没有 Pillow 时同样按这条纪律做，`overlay.svg`/文字层是逐字准绳。
5. **自查**：`python3 "$SKILL_DIR/scripts/check_output.py" --out /app/output --input /input` → 要 `CHECK PASS`（逐字一致、语言版本、框内放得下、无重叠、图存在、非目标 SVG 文字未改、契约字段齐全）。
6. **交结果**：`/app/output/result.json`（含 `case_id`、`status`、`language`、`labels[]`、`label_check`、`artifacts`、`output_contract` 字段、`uncertainty`、`change_log`）。

## 产物

| 文件 | 内容 |
|---|---|
| `updated.svg` / `updated.png` / `overlay.svg` | 更新文字后的图（SVG 源：直接改 `<text>`；位图：Pillow 合成 PNG，或同尺寸 SVG 文字层） |
| `label_check.json` | **标签核对结果**：每项 `label_id / position_bbox / box_original / box_expanded / original_text / required_text{zh,en} / actual_rendered_text / exact_match / exact_match_compact / norm_rule / language_required / language_ok / font / font_required{zh,en} / font_size / font_size_ratio / min_readable_size / n_lines / background{mode,std,uniform} / fits_in_box / inside_canvas / overlaps / notes`；顶层 `n_targets / n_exact / n_language_ok / n_fit_ok / all_exact / all_language_ok / all_fit / summary` |
| `label_plan.json` | 排版计划：行分割、每行字号与估算宽度、位置、来源标注（`text_source` 记是否来自 replacement / 双语字段 / 对照表） |
| `edit_spec.json` | 给生图/编辑工具的最小规格（`font_requirements{zh,en}`、逐标签 bbox/box_expanded/旧文字/新文字/行/字号/font_size_ratio/background、硬约束） |
| `prompt_for_image_model.md` | 给生图/改图模型的逐标签提示词（只改目标框，逐字符等于给定文字，语言版本唯一） |
| `report.md` | 中文处理报告（逐标签核对表 + 文件清单 + 局限） |
| `result.json` | 平台约定的结果元数据（契约字段真实值或 null，绝不填说明文案） |

## 排版规则（脚本内固定，可复算）

- **换行**：拉丁文按词、中文按字；**数字与单位/符号成组不拆**（`100 °C`、`50 mg L⁻¹`、`10⁻³ s⁻¹`、`±0.05`、`CO₂` 等不会被拆到两行；指数/下标后缀 `⁻¹`、`²`、`₃` 算单位的一部分）；单 token 超宽才按字符硬切。行首行尾禁则：左括号/左引号不留行尾、右括号/句末标点不放行首。
- **字号阶梯（v2 改法，优先可读而非一路缩小）**：`base_size` = case 给定，或 `min(框高×0.55, 16/13)`。可读下限 = `min(base, max(11 pt, 0.75×base))`；从 base 每次 −0.5 pt 往下试到该下限，**每档先试中文 2 行/英文 3 行、再试中文 3 行/英文 4 行**合理折行，字号大者优先；放进「每行宽 ≤ 框宽且总行高 ≤ 框高」即停。**不再一路缩到 7 pt**；7 pt 仅作记录在案的绝对底线。
- **安全外扩框**：到可读下限仍放不下时，脚本在**画布内、不压其它标签框与（SVG 源）其它 `<text>` 估计框**（重叠 >2% 视为碰撞）的前提下把框对称外扩，再按同一阶梯拟合；外扩明细写进 `label_plan.json.box_expanded`（`from`/`to`/`why`）、`label_check.json` 的 `box_expanded` 与 `uncertainty`（注明位图路线无法避让图形元素）。外扩后仍放不下才标 `fits=false`，字号停在下限。
- **双语排法**：中文行在上、英文行在下，英文 0.9× 中文字号，行距 1.22；只做案例要求的版本（`bilingual` 才两语言都出）。
- **字体**：读 case 字体字段（`fonts` / `font_requirements` / `font` / `font_family` / `font_name` / `typeface` / `字体`，值可为 `{zh,en}`、`{family:…}`、字符串或列表；标签级 `font` / `font_name` 覆盖）→ 写入 SVG `font-family`（多行/双语每行 `<tspan>` 可各带字体）、Pillow 字体族映射（Arial / Times New Roman / Helvetica / SimHei / 微软雅黑 / 宋体 / Noto Sans CJK / 文泉驿 / DejaVu…）、`edit_spec.font_requirements`、`prompt_for_image_model.md`。
- **位置**：以（外扩后的）框为容器——水平居中（`x=框中心`，`text-anchor="middle"`）、垂直居中（放不下时顶部对齐）；无框时用左上默认区域并在 `uncertainty` 注明。
- **位图擦除与背景判断**：目标框外 4 px 环带采样，亮度 std ≤10 且上下/左右中位色差 ≤8 → 均匀背景，平涂中位色；否则非均匀 → 行向渐变填补（左右环带中位色线性插值），并触发「生图局部修复 + 强制视觉核对（≤3 次重试）」指引。
- **SVG 替换**：按纯文字比较定位 `<text>`（去标签后紧邻拼接与空格合并两种方式都比，因此源码里用 `<tspan>` 写上下标/分行的文字也能匹配）；只动纯文字等于目标原文字且唯一的 `<text>`，其它元素逐字节不动；单行直接写入，多行写成 `<tspan>` 并同步 `font-size`/`font-family`。
- **核对**：`actual_rendered_text` 由排版行按边界规则拼回（CJK–CJK、左括号/左引号之后、右括号/标点之前不加空格，其余加 1 个空格）；与要求文字做 **NFC + 空白折叠** 后逐字比较 → `exact_match`，**不删真实空格**；另记 `exact_match_compact`（去空白对照，只用于诊断换行/空格差异）与 `norm_rule`；要求文字直接取给定整句（不从未折行的行拼接）。语言版本 → `language_ok`（允许单位/符号/公式，纯符号标签语言中性）；另核框内放得下、画布内、两两框重叠 >15% 记为 `overlaps`。

## 出问题时的自查顺序

1. `check_output.py` FAIL → 看 `check_report.json.issues`：文字不一致 → 看 `label_plan.json` 的 `text_source`（是不是把错字当成了替换文本）；报「只差空格」→ 给定文字里的空格被改写（`exact_match_compact=true` 而 `exact_match=false`）；语言不符合 → 看 case 的语言字段是否被 `--lang` 覆盖错；框内放不下 → 先看 `box_expanded`，再用 `--base-size` 或人工指定框；SVG 缺标签行 → 该标签走 overlay（看 notes）。
2. `result.json.status=partial` → 看 `uncertainty`：无源图 / 语言冲突 / 无 Pillow 字体 / 缺标签列表。
3. 源 SVG 找不到原文字 → 脚本已按纯文字（含 `tspan` 去标签后）匹配；仍找不到时看 `/app/output/overlay.svg`，必要时把 `case.original` 换成 SVG 里出现的原样文字后重跑（`original` 只用于定位，不参与输出）。
4. `background.mode=gradient` 或生图结果有错字/擦花 → 按第 4 步纪律：局部重试 ≤3 次 + 逐字符视觉核对，仍不行回退本地文字层并写 `uncertainty`。

## 边界（不做什么）

- 不翻译术语、不定新译名、不删科学限定语、不改数据/图形/指示关系；不生成未要求的语言版本。
- 不做科学内容判断（哪条曲线对、数字是否该改）：只改“给定文字”，给定文字本身是否有科学问题由输入负责。
- 位图合成只擦目标框内区域并重绘文字，**不做整图重绘**；背景非均匀时只做行向渐变填补，需要纹理/背景自然衔接时才用生图工具做局部修复，且以本地文字层为逐字准绳、生成后逐字符核对（≤3 次重试）。
- 字宽为估算，不等于真实字体度量；PNG 合成需要 Pillow 和可找到的中文字体（环境变量 `G04_FONT_ZH` / `G04_FONT_EN` 可指定字体文件；字体族名按内置映射找系统字体，找不到时退回默认列表并在运行日志写明实际使用的字体文件）。- 外扩框只避让标签框与（SVG 源）估计文字框，位图路线不知道图形元素几何，可能仍与图形相邻；Pillow 画出的是系统字体，若 case 指定字体在环境中不存在则用替代字体（已在 `run_log.txt`/`uncertainty` 说明）。

## 依赖

Python 3 标准库（json/os/re/sys/unicodedata/argparse/shutil）；位图合成可选 Pillow（没有则走 SVG 文字层 + 生图提示词）。

## 更多

`reference.md`（case 字段别名、字号/换行细节、SVG/PNG 路线、result.json 字段、常见错误）｜`examples/`（合成样例的输入与输出；本地自测，**不是**官方测试案例）｜`SUBMISSION.md`
