---
name: evidence-safe-academic-slides-editing
description: 把论文 PDF + 模板/起始稿 + 受众/时长/页数约束，做成可编辑、可讲解、可追溯的学术 PPT，并支持按指令多轮改稿。流程：抽论文地面真值（页码化文本、题注、章节）→ 写页级大纲（claim + 逐字证据锚 + 讲稿备注）→ 过证据闸门 → 按模板版式建稿 → 受约束编辑（不引入论文没有的数字、不破密度预算、保留证据锚，违规即拒并回滚）→ 逐版 diff 与版本账 → 自检与 result.json。适用于"学术 PPT 生成与编辑 / 按指令压缩改写换受众 / 多轮迭代留痕 / 按模板改稿"类任务。
---

# 学术 PPT 生成与编辑（证据安全版）

把一篇论文和给定约束（受众、时长、页数、模板或起始稿）变成一份**讲得清、查得到、改得动、可回退**的学术汇报。

两条纪律贯穿全程：
1. **不编造**：页面上的每句话、每个数字、每个图号，要么能在论文某一页找到，要么就不写。
2. **改稿走脚本**：任何编辑都经 `edit_deck.py`，它会在改之前/之后跑不变量检查，违规的编辑**被拒绝并回滚**，留下记录；不手工改 pptx 里的文字。

## 0. 适用与不适用

- 适用：论文/研究材料 → 学术 PPT（组会、答辩、会议报告）；按模板套版；在起始稿上改内容；**按指令做页级编辑**（压缩、换主张、换标题、换备注、增删要点、删页/移页）；多轮迭代要留 diff 与版本账。
- 不适用：写论文正文；科研绘图的图形设计与美化（图页只搬用论文原图，不做重绘/取数）；数据建模。
- 运行时约定：输入在 `/input/case.json`、`/input/task.md` 与 `/input/` 下的论文/模板/起始稿；工作区 `/app/work`；最终产物 `/app/output`。
- 找不到文件就 `ls -la` 逐层看，读 `case.json` 里的路径字段，别假设文件名。

## 1. 硬规则（违反就不要交）

1. **不编造**：数字、单位、图号、结论只写论文里有的；论文没报告的写 `论文未报告`，不要补。
2. **页页有证据锚**：除封面、章节页外，每页至少 1 条 `evidence`：`page`（整数页码）+ `quote`（该页逐字原文）。
3. **先大纲、后建稿**：先 `outline_lint.py` 全 PASS，再 `build_deck.py`。检查器报错改内容，**不许改检查器**。
4. **模板优先**：给了模板/起始稿就用它自带的母版与版式（`pptx_probe.py` 先看）；不改母版、不覆盖配色与页脚规则。
5. **备注不复述**：`notes` 写"这页怎么讲、为什么、被问到怎么答"，不抄页面文字（脚本会算 3-gram 重合率）。
6. **改稿只走 `edit_deck.py`**：每条编辑都受不变量约束（见 §4），被拒的编辑保持原样并留痕。
7. **每版留 diff**：改完必须跑 `diff_decks.py`，把 `diff.md` 与 `versions.json` 作为交付件。

## 2. 流程（照着做）

