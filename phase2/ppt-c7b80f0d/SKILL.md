---
name: evidence-anchored-paper-to-slides
description: 把论文 PDF + 模板/起始稿 + 受众/时长/页数约束，转成可编辑、可讲解、可追溯的学术汇报 PPT。先抽论文地面真值（页码化文本、图表题注、章节），再写页级大纲（每页 claim + 证据锚 + 讲稿备注），过证据闸门后按模板版式建 pptx，导出 PDF/PNG 预览、页级证据映射与 result.json。适用于"论文转学术 PPT / 组会或会议汇报 / 把论文或研究材料做成 slides / 按模板改稿"类任务。
---

# 论文转学术 PPT（证据锚定版）

把一篇论文（PDF）和给定约束（受众、时长、页数、模板或起始稿）变成一份**讲得清、查得到、改得动**的学术汇报。

本 Skill 的核心是一条纪律：**页面上的每一句话、每个数字、每个图号，要么能在论文某一页找到，要么就不写。**

## 0. 适用与不适用

- 适用：论文/研究材料 → 学术 PPT（组会、答辩、会议报告）；按给定模板套版；在起始稿上改内容；需要页级证据映射与讲稿备注。
- 不适用：写论文正文（这是"汇报组织"不是"写作润色"）；科研绘图的图形设计（只搬用论文原图）；数据建模。
- 输入约定（Harbor 运行时）：`/input/case.json`、`/input/task.md`、`/input/` 下的论文/模板/起始稿等材料；工作目录 `/app/work`；最终产物 `/app/output`。
- 若材料不在 `/input`，先 `ls -la` 逐层找，读 `case.json` 里的路径字段，别假设文件名。

## 1. 五条硬规则（违反就不要交）

1. **不编造**：数字、单位、图号、结论只写论文里有的；论文没报告的写 `论文未报告`，不要补。
2. **页页有证据锚**：除封面、章节页外，每页至少 1 条 `evidence`：`page`（整数页码）+ `quote`（该页的逐字原文）。
3. **先大纲、后建稿**：先写 `outline.json` 并跑过 `outline_lint.py`（全 PASS），再 `build_deck.py`。检查器报错要改内容，**不许改检查器**。
4. **模板优先**：给了模板/起始稿就用它自带的母版与版式（`pptx_probe.py` 先看）；不改母版、不覆盖配色与页脚规则。
5. **备注不复述**：`notes` 写"这页怎么讲、为什么、被问到怎么答"，不要抄页面文字（脚本会算重合率）。

## 2. 流程（照着做）

脚本都在本 Skill 目录的 `scripts/` 下（运行时通常是 `/skills/weekly-skill/scripts/`）。下文用 `$SKILL` 代指本 Skill 目录：

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name paper_ground.py
```

### Step 0 读输入（1 分钟）

```bash
ls -la /input
cat /input/case.json
cat /input/task.md
```

记下来：`case_id`、受众（audience）、时长（duration）、页数上限（slide count / limit）、模板/起始稿路径、**output_contract 要求的字段与文件名**。后面所有产物命名以它为第一优先。

### Step 1 抽论文地面真值（页码化文本 + 题注 + 章节）

```bash
python $SKILL/scripts/paper_ground.py --pdf /input/<paper>.pdf --out /app/work/ground
```

产出：
- `ground.json`：每页文本、`captions`（图/表题注及页码）、`sections`；
- `paper_text.md`：带 `<!-- page N -->` 的全文，**引用时从这里逐字复制**；
- `anchors.md`：候选锚点清单（题注 + 章节），先用它锁定主线证据。

只读 `anchors.md` 的标题不够，**必须回到 `paper_text.md` 读该页正文**再写 claim。

### Step 2 写主线 mainline（各一句，决定页序）

```json
{"question": "...", "method": "...", "key_result": "...", "limitation": "..."}
```

判断标准：去掉任何一句，汇报就缺一块。`limitation` 从论文的 Limitation/Discussion 或失败案例分析里去取；没有就写"论文未明确讨论局限"。

### Step 3 写页级大纲 `outline.json`

按 `assets/outline_schema.json`。页型与节奏建议（可按 case 的页数上限缩放）：

| 页型 type | 数量 | 要点 |
|---|---|---|
| `title` | 1 | 论文题目；claim 写一句话定位（含年份/来源） |
| `question` | 1 | 研究问题 + 现有做法的缺口 |
| `method` | 1–3 | 一张图/一个机制一页，claim 是"这套做法解决了什么" |
| `result` | 2–4 | 一组证据一页：数字+单位+对照条件 |
| `figure` | 0–2 | 论文图整页：caption 用原题注，`image` 填图片路径；没有图就删掉这页 |
| `table` | 0–1 | 只在论文确有表格时 |
| `limitation` | 1 | 边界与失败案例（必须有） |
| `summary` | 1 | 三句话带走：问题—方法—证据；可留一个开放问题 |

每页写：
- `claim`：可以念出来的一句话，不超过 1 行半；
- `bullets`：≤5 条，每条 ≤110 单位（汉字算 2，英文算 1）；
- `evidence`：`[{"page": 7, "kind": "text|figure|table|section", "ref": "Fig. 3 / Section 3.2", "quote": "逐字原文"}]`；
- `notes`：60–150 字，写讲法、过渡、被问到时的补充，**不要复读页面**。

### Step 4 过证据闸门

```bash
python $SKILL/scripts/outline_lint.py --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/work/selfcheck_lint.json
```

报错含义：`E1` 引文在该页找不到（回原文复制）；`E2` 数字论文里没有（删掉或改回原数）；`E3` 图号不存在（核对题注编号）；`E4` 缺 claim/证据；`E5` 备注复述页面；`E6` 太密；`E7` 超页数/主线缺项。**全部 PASS 才进 Step 5。**

### Step 5 建稿（按模板版式）

```bash
python $SKILL/scripts/pptx_probe.py --pptx /input/<template>.pptx --out /app/work/template_report.json   # 有模板时
python $SKILL/scripts/build_deck.py --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/output/slides.pptx \
    --template /input/<template>.pptx \        # 有模板传 --template；给的是起始稿传 --deck
    --preview-dir /app/output/preview --result /app/output/result.json --case /input/case.json
