# 最小调用示例（示例，不是正式案例结果）

本目录给出一组**示意**输入与**示意**输出，用来展示接口与完整流程；材料来自公开论文
*Adding Conditional Control to Text-to-Image Diffusion Models*（ControlNet, arXiv:2302.05543）的本地试跑，
以及另一组合成论文 + 模板的本地自测，**不是**平台固定案例的答案，也不代表官方评分结果。

| 文件 | 说明 |
|---|---|
| `example_outline.json` | ControlNet 的 12 页页级大纲（claim / bullets / evidence / notes），示意输入 |
| `example_case.json` | 合成案例的 case.json：`id`、模板/论文 materials、`output_contract`（含说明串与自定义文件名） |
| `example_synthetic_outline.json` | 合成论文的 8 页大纲（来自 `--fresh` 自动草稿，只作接口示例；正式提交请按论文手写/改写） |
| `example_result.json` | 合成案例的真实 `result.json`（无 Office 后端，`partial`）：顶层 `deck` 指向真实 `renamed_deck.pptx`、`preview=null`、缺失 PDF 如实列、`must_keep` 结构化、未知键 `null` 入 notes |
| `example_layout_report.json` | `layout_audit.py` 输出（8 页，severe=0） |
| `example_template_inheritance.json` | 模板母版/版式/主题 25 个部件逐字节对比（0 缺失 0 改动） |
| `example_render_check.json` | `render_check.py` 输出结构（**测试替身渲染**，8/8 页；中文标题在替身 PDF 中不可检索，标题提示 1/8；不是真实 Office 渲染证据） |
| `example_comparison.md` | v1 的 ControlNet 本地代理基线对照 + 12-25 升级自测 |

## 两段式复现（把 paper.pdf / template.pptx 放进自己的输入目录）

```bash
SKILL=/skills/weekly-skill
if [ ! -f "$SKILL/scripts/run.py" ]; then
  SKILL=$(dirname "$(dirname "$(find /skills -name run.py 2>/dev/null | head -1)")")
fi

# 第 1 段：写安全骨架 + 抽 paper ground；没有 outline 会提示 OUTLINE_REQUIRED
python3 "$SKILL/scripts/run.py" --input /input --out /app/output --work /app/work
# 读 /app/work/ground/paper_text.md + anchors.md，写 /app/work/outline.json
# 第 2 段：复用 outline → lint → 建稿 → 自检/版式/继承/渲染 → result.json
python3 "$SKILL/scripts/run.py" --input /input --out /app/output --work /app/work
```

- 默认**不自动起草、不覆盖手写 outline**；只有 `--fresh` 才重建 ground + 默认 outline（自动草稿；显式 `--outline` 仍保留）。
- `case.json` 只读；`output_contract` 说明串不会出现在顶层结果里。
- 无 Office 时 `status=partial`；有外部 Office 渲染工具时按 SKILL 第 6 节三行
  `adopt_preview.py → render_check.py → finalize_result.py` 接管，**不要重跑建稿**。

## 本地试跑输出（合成材料；无真实 Office 环境）

- `paper_ground`: pages=6 captions=2 figure=1 table=1 sections=6；无 `pdftotext` 时自动 `pypdf` 回退；
- `outline_lint: PASS | slides=8 evidence_covered=6 quotes=7/7 numbers=6/6`；
- `check_deck: PASS | slides=8 notes=8 numbers=6/6`；`layout_audit: severe=0`；`template_inheritance: PASS`；
- 大纲保留：手改默认 outline → 原命令重跑 `marker_survived=True`；`--fresh` 才重建；
- 强制 lint FAIL：仍产出 8 页可打开 partial `slides.pptx`，`selfcheck.outline_lint=FAIL`；
- 骨架：运行 0.4s 后中断，`result.json` 已存在（`status=partial`、`stage=started`）；
- 外部渲染接管三行跑通；参数名以 `--help` 为准。

> 说明：示例大纲/结果仅作接口与字段示例；本包只收文本，不包含论文/模板/pptx 二进制。