脚本都在本 Skill 目录的 `scripts/` 下（运行时通常在 `/skills/weekly-skill/scripts/`）。下文用 `$SKILL` 代指：

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name paper_ground.py
```

### Step 0 读输入

```bash
ls -la /input
cat /input/case.json
cat /input/task.md
```

记下：`case_id`、受众、时长、页数上限、模板/起始稿路径、**output_contract 要求的字段与文件名**。

### Step 1 抽论文地面真值

```bash
python $SKILL/scripts/paper_ground.py --pdf /input/<paper>.pdf --out /app/work/ground
```

产出 `ground.json`（每页文本、题注、章节）、`paper_text.md`（引用时逐字复制）、`anchors.md`（候选锚点）。
只读 `anchors.md` 不够，**必须回 `paper_text.md` 读该页正文**再写 claim。

### Step 2 写主线 mainline

```json
{"question": "...", "method": "...", "key_result": "...", "limitation": "..."}
```

### Step 3 写页级大纲 `outline.json`（schema 见 `assets/outline_schema.json`）

页型与节奏（按页数上限缩放）：`title` 1 页 → `question` 1 页 → `method` 1–3 页 → `result` 2–4 页 →（`figure` 0–2 页）→ `limitation` 1 页 → `summary` 1 页。

每页写：`claim`（能念出来的一句结论）、`bullets`（≤5 条）、`evidence`（`page` + 逐字 `quote` + `ref`）、`notes`（60–150 字，讲法/过渡/被问到的补充）。

### Step 4 过证据闸门

```bash
python $SKILL/scripts/outline_lint.py --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/work/selfcheck_lint.json
```

`E1` 引文逐字（归一去空白/引号/连字符后是子串）；`E2` 数字可追溯（页面 token 必须出现在论文全文）；`E3` 图号存在；`E4` claim+证据；`E5` 备注不复述；`E6` 密度预算；`E7` 页数/主线。**全 PASS 才进 Step 5。**

### Step 5 建稿（按模板版式）

```bash
python $SKILL/scripts/pptx_probe.py --pptx /input/<template>.pptx --out /app/work/template_report.json
python $SKILL/scripts/build_deck.py --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/output/slides.pptx \
    --template /input/<template>.pptx \        # 模板传 --template；起始稿传 --deck（保留母版、清空旧页重建）
    --preview-dir /app/output/preview --result /app/output/result.json --case /input/case.json
