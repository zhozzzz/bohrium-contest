# 本地合成案例对照（v2 → v3，非官方白板）

> 说明：这不是官方"基础 Agent vs Skill Agent"对照实验，而是同一套合成材料上、同一套脚本口径做的本地回归对照。
> 所有数字都来自实际运行；**没有平台基准分**。

## 迁移分支（合成起始稿 8 页 + 16:9 目标模板）

| 指标 | v2（无迁移路线） | v3（migrate） |
|---|---|---|
| 输入里有起始稿时 | 把内容 pptx 当模板/从论文重挑句子，起始稿内容与备注基本丢失 | 逐页读起始稿，保留内容、图片、表格、备注与页号 |
| 成品页数 | 取决于论文抽取，不是起始稿 | 8 页（与起始稿一致） |
| 图片 | 不读起始稿图片 | 1/1 原样保留（sha256 去重，等比放入占位符，不裁切） |
| 表格 | 不读起始稿表格 | 1/1 重建为原生可编辑表 |
| 备注 | 只能由论文重写 | 8/8 保留（含原备注，`notes_origin=source`），全文另存 `work/source_notes.json` |
| 页级来源 | 只能指向论文页 | 每页 `source.{deck,slide,layout}`，`migration_map.json` 可逐页核对 |
| 模板继承证明 | 无 | `template_inheritance.json`：25 个模板部件 0 缺失 0 改动 |
| 渲染核对 | 无 | `render_check.py` R1–R5（有真实后端时 PDF/PNG） |
| 结果字段 | case_id/status/artifacts/selfcheck/render/uncertainty/change_log | 再加 `status_reasons`、`sources`、`uncertainty_by_category`、`output_contract` 原样保留 |

## 本地实测结果（v3）

- 迁移：lint PASS（quotes 6/6、numbers 6/6）、check PASS（numbers 12/12）、layout `issues=0 severe=0`、继承 PASS、notes 8/8；
- 生成：lint PASS（quotes 7/7、numbers 6/6）、check PASS（numbers 6/6）、layout `severe=0`、继承 PASS；
- 边界：只有起始稿、文件名无角色线索、模板带 2 张示例页、`slide_limit=5`、备注重复、超预算文字、`pypdf` 回退均已跑过；
- 渲染：本机无真实 Office，`status=partial` + `render.unavailable_reason="office_backend_not_found"`；
  用测试替身验证了 `build_deck → render_check` 代码路径（8/8 页、8/8 标题、字体提示），**不是渲染证据**。

## 怎么读

1. 迁移不是"换配色"：内容、图片、表格、备注、页号都要在，并且能逐页对上起始稿；
2. 模板继承不是"看起来像"：母版/版式/主题部件逐字节对比，改没改一目了然；
3. 检查器本身也被负例验证：故意注入越界文本框、拉伸图片、残留 `Click to add`，`layout_audit` 能报出 L1/L2/L4；
4. 这些是本地合成回归，正式对照由平台生成。

## 12-25 返修（A1–A4 / B1–B4）本地验证

| 返修点 | 本地实测 |
|---|---|
| A1 改 outline 后重跑不被覆盖 | 手工把默认 `outline.json` 的 claim 改成 `UNIQUE_HUMAN_EDIT_MARKER` → 原命令重跑，**修改保留**；加 `--fresh` 才重新抽取（标记消失） |
| A2 output_contract 真实值 | `id=abc-123` + 自定义 `required_files: ["deck.pptx","result.json","preview/slides.pdf","outline.json"]`：`deck.pptx` 真实存在、`deck="deck.pptx"`、无 PDF 时 `preview=null`、`missing_required_files=["preview/slides.pdf"]`；`must_keep` 是结构化核对，顶层不再出现契约说明文案 |
| A3 lint 失败仍留 pptx | 人为把一条 `source=paper` 引文改错 → `outline_lint FAIL`，但仍产出可打开 `slides.pptx`，`status=partial`、`status_reasons` 记录 E1 错误；`run.py` 不因 lint 失败而丢弃整册 |
| A4 迁移 + 论文事实源 | 起始稿 + 论文 PDF：自动生成 `work/ground_paper/ground.json`；加一条 `source="paper"` 的论文逐字证据 → `paper_quotes=1/1`、lint PASS；改错该引文 → E1 报 `(paper)` 并降 partial |
| B1 页数上限键 | `case.json` 同时有 `source_slide_count=6` 与 `slide_limit=8`、起始稿 8 页 → 成品仍 8 页（不再取 min=6） |
| B2 角色混淆文件名 | `source_template.pptx` 被判模板、`target_deck.pptx` 被判起始稿（不再因 `target`/`source` 单词误判） |
| B3 原生 chart | 含 chart 的起始稿 → outline 里该页 `table_origin="chart"`，成品页是 4×3 原生可编辑表（类别/Series 1/Series 2） |
| B4 office-renderer | `find_office_backend` 不再把未验证的 office-renderer 当作可用后端；`SKILL.md` 给出 `adopt_preview → render_check → finalize_result` 三条恢复命令并警告不要重跑 `run.py`/`build_deck.py` |
