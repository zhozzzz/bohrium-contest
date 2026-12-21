---
name: template-faithful-academic-slides
description: 把论文 PDF 套进给定模板/起始稿，产出可编辑、可讲解、可复核的学术 PPT。流程：pptx_probe 读模板母版与版式（占位符类型）→ 抽论文地面真值（页码化文本、题注、章节）→ 页级大纲（claim + 逐字证据锚 + 讲稿备注）→ 证据闸门 → build_deck 按占位符套版（不改母版、不覆盖主题色与字体）→ layout_audit 体检（越界、图片变形、文本溢出风险、占位符残留、字号阶梯、页脚一致性、显式字体、版式继承）→ check_deck 自检 → 导出 PDF/PNG 预览与 result.json。适用于"学术 PPT 模板与格式适配 / 按模板套版 / 版式约束与批量一致性"类任务。
---

# 学术 PPT 模板与格式适配（模板忠实版）

把一篇论文套进**给定模板**（母版/版式/占位符/主题字体与配色/页脚规则）里，产出可编辑、可讲解、可复核的学术汇报；
并把"模板有没有被真正套用、版面有没有塌、导出能不能复现"变成可跑的检查。

三条纪律：

1. **模板优先**：模板/起始稿的母版、版式、主题字体与配色一律不改；内容只往占位符里填。
2. **占位符优先**：内容页只写 `TITLE+BODY` 版式、图页写 `TITLE+PICTURE`、表页写 `TITLE+TABLE`；没有的版式才退化。
3. **体检先于交付**：`layout_audit.py` 的 L1/L2/L4 必须为 0（`severe=0`），`check_deck.py` 的 C1–C6 必须 PASS。

## 0. 适用与不适用

- 适用：论文/研究材料 → 按指定模板出学术 PPT；给定起始稿改内容；需要版式一致性、字号层级、页脚规范、图表等比缩放、导出复核。
- 不适用：论文精读/综述、科研绘图的美化与取数（图页只搬用论文原图）、写作润色、PPT 软件本身开发。
- 运行时：输入 `/input/case.json`、`/input/task.md`、`/input/` 下的论文与模板（或起始稿）；工作区 `/app/work`；产物 `/app/output`。

## 1. 硬规则

1. **不编造**：数字、单位、图号、结论只写论文里有的；没报告的写 `论文未报告`。
2. **页页有证据锚**：除封面、章节页外，每页 ≥1 条 `evidence`（`page` + 该页逐字 `quote`），页脚显示 `p<页码> · <ref>`。
3. **先大纲、后建稿**：`outline_lint.py` 全 PASS 再 `build_deck.py`；报错改内容不改检查器。
4. **不改模板**：不新建母版、不改主题字体/主题色/版式占位符几何、不覆盖模板页脚规则（本 Skill 的页脚是附加小字 shape `EVIDENCE_FOOTER`，不替换模板占位符）。
5. **模板有版式就用**：`pptx_probe.py` 先看版式清单；选版式按占位符类型打分（`build_deck.py` 内建），缺 `PICTURE`/`TABLE` 版式才退化。
6. **体检要过**：`layout_audit.py` `severe=0`；`check_deck.py` C1–C6 PASS；`result.render` 如实记录。
7. **备注不复述**：`notes` 写讲法/过渡/被问到的补充，不抄页面文字（3-gram 重合 ≤0.35）。

## 2. 流程（照着做）

