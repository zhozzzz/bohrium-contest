# 最小调用示例（示例，不是正式案例结果）

本目录给出一组**示意**输入与**示意**输出，用来展示接口与完整流程。它们来自公开论文 ControlNet（arXiv:2302.05543）
或自造合成材料的本地试跑，**不是**平台固定案例的答案，也不代表官方评分结果。

## 文件

| 文件 | 说明 |
|---|---|
| `example_outline.json` | 12 页的页级大纲（claim / bullets / evidence / notes），示意输入（ControlNet 本地试跑） |
| `example_edits.json` | 9 条编辑指令（压缩、换 claim、改备注、增删要点、移页、删页，含 1 条故意违规的 `37%`） |
| `example_diff.md` | 早期本地试跑的逐页 diff 示例（含被拒绝编辑的说明） |
| `example_migration_outline.json` | 合成起始稿迁移大纲（8 页，每页带 `source.{deck,slide,layout}`） |
| `example_migration_map.json` | 源页→新页映射、原版式、图片/表格、被删页及原因 |
| `example_result.json` | 合成“生成+编辑”案例的真实 `result.json`：`deck` 指向最终 `slides_v2.pptx`、无渲染时 `preview=null`、`missing_required_files` 如实列缺失 PDF、`edit_log`/`versions`/`diff` 映射为真实路径或 null；路径已脱敏 |
| `example_edit_log.json` | `edit_log.json`：applied=7、rejected=1（`37%` 不在证据页） |
| `example_versions.json` | `versions.json`：v1 初版 + v2 改后版（sha256/页数/时间） |
| `example_diff.json` / `example_diff_v3.md` | `diff_decks.py` 的逐页 diff（v3 合成编辑案例） |
| `example_layout_report.json` / `.md` | `layout_audit.py` 的版式体检输出（`severe=0`） |
| `example_render_check.json` | `render_check.py` 输出结构（由测试替身渲染，不是真实 Office 渲染证据） |
| `example_template_inheritance.json` | 模板母版/版式/主题逐字节对比（0 缺失 / 0 改动 / 3 个新增 notesMaster+theme） |
| `example_comparison.md` | 与上一版/代理基线的同口径对照（示意） |

## 一条命令复现（在题目录下）

```bash
# 生成 + 编辑：/input 里放 paper.pdf + template.pptx + edits.json
python3 scripts/run.py --input /input --out /app/output --work /app/work --fresh
# 起始稿迁移 + 编辑：/input 里放 start_deck.pptx + template.pptx + edits.json
python3 scripts/run.py --input /input --out /app/output --work /app/work --fresh
```

`run.py` 会自动找 `/input/edits.json`、`/app/work/edits.json`、`case.json.edits`；没有编辑就只交初版。
编辑成功后最终交付是 `slides_v2.pptx`，`result.artifacts.deck_pptx` 指向它。
`case.json` 是只读输入，不要修改；改稿写 `work/edits.json`。改过 `work/outline.json` 后原命令重跑会复用，
`--fresh` 才重新抽取。有论文 PDF 的迁移案例会额外抽 `work/ground_paper/ground.json`，可用 `source="paper"` 证据。

## 分步命令（示例）

```bash
python scripts/paper_ground.py --pdf paper.pdf --out work/ground
python scripts/outline_lint.py --outline work/outline.json --ground work/ground/ground.json --out work/selfcheck_lint.json
python scripts/build_deck.py --outline work/outline.json --ground work/ground/ground.json \
    --out out/slides.pptx --template template.pptx --preview-dir out/preview --result out/result.json
python scripts/edit_deck.py --deck out/slides.pptx --ground work/ground/ground.json \
    --edits work/edits.json --out out/slides_v2.pptx --log out/edit_log.json \
    --evidence-map out/slides_evidence_map.json --evidence-map-out out/slides_v2_evidence_map.json \
    --evidence-map-csv-out out/slides_v2_evidence_map.csv
python scripts/diff_decks.py --old out/slides.pptx --new out/slides_v2.pptx \
    --out-json out/diff.json --out-md out/diff.md
python scripts/render_deck.py --deck out/slides_v2.pptx --outdir out/preview_v2 --json out/preview_v2/render.json
python scripts/check_deck.py --deck out/slides_v2.pptx --outline work/outline.json \
    --ground work/ground/ground.json --out work/selfcheck_check.json \
    --expected-slides 7 --allowed-numbers-file work/edits.json
```
有论文 PDF 的迁移案例，`outline_lint`/`check_deck`/`edit_deck` 另外加 `--paper-ground work/ground_paper/ground.json`。

## 本地试跑输出（合成材料；无真实 Office 环境）

**生成 + 编辑**（初版 8 页）：

- `outline_lint: PASS | slides=8 evidence_covered=6 quotes=7/7 numbers=6/6`
- `edit_deck: applied=7 rejected=1 slides=7`（拒绝：`set_claim` 的 `37%` 不在 p5）
- `diff_decks: slides 8 -> 7 | changed 5 (14 fields)`
- `check_deck: PASS | slides=7 notes=7 numbers=5/5`
- `layout_audit: slides=7 issues=0 by_code={} severe=0`
- `template_inheritance: PASS | template_parts=25 missing=0 changed=0 added=3`
- `evidence_map: kept=6 dropped_evidence=1`；`versions.json` v1（8 页）+ v2（7 页）
- `result.status="partial"`（原因：`office_backend_not_found`，预览未生成）

**起始稿迁移 + 编辑**（初版 8 页）：

- `edit_deck: applied=5 rejected=1 slides=7`
- `check_deck: PASS | slides=7 notes=7 numbers=12/12`
- `layout_audit: severe=0`；`template_inheritance: PASS`；图片 1、表格 1 保留
- `diff_decks: slides 8 -> 7 | changed 7 (25 fields)`

**渲染分支**：本机没有真实 Office。用明确标注的测试替身（`test_v3/fake_office/soffice.cmd`）验证了
`build_deck → edit_deck → render_deck → render_check` 的代码路径（编辑后 7/7 页、页数匹配、无 error）；
替身不是渲染证据。评测环境有 soffice 时会走真实导出；若只有外部 Office 渲染工具，按 `SKILL.md` 第 4 节三行恢复。

> 说明：`example_outline.json` 第 1 页是封面（不需要证据锚），所以 12 页示例的 `evidence_covered=11` 对应 11/11 内容页。
