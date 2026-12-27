# reference｜字段别名、排版规则、落图路线与 result.json

## 1. 命令行

```bash
SKILL_DIR="$(dirname "$(find /skills -name run_g04.py 2>/dev/null | head -1)")/.."
python3 "$SKILL_DIR/scripts/run_g04.py" --input /input --out /app/output --work /app/work [选项]
python3 "$SKILL_DIR/scripts/check_output.py" --out /app/output --input /input
```

| 选项 | 默认 | 说明 |
|---|---|---|
| `--input / --out / --work` | `/input` `/app/output` `/app/work` | Harness 约定路径 |
| `--lang zh\|en\|bilingual` | 读 case | 覆盖语言版本识别结果（只在 case 字段怪异时用） |
| `--bbox-mode auto\|xywh\|xyxy` | `auto` | 位置框写法：`[x,y,w,h]` 还是 `[x0,y0,x1,y1]`；auto 按是否超出画布判断 |
| `--font-zh` / `--font-en` | `Noto Sans CJK SC` / `Arial` | SVG `font-family` 与 PIL 字体查找提示 |
| `--base-size N` | 自动 | 起始字号（px）：默认 `min(框高×0.55, 16)`（文本≤24 字符）或 13 |
| `--canvas W,H` | 从图片读 | 读不到图片尺寸时指定画布 |
| `--no-raster` | 关 | 位图源不做 Pillow 合成，只出 `overlay.svg` |

`check_output.py` 退出码：0 = PASS 或 PARTIAL（status=partial 且无硬错）；1 = FAIL。写 `<out>/check_report.json`。

## 2. `case.json` 字段别名（`run_g04.py` 都认）

| 含义 | 键 |
|---|---|
| 语言版本 | `language` `output_language` `target_language` `lang` `output_lang` `output_version` `version` `语言` `输出语言` `目标语言` `语言版本`；值可为 `"en"` `"英文"` `"中文"` `"zh"` `"bilingual"` `"中英双语"` `"中文/英文"` 或 `{"zh": "...", "en": "..."}` |
| 源图 | `image` `input_image` `figure` `source_image` `image_path` `figure_path` `file` `base_image` `original_image` `input_figure` `图片` `原图` `图稿`；不写就扫 `/input` 里的 `.svg/.png/.jpg/.jpeg/.webp/.bmp/.tif/.tiff/.pdf` |
| 标签列表 | `labels` `label_edits` `edits` `replacements` `label_targets` `targets` `text_edits` `label_fixes` `text_fixes` `annotations` `items` `modifications` `changes` `labels_to_fix` `label_list` `文字修正` `标签` `标签列表` `修改项`；可以是 list，也可以是 dict（key 当 id） |
| 标签 id | `id` `label_id` `name` `label` `target` `target_id` `obj` `object` `key` `标签` `编号` |
| 原文字 | `original` `from` `old` `bad` `before` `wrong` `current` `source_text` `original_text` `错字` `原文` `原文字` |
| 目标文字 | `replacement` `to` `new` `after` `correct` `good` `fixed` `replace` `updated` `target_text` `replace_with` `new_text` `replacement_text` `text_new` `text` `正确文字` `替换文字`；分语言：`text_zh` `zh` `chinese` `cn` `zh_text` `中文` / `text_en` `en` `english` `en_text` `英文`；整句双语：`bilingual` `bilingual_text` `zh_en` `both` `双语`（`中文 | English`、`中文（English）`、`中文/English` 都能拆） |
| 对照表 | `glossary` `terms` `translation_table` `bilingual_pairs` `bilingual_table` `term_map` `name_map` `对照表` `中英对照表` `术语表` `中英对照`；`{中文: {zh, en}}`、`{中文: 英文}`、`[{zh, en}]`、`[[中文, 英文]]` |
| 位置框 | `bbox` `box` `rect` `region` `position` `location` `area` `label_bbox` `target_bbox` `coords` `bounding_box` `位置` `区域` `坐标`；`{x,y,w,h}` / `{x0,y0,x1,y1}` / `{x1,y1,x2,y2}` / `[x,y,w,h]` / `[x0,y0,x1,y1]` |
| 字体/字号 | `font` `font_family` `family` `font_path` `字体`；`font_size` `size` `fontsize` `字号`；全局 `fonts` `font_requirements` `font` `字体`（`{"zh": ..., "en": ...}` 或字符串） |
| 对齐 | `align` `anchor` `text_anchor` `对齐`（默认 `middle`） |
| 画布 | `canvas`（`[W,H]` 或 `{width,height}`） |
| 输出契约 | `output_contract`（dict 逐 key 或 list 逐项；支持 `required_files` 复制真实产物） |

