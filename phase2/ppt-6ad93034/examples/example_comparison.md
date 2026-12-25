# 本地合成案例对照（上一版 → v3，非官方白板）

> 说明：这不是官方"基础 Agent vs Skill Agent"对照实验，而是同一套合成材料上、同一套脚本口径做的本地回归对照。
> 所有数字都来自实际运行；**没有平台基准分**。

## 生成 + 编辑（合成 PDF + 模板，初版 8 页）

| 指标 | 上一版 | v3 |
|---|---|---|
| 最终交付指向 | `result.artifacts.deck_pptx` 仍可能指向初版 | 有编辑时指向 `slides_v2.pptx`，另存 `deck_initial_pptx` |
| 编辑后自检 | `check_deck` 只查初版 | `check_deck` / `layout_audit` / `render_check` / 继承证明全部查**最终版** |
| 证据映射 | move/drop 后不更新 | `slide` 号与 `slide_title` 自动跟随新页序；被删页证据单列（kept 6 / dropped 1） |
| 版本账 | 只有 `versions.json` 的改后版 | v1 初版 + v2 改后版（sha256/页数/时间） |
| 逐版 diff | 有 | 有（5 页 / 14 字段，页数 8→7） |
| 编辑不变量 | I1–I4 | I1–I4 + I4 只要求"原本有页脚的页不要改丢"；`allowed_numbers` 支持 |
| 渲染 | 初版 PDF | 编辑后用 `render_deck.py` 重新渲染最终版；无后端如实写 partial |
| 模板继承 | 无 | `template_inheritance.json` 字节级对比（25 个部件 0 改动） |

**v3 本地实测**：`outline_lint` PASS（quotes 7/7、numbers 6/6）；`edit_deck` applied=7 / rejected=1；
`check_deck` PASS（numbers 5/5）；`layout_audit` severe=0；`template_inheritance` PASS；`diff` 5 页/14 字段。

## 起始稿迁移 + 编辑（8 页英文起始稿 + 16:9 模板）

- 初版 8 页（图片 1、表格 1、notes 8/8）→ 编辑 applied=5 / rejected=1 → 最终 7 页；
- `check_deck` PASS（numbers 12/12）；`layout_audit` severe=0；`template_inheritance` PASS；`diff` 7 页/25 字段；
- 被拒编辑：`set_claim` 的 `37%` 不在起始稿对应页 → 回滚并写 `edit_log.rejected`。

## 怎么读

1. 编辑不是"把 PPT 改一改"：每条改稿都要过数字/密度/备注/证据页脚四道不变量，违规回滚并留痕；
2. 改完的最终 deck、证据映射、自检、渲染、版本账、diff 必须互相对齐，不能"草稿改了、交付还是旧版"；
3. 这些是本地合成回归，正式对照由平台生成。

## 12-25 返修（SciMaster 008/013）本地验证

| 返修点 | 本地实测 |
|---|---|
| A1 outline 覆盖 | 手改默认 `outline.json` 后原命令重跑，标记保留；加 `--fresh` 才重新抽取 |
| A2 契约真值 | 自定义契约 `renamed_deck.pptx` 真实复制且等于最终 `slides_v2.pptx`；`deck`/`preview`/`edit_log`/`versions`/`diff`/`report` 均为真实值或 null；`required_files`/`missing_required_files` 如实列；未知键 null 且进 `output_contract_notes`；顶层无说明文案 |
| C 保底骨架 | 运行 0.4s 后中断，`result.json` 已存在：`status=partial`、`stage=started`、`artifacts={}`、`case_id` 正确 |
| 013 同类防线 | `case_id` 认 `id`；`source_slide_count=6` + `slide_limit=8` + 8 页起始稿 → 8 页；论文 PDF + 起始稿生成 `ground_paper`，`source="paper"` 正确引文 1/1 PASS、改错 E1 报 `(paper)`；原生 chart → 4×3 原生表；`case.json` 只读 |