脚本都在本 Skill 的 `scripts/`（运行时通常 `/skills/weekly-skill/scripts/`）。下文 `$SKILL`：

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name paper_ground.py
```

### Step 0 读输入

```bash
ls -la /input && cat /input/case.json && cat /input/task.md
```

记下 `case_id`、受众、时长、页数上限、**模板/起始稿路径**、`output_contract` 的字段与文件名。

### Step 1 探模板（先看版式，再谈排版）

```bash
python $SKILL/scripts/pptx_probe.py --pptx /input/<template>.pptx --out /app/work/template_report.json
```

产出：幻灯片尺寸（in）、母版数、11 类版式各自的占位符类型清单、起始稿已有页文本。看三件事：
有没有 `TITLE+BODY` / `TITLE+PICTURE` / `TITLE+TABLE` 版式；页脚/日期/页码占位符是否在版式里；起始稿已有几页。

### Step 2 抽论文地面真值

```bash
python $SKILL/scripts/paper_ground.py --pdf /input/<paper>.pdf --out /app/work/ground
```

产出 `ground.json`、`paper_text.md`（逐字引用源）、`anchors.md`（候选锚点）。

### Step 3 写页级大纲 `outline.json`（schema 见 `assets/outline_schema.json`）

`mainline` 四字段 + 每页 `claim`（一句结论）、`bullets`（≤5）、`evidence`（`page`+逐字`quote`）、`notes`（60–150 字）。
页型：`title` 1 → `question` 1 → `method` 1–3 → `result` 2–4 →（`figure` 0–2）→ `limitation` 1 → `summary` 1。

### Step 4 证据闸门

```bash
python $SKILL/scripts/outline_lint.py --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/work/selfcheck_lint.json
```

E1 引文逐字 / E2 数字可追溯 / E3 图号存在 / E4 claim+证据 / E5 备注不复述 / E6 密度预算 / E7 页数·主线。**全 PASS 再建稿。**

### Step 5 按模板建稿

```bash
python $SKILL/scripts/build_deck.py --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/output/slides.pptx \
    --template /input/<template>.pptx \        # 给的是起始稿：用 --deck（保留母版，清空旧页重建）
    --preview-dir /app/output/preview --result /app/output/result.json --case /input/case.json
```

`build_deck.py` 会：按占位符类型打分挑版式（`TITLE`→标题、`TITLE+BODY`→内容、`TITLE+PICTURE`→图、`TITLE+TABLE`→表，
多余占位符扣分）；正文第一段 = 加粗 claim、要点一级缩进（字号 20/18/16pt 随要点数递减）；图页 `insert_picture` 进图片占位符；
表页 `add_table`；题注 `FIG_CAPTION`、证据页脚 `EVIDENCE_FOOTER`；删掉版式里多余的空占位符；有 LibreOffice 就导出 PDF+PNG。

### Step 6 版面体检（本题的核心）

```bash
python $SKILL/scripts/layout_audit.py --deck /app/output/slides.pptx \
    --out /app/output/layout_report.json --template /input/<template>.pptx
```

| code | 查什么 | 严重度 | 处置 |
|---|---|---|---|
| L1 | 形状越界（left/top/left+width/top+height 超出幻灯片，容差 0.01in） | 严重 | 删要点/缩短标题（改 outline 重跑 build），不要靠压字号 |
| L2 | 图片变形（显示宽高比 vs 原始像素比偏差 >5%） | 严重 | 换用 `insert_picture`（占位符自动等比）或按原始比缩放 |
| L3 | 文本溢出风险（按字号×框宽估算需要高度 > 框高） | 提示 | 压缩要点（`outline` 的 bullets 减到限额内或缩短） |
| L4 | 残留占位符提示（Click to add / 单击此处…） | 严重 | 重跑 `build_deck.py`（它会删除多余空占位符） |
| L5 | 字号阶梯（正文 run <12pt 或正文 > 标题） | 提示 | 检查 outline 的 bullets 数（>5 会触发 16pt 档） |
| L6 | 页脚一致性（`EVIDENCE_FOOTER` 跨页 top/left 极差 >0.05in） | 提示 | 重跑 build（页脚位置由脚本统一给出） |
| L7 | 显式字体（run 上显式写了字体名，而非继承主题字体） | 信息 | 模板用主题字体时不要显式写字体名 |
| L8 | 版式继承（每页 layout 名是否来自 `--template`） | 提示 | 若用了非模板版式，回到 Step 5 重选版式 |

`severe>0`（L1/L2/L4）→ 修完重跑，直到 0。

### Step 7 交付前自检

```bash
python $SKILL/scripts/check_deck.py --deck /app/output/slides.pptx --outline /app/work/outline.json \
    --ground /app/work/ground/ground.json --out /app/work/selfcheck.json \
    --preview-dir /app/output/preview --evidence-map /app/output/slides_evidence_map.json