## 3. 目标文字合成顺序（`build_label_texts`，不翻译）

1. 条目自带 `text_zh` / `text_en`（或别名）；
2. 条目 `bilingual` 字段 → `split_bilingual` 拆 zh / en；
3. `replacement` 一整句：同时含中文和拉丁字母 → 拆成 zh / en；只含一种 → 只填对应语言；
4. 用 `text_zh/en`、`replacement`、`original` 依次查 `glossary`（已确认对照表）；
5. 仍缺：`bilingual` 要求两语言而只给了一种 → 另一语言留空（`zh_missing_not_translated` / `en_missing_not_translated`，**不自动翻译**）；`en` 要求却只有中文文本 → 原样用并标 `LANG_CONFLICT_en_required_but_text_has_CJK`；`zh` 要求却只有拉丁文本 → 标 `LANG_CONFLICT_zh_required_but_text_is_Latin`。

`label_plan.json.labels[].text_source` 记录每一步用了哪个来源（如 `given`、`bilingual_field`、`replacement_split`、`glossary:龄期`、`en_from_given_text_not_translated`）。

## 4. 排版算法（`layout_kit`）

- **分词**：`tokenize()` 把文本切成拉丁词/数字/单个其他字符；**数字与单位（%, ‰, °C, ℃, K, mg, g, kg, µg, mL, L, mM, µM, M, mol, kPa, MPa, GPa, eV, Hz, nm, µm, mm, cm, m, km, ms, s, min, h, d, yr, a.u., W, V, A, Ω, J, kJ, cal, rpm, ×）粘成不可拆的组**（`50 mg L⁻¹`、`100 °C`、`37%` 不会被拆开）。
- **换行**：`wrap_lines(text, size, max_w, max_lines)` 贪心填行；单个 token 超宽时按字符硬切。
- **字宽**：`text_width(text, size) = Σ em(c) × size`，`em`：CJK/全角 1.0、空格 0.28、数字 0.56、大写 0.64、小写 0.52、`il.,:;'|!` 0.28、括号连字符 0.34、`%°` 0.62、上下标/希腊字母 0.6。**估算值，±5–10%**。
- **字号阶梯**：`fit_block(zh_lines, en_lines, box_w, box_h, base, …)`：从 `base` 每次 −0.5 pt 到 `max(7, 0.55×base)`；每档对中文块（≤2 行）与英文块（≤3 行，字号 0.9×）换行；要求最宽行 ≤ 框宽且总行高（行距 1.22）≤ 框高；取第一档满足的；都不满足则取最小字号并标 `fits=false`（不删字）。
- **位置**：`x = 框中心`（`anchor=middle`），`y_top = 框顶 + max(0, (框高 − 块高)/2)`；放不下时 `y_top = 框顶`。
- **重叠**：两两框重叠面积 / 较小框面积 > 0.15 → 双方 notes 记“与 X 的框重叠 N%”，并写 `uncertainty`；越界写 `inside_canvas=false`。

## 5. 落图路线

| 源 | 产出 | 说明 |
|---|---|---|
| SVG | `updated.svg` | `svg_replace_text` 只处理**内容（trim 后）完全等于 `original` 且出现 1 次**的 `<text>`；单行直接换内容，多行写 `<tspan x=… dy="0" / "1.22em">`；`font-size` 同步为拟合值；其它元素一字不动。找不到/多个同名 → 该标签改走 `overlay.svg` |
| 位图 | `overlay.svg` + `prompt_for_image_model.md`；有 Pillow+字体再给 `updated.png` | `pil_composite`：对每标签框外 4 px 环带采样中位色作擦除色 → 框内填色擦旧字 → 用 TrueType（`G04_FONT_ZH`/`G04_FONT_EN` 或系统常见路径）按拟合行/字号/锚点画新字。找不到字体/无 Pillow → 返回原因，只留文字层与提示词 |
| 无源图 | 无 | `status=partial`，`uncertainty` 写“未找到图片文件” |

