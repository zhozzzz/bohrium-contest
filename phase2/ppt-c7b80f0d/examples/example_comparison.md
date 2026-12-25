# 本地代理基线对照（示例 · 同一篇论文，同口径指标）

> 说明：这不是官方"基础 Agent vs Skill Agent"对照实验，而是同一篇论文上、用同一套脚本口径做的
> 本地代理基线（段落搬运版）对照，用来展示本 Skill 的闸门在拦什么。

**论文**：ControlNet，arXiv:2302.05543（33 页，30 条图表题注）

| 指标 | 基线 A：段落搬运 | 本 Skill B：证据锚定大纲 |
|---|---|---|
| 页数 | 2（摘要按句切块） | 12（封面/问题/方法×2/图/结果×4/边界/总结） |
| 有页级 claim 的页 | 0 / 2 | 12 / 12 |
| 证据锚（page + 逐字引文） | 0 | 12 条，12/12 逐字回查通过 |
| 讲稿备注 | 0 | 12 / 12 |
| 页面数字可追溯 | 5 / 5（整段照抄） | 40 / 40 |
| 单页正文密度（单位，上限 380） | 最高 577（超预算，溢出风险） | 最高 154 |
| 备注与页面文字 3-gram 重合 | — | 最高 0.256（阈值 0.35） |

**怎么读这张表**

1. 段落搬运的"数字可追溯"同样是 100%——但它的产物**没有 claim、没有证据位置、没有备注**，
   听众既不知道这页想说什么，也没法核对数字来自哪一页；
2. 本 Skill 的增量是**可机器复核**的：引文逐字回查（12/12）、数字可追溯（40/40）、密度不超预算（154<380）、
   备注不复述（0.256<0.35）——任何一条不满足，`outline_lint.py` 报告 FAIL；新 `run.py` 仍会建 partial 便于诊断，
   但必须先修到 PASS 再交；
3. 这个对照是在本地用脚本构造的代理基线，**不是**官方白板结果；正式对照由平台生成。

> 上面的 ControlNet 数字是 v1 本地记录（2026-12-15），保留作设计动机；本轮升级没有删掉页级大纲/证据/备注结构。

## 12-25 增量升级后的合成案例自测

| 防线 | 本地实测 |
|---|---|
| 论文 ground | 6 页；图/表题注各 1；`pdftotext` 缺失时自动 `pypdf` 回退，记 `cannot_judge` |
| 证据闸门 | `outline_lint PASS`（quotes 7/7、numbers 6/6、evidence 6/7）；E1/E2/E3/E5 原样保留 |
| 建稿/版面 | 8 页；`check_deck PASS`（numbers 6/6）；`layout_audit severe=0`；模板继承 PASS（25 部件 0 改动） |
| 手写大纲保留 | 改 outline claim → 原命令重跑 `marker_survived=True`；`--fresh` 才重建默认 outline |
| 安全骨架 | 0.4s 后中断，`result.json` 已存在（`status=partial`、`stage=started`、`case_id` 正确） |
| 契约真值 | `id=abc-123` + 全说明串契约 → `deck="renamed_deck.pptx"`（真实复制）、`preview=null`、缺失 PDF 如实列、`must_keep` 结构化、未知键 null 进 notes、顶层无说明文案 |
| lint FAIL | 仍产出 8 页可打开 `slides.pptx`，`status=partial`，`selfcheck.outline_lint=FAIL` |
| 外部预览接管 | `adopt_preview → render_check → finalize_result` 三行跑通；不再重跑建稿 |