```

C1 页数 / C2 标题·备注 / C3 占位符残留 / C4 数字可追溯 / C5 备注重合 / C6 密度 / C7 预览与映射（warning）。

### Step 8 收尾 `result.json`

```bash
python $SKILL/scripts/finalize_result.py --result /app/output/result.json \
    --lint /app/work/selfcheck_lint.json --check /app/work/selfcheck.json --case /input/case.json
```

在 `result.json` 里保留 `case_id`、`status`、`slide_count`、`artifacts`（pptx、preview、evidence_map、layout_report、outline）、
`selfcheck`、`render`（engine/pdf/png/unavailable_reason）、`uncertainty`、`change_log`。
有 LibreOffice 时把 `layout_audit` 的 `summary` 也写进 `selfcheck` 或在 `change_log` 记一句。

## 3. 版式与字体规则（写在脚本里的默认值）

- 密度：bullets ≤5；单条 ≤110 单位；正文（claim+bullets）≤380 单位；标题 ≤46 单位（汉字=2，英文=1）。
- 字号：正文按要点数 20/18/16pt 递减；claim 加粗；题注/页脚 9–11pt 小字（不算正文字号）。
- 对齐：正文用版式自带的左对齐缩进；页脚统一放右下（`left=0.62W, top=0.93H, w=0.36W, h=0.055H`，shape 名 `EVIDENCE_FOOTER`）。
- 图片：优先 `insert_picture` 进 `PICTURE` 占位符（模板决定位置与等比）；无占位符时 `add_picture` 放内容区并给宽高都按比例。
- 表格：`add_table` 放内容区（0.06W,0.30H,0.88W,0.55H）；只在论文确有表格时。
- 主题：不写字体名（继承主题）；不新增母版；不覆盖版式占位符几何（除图页把正文占位符缩到顶部一条给图腾位置，改完 `layout_audit` 会复查）。

## 4. 异常处理（写进 uncertainty 再继续）

| 情况 | 处置 |
|---|---|
| 模板没有 `TITLE+BODY` 版式 | `build_deck.py` 用 `TITLE` 版式 + `BODY_FALLBACK` 文本框；在 `uncertainty` 记"模板缺内容版式" |
| 模板没有 `PICTURE`/`TABLE` 版式 | 用内容版式 + `add_picture`/`add_table`；记入 `uncertainty` |
| 起始稿已有旧页 | 用 `--deck`：保留母版、清空旧 sldId 后重建（已在 2 页旧稿上验证 → 12 页新稿） |
| 字体缺失（换机字体替换） | 不在 run 上写字体名，继承主题字体；`layout_audit` L7 报显式字体 → 去掉显式字体；无 soffice 时把"未渲染预览"写入 uncertainty |
| 文本溢出风险（L3） | 压缩 bullets（≤5 条、每条 ≤110 单位）或缩短 claim；不要压字号 |
| 图片被拉伸（L2） | 用 `insert_picture`（占位符等比）或按原始像素比设宽高 |
| 页数超上限 | 合并 result 页、去 figure 页；保留 question/method/limitation/summary |
| PDF 加密 / 扫描页 | 记录不可读页，用 `pdftoppm` 出图人工读，只对可读页建页 |
| 无 `pdftotext` | `paper_ground.py` 会报 `pdftotext_not_found`；改 fitz/pdfplumber 并手工建 ground.json；都无 → `status=partial` |
| 缺 python-pptx | `pip install python-pptx`；不行只交 outline+证据映射，`status=partial` |
| 无 LibreOffice | `render.unavailable_reason="soffice_not_found"`，uncertainty 写明"未渲染预览，pptx 已验证可打开" |

## 5. 交付清单

`outline.json`、`slides.pptx`、`slides_evidence_map.json/.csv`、`preview/*.pdf|png`、`layout_report.json`、`selfcheck_lint.json`、`selfcheck.json`、`result.json`。

## 6. 自查清单

- [ ] 每页的 layout 名都来自模板（`layout_audit` L8 为空）？
- [ ] `layout_audit` `severe=0`（L1/L2/L4 无）？
- [ ] `check_deck` C1–C6 PASS？
- [ ] 每个数字、图号、引文可回溯（lint quotes/numbers 全过）？
- [ ] 备注不复述页面（3-gram ≤0.35）？
- [ ] `result.json` 有 case_id / status / artifacts / selfcheck / uncertainty / change_log？