`overlay.svg` 与源图同尺寸（读 `<svg width/height>`、`viewBox` 或 Pillow `Image.size`），只含 `<text>` 行，可直接叠在原图上渲染。`edit_spec.json` 给生图/编辑工具：每个标签的 bbox、旧文字、新文字、行、字号、字体、硬约束。

> 生图/改图模型的输出**不作为逐字准确的依据**：文字以 `label_plan.json` / `overlay.svg` / `updated.svg|png` 为准，`label_check.json` 只按脚本里的行文本核对。

## 6. `result.json` 字段

`case_id / status(success|partial) / task / language / artifacts{updated_image, updated_svg?, updated_png?, overlay_svg?, label_check, label_plan, edit_spec, prompt, report, result_json, required_files?} / summary[] / n_targets / labels[{id, original, text, exact, language_ok}] / label_check{…} / checks{n_targets,n_exact,n_language_ok,n_fit_ok,language,route} / evidence{case, input_image, scripts} / output_contract_notes[] / uncertainty[] / change_log[]`，加上 `output_contract` 的每个字段（`contract_value` 映射：image/figure/图片/图稿 → updated_image；label_check/check/核对 → label_check.json；edit/spec/plan → edit_spec.json；report/markdown/说明 → report.md；prompt/生图 → prompt；result/json → result.json；`required_files` → 相对 out 的存在文件列表；认不出 → `null` 并写 `uncertainty`）。

## 7. 常见错误对照

| 现象 | 原因 / 处理 |
|---|---|
| `status=partial`，uncertainty 写“未解析到目标标签列表” | `case.json` 的键名不在 §2 列表里：把 /input/case.json 的键名发到 `labels`/`edits`/`replacements` 同义键下，或在 `--work` 里写一份 `case_override.json`（不推荐）；先看 `run_log.txt` |
| `language_ok=false` 且带 `LANG_CONFLICT_*` | 输入给定的文字与语言要求冲突（例如要求英文但替换文本是中文）：按 SKILL.md 硬规则，不翻译；用 case 的分语言字段/对照表；确实没有就在 `uncertainty` 说明并把对方语言文本保持原样 |
| `fits=false` / 标注重叠 | 框太小或相邻太近：用 `--base-size` 换起始字号、核对 `--bbox-mode` 是否判错、或按题面允许的换行把较长标签拆成两行（脚本已自动按 token 换行，不删字） |
| `updated.svg` 里没有某个标签 | 源 SVG 的 `<text>` 内容与 `original` 不完全一致（多空格/含 `<tspan>`/同名多个）：看 `label_check.json` 的 notes；把 `original` 改成源 SVG 里的原样文字再重跑，或接受 overlay 路线 |
| 位图没有 `updated.png` | 本机没有 Pillow 或找不到字体：看 `run_log.txt`；可设 `G04_FONT_ZH`/`G04_FONT_EN` 指向字体文件；否则用 `overlay.svg` 作为文字层，配合生图提示词只做背景局部修复 |
| `check_output` FAIL “源 SVG 的非目标文字被改动” | 只应改 `original` 匹配的 `<text>`；检查是否把整段文字/含多个词的 `<text>` 当成了目标（`original` 要写完整） |

## 8. 依赖

Python ≥3.7 标准库（json, os, re, sys, unicodedata, argparse, shutil, math）；位图合成可选 Pillow（`PIL.Image` / `ImageDraw` / `ImageFont`）。不依赖 matplotlib、不依赖网络。


## v2 精修补充（与 `scripts/layout_kit.py` / `scripts/run_g04.py` 同步）