```

同时写出 `slides_evidence_map.json/.csv`、`preview/*.pdf|png`（有 LibreOffice 时）、`result.json`。

### Step 6 按指令编辑（任务的重点）

```bash
python $SKILL/scripts/edit_deck.py --deck /app/output/slides.pptx --ground /app/work/ground/ground.json \
    --edits /app/work/edits.json --out /app/output/slides_v2.pptx --log /app/output/edit_log.json
```

`edits.json`（示例见 `examples/example_edits.json`）：

```json
{"allowed_numbers": ["10"],
 "edits": [
   {"slide": 2, "op": "compress", "max_units": 120},
   {"slide": 3, "op": "set_claim", "text": "..."},
   {"slide": 5, "op": "set_title", "text": "..."},
   {"slide": 7, "op": "set_notes", "text": "..."},
   {"slide": 8, "op": "replace_bullet", "index": 1, "text": "..."},
   {"slide": 8, "op": "add_bullet", "text": "..."},
   {"slide": 8, "op": "remove_bullet", "index": 2},
   {"op": "move_slide", "from": 4, "to": 2},
   {"op": "drop_slide", "slide": 11}
 ]}
```

- `slide` 是 **0-based**、按当前顺序计；`move_slide`/`drop_slide` 会改变后续索引，**先做文本类编辑，再做移页/删页**。
- 每条编辑保存后立即跑不变量检查（§4），不过就**回滚到编辑前**并在 `edit_log.json` 的 `rejected` 里写明原因；
- 删页后页数变化，用 `check_deck.py --expected-slides <N>`（见 Step 8）。

### Step 7 逐版 diff 与版本账

```bash
python $SKILL/scripts/diff_decks.py --old /app/output/slides.pptx --new /app/output/slides_v2.pptx \
    --out-json /app/output/diff.json --out-md /app/output/diff.md
```

`diff.md` 逐页列出改了哪些字段（title/claim/bullets/notes/caption/evidence）的 before→after；`versions.json` 由 `edit_deck.py` 追加（版本号、文件、sha256、页数、接受/拒绝条数、时间）。回退就是换回上一版文件。

### Step 8 交付前自检

```bash
python $SKILL/scripts/check_deck.py --deck /app/output/slides_v2.pptx --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/work/selfcheck.json \
    --preview-dir /app/output/preview --evidence-map /app/output/slides_evidence_map.json \
    --expected-slides 11          # 没删页可省略
```

`C1`–`C6` 必须 PASS；`C7` 是预览缺失 warning（没有 LibreOffice 时如实写进 uncertainty）。
注意：删页/改 claim 后 outline 与 deck 不再逐字对应是预期的；`C1` 用 `--expected-slides` 对齐页数。

### Step 9 收尾 `result.json`

```bash
python $SKILL/scripts/finalize_result.py --result /app/output/result.json \
    --lint /app/work/selfcheck_lint.json --check /app/work/selfcheck.json --case /input/case.json
```

`result.json` 至少要有：`case_id`、`status`（success/partial/failed）、`slide_count`、`artifacts`（pptx、preview、evidence_map、outline、**versions/diff**）、`selfcheck`、`uncertainty`、`change_log`（每次编辑一句话）。`status` 要诚实：预览/模板/图片缺了就 `partial` 并写明。

## 3. 密度与版面预算（脚本强制）

- bullets ≤ 5；单条 ≤ 110 单位；正文（claim+bullets）合计 ≤ 380 单位；标题 ≤ 46 单位（汉字=2，英文=1）。
- 一页只讲一个主张；claim 是结论句，不是标题的重复。
- 图页：`caption` 用论文原题注（截断到一行），`evidence.ref` 写 `Figure N`，页脚自动写页码。
- 模板的 `TITLE+BODY` / `TITLE+PICTURE` / `TITLE+TABLE` 版式优先；没有图片版式时 `build_deck.py` 自动退化。

## 4. 编辑不变量（`edit_deck.py` 每条编辑都查）

| 编号 | 查什么 | 违规处置 |
|---|---|---|
| I1 | 页面可见文字（title/claim/bullets）里的数字必须在**该页证据锚指向的论文页**里出现（无锚则回退全文），外加 `allowed_numbers` | 拒绝并回滚 |
| I2 | 密度预算（bullets≤5、单条≤110 单位、正文≤380 单位） | 拒绝并回滚 |
| I3 | 备注非空 | 拒绝并回滚 |
| I4 | 证据锚（页脚 `EVIDENCE_FOOTER`）仍在 | 拒绝并回滚 |

**已知限制（写在 uncertainty 里更稳）**：I1 是数字级校验，对 1–9 这类高频小整数没有鉴别力；若编辑引入的是语义错误（把"12 个编码块"写成"13 个"而同页恰好有 13），需要人工核对 `diff.md`。

## 5. 异常处理（写进 uncertainty 再继续）

| 情况 | 处置 |
|---|---|
| 没有 `pdftotext` | `paper_ground.py` 报 `pdftotext_not_found`；改 `fitz/pdfplumber` 抽文本并手工建同结构 ground.json；都没有 → `status=partial` |
| PDF 加密 / 扫描页（抽不出字） | 记录不可读页；`pdftoppm` 出图人工读；只对可读页建页并标注缺口 |
| 找不到图号/题注 | `ref` 改 `p<页码> Section X`，不要编 `Fig. N` |
| 模板没有对应版式 | `build_deck.py` 自动退化（文本框 / 内容区加图）；`pptx_probe.py` 看版式清单 |
| 页数上限不够 | 合并 result 页、删 figure 页；或 `drop_slide`（删后 `--expected-slides` 对齐） |
| 编辑后页数与 outline 不一致 | `check_deck.py --expected-slides` |
| 没有 LibreOffice | `render.unavailable_reason="soffice_not_found"`，在 uncertainty 写"未渲染预览，pptx 已验证可打开" |
| 缺 python-pptx | `pip install python-pptx`；装不上只交 outline+证据映射，`status=partial` |
| 没有 `python-pptx` 的编辑能力 | 不要手工改 XML 硬试；改成交付 `outline.json` + `edit_log` 记录建议编辑，`status=partial` |

## 6. 交付清单

- `outline.json`（页级大纲）、`slides.pptx`（初版）、`slides_v*.pptx`（改后版）
- `preview/*.pdf`、`preview/slide-*.png`（有 LibreOffice 时）
- `slides_evidence_map.json/.csv`、`edit_log.json`、`versions.json`、`diff.json`、`diff.md`
- `result.json`、`selfcheck_lint.json`、`selfcheck.json`

## 7. 自查清单

- [ ] 每页 claim 是结论句？每个数字能在 `paper_text.md` 搜到？
- [ ] `outline_lint.py`、`check_deck.py` 都 PASS？
- [ ] 每条编辑都过了 `edit_deck.py`（没手工改 pptx）？`rejected` 已看？
- [ ] `diff.md` 里的 before→after 是想要的改动？`versions.json` 有 sha256？
- [ ] `result.json` 有 `case_id`、`status`、产物路径、uncertainty、change_log？