```

`build_deck.py` 会自动：挑最贴近的版式（标题页/内容页/图片页/表格页）；每页正文第一段是加粗的 claim，要点挂在下面；备注写进 notes；页脚小字写 `p<页码> · <ref>`；随后用 LibreOffice 导出 PDF、`pdftoppm` 出 PNG 预览；并写 `slides_evidence_map.json/.csv` 与 `result.json`。
`--deck` 模式 = 保留起始稿的母版，清空旧页后重建（"改稿"场景）。

### Step 6 交付前自检

```bash
python $SKILL/scripts/check_deck.py --deck /app/output/slides.pptx --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/work/selfcheck.json \
    --preview-dir /app/output/preview --evidence-map /app/output/slides_evidence_map.json
```

`C1`–`C6` 必须 PASS；`C7` 是预览/映射缺失的 warning，若确实没有 LibreOffice，如实写进 `result.json` 的 `uncertainty`。

### Step 7 收尾 `result.json`

```bash
python $SKILL/scripts/finalize_result.py --result /app/output/result.json \
    --lint /app/work/selfcheck_lint.json --check /app/work/selfcheck.json --case /input/case.json
```

它把两个自检结果合并成 `selfcheck` 块，并把 case 的 `output_contract` 字段带进 `result.json`。结果形如（**保留 case 的 output_contract 字段与 case_id**）：

```json
{
  "case_id": "...",
  "status": "success | partial | failed",
  "slide_count": 12,
  "artifacts": {"deck_pptx": "...", "preview_pdf": "...", "preview_png": ["..."],
                "evidence_map_json": "...", "evidence_map_csv": "...", "outline": "..."},
  "selfcheck": {"outline_lint": "PASS", "check_deck": "PASS", "evidence_quotes": "12/12", "numbers": "40/40"},
  "render": {"pdf": "...", "engine": "libreoffice", "unavailable_reason": null},
  "uncertainty": ["..."],
  "change_log": ["..."]
}
```

`status` 用词要诚实：模板/预览/图片缺了就 `partial` 并写明。

## 3. 密度与版面预算（脚本强制）

- bullets ≤ 5；单条 ≤ 110 单位；正文（claim+bullets）合计 ≤ 380 单位；标题 ≤ 46 单位（汉字=2，英文=1）。
- 一页只讲一个主张；claim 不是标题的重复，而是"结论句"。
- 图页：`caption` 用论文原题注（截断到一行），`evidence.ref` 写 `Figure N`，页脚自动写页码。
- 模板有 `TITLE+BODY` / `TITLE+PICTURE` / `TITLE+TABLE` 版式就优先用它们；没有图片版式时 `build_deck.py` 自动退化为内容版式 + `add_picture`。

## 4. 异常处理（先写进 result.json 的 uncertainty，再继续）

| 情况 | 处置 |
|---|---|
| 没有 `pdftotext` | `paper_ground.py` 会报 `pdftotext_not_found`；改用 `fitz/pdfplumber`（若已装）抽文本，再手工建 ground.json 同结构；都没有 → `status=partial`，只交大纲与证据映射 |
| PDF 加密 / 扫描件（抽不出字） | 记录不可读页；用 `pdftoppm` 出图人工读，只对可读页建页并标注缺口；不要编造文字 |
| 找不到图号/题注 | `ref` 改成 `p<页码> Section X`，不要编 "Fig. N" |
| 模板没有对应版式 | `build_deck.py` 会自动退化（文本框 / 图片加在内容区）；`pptx_probe.py` 里看版式清单 |
| 页数上限不够 | 合并 result 页、删 figure 页；保留 question / method / limitation / summary |
| 没有 LibreOffice | 无 PDF/PNG 预览：`render.unavailable_reason="soffice_not_found"`，在 `uncertainty` 写明"未渲染预览，pptx 已验证可打开" |
| 缺 python-pptx | `pip install python-pptx`；装不上就只交 `outline.json` + 证据映射，`status=partial` |
| 字体缺失/乱码 | 模板用主题字体时不改字体名；换机预览用 LibreOffice 生成 PDF 来锁定字形 |

## 5. 交付清单

- `outline.json`（页级大纲，含 claim/bullets/evidence/notes）
- `slides.pptx`（可编辑；按模板母版）
- `preview/*.pdf` 与 `preview/slide-*.png`（渲染预览，若有 LibreOffice）
- `slides_evidence_map.json` / `.csv`（页级证据映射）
- `result.json`（状态、产物、自检、不确定性、变更记录）
- `selfcheck_lint.json`、`selfcheck.json`

## 6. 自查清单（交付前逐条打勾）

- [ ] 每页 claim 是一句"结论"，不是标题改写？
- [ ] 每个数字都能在 `paper_text.md` 里搜到？
- [ ] 每个 `Fig./Figure/Table N` 都在题注清单里？
- [ ] `outline_lint.py` 与 `check_deck.py` 都 PASS？
- [ ] 模板母版/配色未改？`pptx` 能打开、能编辑、有备注？
- [ ] `result.json` 有 `case_id`、`status`、产物路径、uncertainty？
