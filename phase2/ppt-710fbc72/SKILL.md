---
name: template-faithful-academic-slides
description: 按给定 PPT 模板做学术幻灯并守住版式：一条命令 paper_ground → outline_draft（逐字引文草稿）→ outline_lint（引文/数字/图表号/密度/备注）→ build_deck（沿用模板母版、版式与占位符）→ layout_audit（L1 越界、L2 图片变形>5%、L3 文本溢出、L4 残留占位符、L5 字号阶梯、L6 页脚位置、L7 显式字体、L8 版式名不在模板）→ check_deck → result.json。适用于"学术 PPT 模板与格式适配 / 按模板出稿并自检版式"类任务。
---

# 按模板做学术 PPT（一条命令版）

## 快速开始（30 秒）

```bash
SKILL=/skills/weekly-skill           # 找不到就 find / -name run.py
python $SKILL/scripts/run.py         # 自动找 /input 下 pdf / 模板 pptx / case.json，产物写到 /app/output
```

产物：`/app/output/slides.pptx`、`/app/output/layout_report.json`、`/app/output/result.json`
（`status` / `artifacts` / `selfcheck` / `uncertainty`）；中间件在 `/app/work`：`ground/ground.json`、`outline.json`、`selfcheck_lint.json`、`selfcheck_check.json`。

零参数自动完成：`paper_ground → outline_draft → outline_lint → build_deck（用模板母版/版式）→ check_deck → layout_audit → result.json`。
**跑完这一条就能交差**；`layout_audit` 会给出 `severe` 计数，`severe=0` 才算版式过关。

## 要改内容，只改一个文件

`/app/work/outline.json` —— 每页：`{type, title, claim, bullets[], evidence[{page, quote}], notes}`（字段见 `assets/outline_schema.json`）。

- `quote` 必须是该页文本的**逐字子串**（≥12 字符）；页面文字里的**数字只能来自原文**；
- `claim + bullets ≤ 380 单位`、单条 ≤110；`notes` 用自己话（与页面 3-gram 重合 ≤0.35）；
- 需要放图：`{"type": "figure", "image": "figs/page5-05.png", "caption": "…"}`（由 `outline_draft` 自动加；也可自己指定）。

改完再跑同一条命令：`outline_lint` 不过会停下并指出哪一条。

## 版式自检（layout_audit，L1–L8）

| code | 查什么 | 判据 |
|---|---|---|
| L1 | 形状越界 | 形状框超出页面 |
| L2 | 图片变形 | 宽高比偏离 >5% |
| L3 | 文本溢出 | 估计字数 > 框容量 |
| L4 | 残留占位符 | 还有 "Click to add …" / "单击此处添加…" |
| L5 | 字号阶梯 | 正文字号不在阶梯内（页脚/图注除外） |
| L6 | 页脚位置 | 各页页脚 y 位置不一致 |
| L7 | 显式字体 | 未显式设字体（依赖主题默认） |
| L8 | 版式名 | 用的版式名不在模板里 |

`--template` 给出模板时全量查；`severe>0` 时 `layout_audit.py` 退出码 5（`run.py` 会在 result.json 里 `selfcheck` 反映）。

## 5 条硬规则

1. **引文逐字回查**、**数字可追溯**、**图表号存在**——不过闸不建稿。
2. **版式照模板**：只用模板里有的版式与母版；占位符填完要清掉提示文字。
3. **字号阶梯**：标题/正文/图注/页脚各守一级字号（见 `assets/style_budget.json`）。
4. **密度上限**：≤5 条 bullet/页、≤110 单位/条、≤380 单位/页。
5. **不知道就写不知道**：没有 LibreOffice 时如实写 `render.unavailable_reason`，不假称出过 PDF 预览。

## 依赖与降级

- 必需：Python 3 标准库 + `python-pptx`（`pip install python-pptx`）。
- 缺 `python-pptx` 时 `run.py` 不崩：交 `outline.json + selfcheck_lint.json`，`result.json` 标 `partial` 并写明原因。
- `pdftotext` 可选；图页截图需要 `pdftoppm`（没有就跳过图页）。

## 更多

- 原版详细说明：`reference.md`、`assets/REFERENCE.md`；字段：`assets/outline_schema.json`、`assets/style_budget.json`
- 示例：`examples/example_outline.json`（大纲）、`examples/example_layout_report.md`（版式报告样例）
- 设计说明与效果：`SUBMISSION.md`