- **可读字号下限**：`fit_block(...)` 的下限为 `min(base, max(11.0, 0.75×base))`；每档字号先按 `(中文 2 行, 英文 3 行)` 折行，再按 `(中文 3 行, 英文 4 行)`；到下限仍放不下 → 返回 `fits=False`（字号停在下限，不再缩到 7 pt），`hard_min=7.0` 仅记录。
- **安全外扩框**：`expand_bbox(bbox, need_w, need_h, canvas, obstacles)` 在画布内、避让障碍框（其它标签 bbox 与 SVG 源 `svg_text_boxes()` 估计的文字框；`overlap > 2%` 视为碰撞）前提下对称外扩；明细写入 `label_plan.json` 的 `box_expanded{from,to,why}` 与 `box_original`。
- **单位/符号/指数**：`_UNIT_BASE` + `_EXP` 组成 `_UNIT_RE`，`s⁻¹`、`L⁻¹`、`m²`、`10⁻³` 都认作单位/数值的一部分；`tokenize` 的数值 token 允许指数后缀，`10⁻³ s⁻¹`、`50 mg L⁻¹` 各为单个 token 不拆行。
- **语言判定**：`latin_prose_words()` 先去掉单位/符号/化学式（`°C`、`MPa`、`CO₂`、`OD`、`SD`…）再找 ≥2 字母的拉丁词；`zh_text_ok` / `en_text_ok` / `_lang_neutral` 允许 `±0.05`、`10⁻³ s⁻¹`、`37 °C` 这类语言中性标签；`split_bilingual` 只在拉丁侧是整句英文时才按 `|()`/空格边界拆，`抗压强度 (MPa)` 不会被拆成“中文 + 英文单位”。
- **逐字比较**：`normalize_text()`（NFC、NBSP/窄空格/全角空格→空格、空白折叠、去首尾；不删空格）+ `join_rendered()`（CJK–CJK、左括号/左引号后、右括号/标点前不补空格，其余补 1 空格）；`exact_match` 用规范化后严格相等，`exact_match_compact` 另记去空白对照；`check_output.py` 同规则，报「只差空格」时 `exact_match` 为 false。
- **换行禁则**：`wrap_lines()` 把行尾左括号/左引号移到下一行行首，把行首右括号/句末标点移回上一行行尾。
- **SVG 替换**：`svg_replace_text()` 用 `(<text …>)(.*?)(</text>)` 匹配整元素，纯文字比较支持去标签紧邻拼接与空格合并两种写法（`<tspan>` 源可匹配）；单行写纯文本，多行写 `<tspan x dy>`，同步 `font-size` 与 `font-family`（多字体时每行 tspan 各带）；`svg_text_items()` 返回全部 `<text>` 的纯文字（含 tspan），`check_output.py` 用去空白对照核非目标文字。
- **字体**：`case_fonts()` 读 `_FONT_KEYS`（fonts/font_requirements/font/font_family/font_name/font_type/typeface/typography/fonts_required/字体/字体要求/字体族），值支持字符串、`{zh,en}`、`{family:…}`、列表；`find_font_file()` 按族名映射（Noto Sans CJK / 微软雅黑 / SimHei / 宋体 / 楷体 / 仿宋 / 苹方 / 文泉驿 / Arial / Helvetica / Times / Calibri / Segoe / DejaVu）。
- **背景与擦除**：`sample_bg()` 采框外 4 px 环带 → `{fill, std, grad, uniform, mode}`；`uniform = std ≤ 10 且 grad ≤ 8`；`pil_composite()` 对 `mode="gradient"` 调 `_gradient_fill()` 逐行按左右环带中位色插值；`label_check.items[].background` 与 `edit_spec.edits[].background` 记录。
- **生图纪律**：`prompt_for_image_model.md` 写入字体要求与「生图后逐标签视觉核对 + 最多 3 次重试 + 仍不行回退本地文字层」条款。
- **压测**（样本在任务目录 `diag/stress_tests/`，不入包）：短→长标签（`T→Temperature (°C)`，框 80×22 → 11.1 pt / 0.92×base、安全外扩、与邻框重叠 0%）；`10⁻³ s⁻¹ / CO₂ / μM / ±0.05 / 37 °C` 逐字一致（含 `<tspan>` 源）；`zh / en / bilingual` 各自只产要求版本；渐变背景 PNG → `mode=gradient` + 行向填补；密集 SVG → 非目标 `<text>` 逐字节不变、`font-family="SimHei"` 写入、外扩不与邻近文字重叠；篡改空格被 `check_output.py` 报「只差空格」；旧 5 例回归全过。
