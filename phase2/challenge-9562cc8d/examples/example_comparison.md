# 与“默认出图”的对照（示例，本地构造，非官方白板）

> 说明：这不是官方“基础 Agent vs 加载 Skill”对照，而是把“默认 matplotlib 出图”的常见做法与
> 本 Skill 的产物按同一张检查表（F1–F9）逐项对照，用来展示检查项在拦什么。

数据同示意图（3 组 × 12，含 2 个缺失）。

| 检查项 | 默认做法 `plt.bar(...)` + `savefig("x.png")` | 本 Skill |
|---|---|---|
| F1 导出 | `savefig` 默认 dpi=100，只有 PNG | 300 dpi PNG + 矢量 PDF |
| F2 轴标目单位 | 常只写列名，漏 `%` | 从列名解析单位，标目为 `细胞活力 (%)` |
| F3 图注 | 无图注（或只写标题） | `figure_caption.txt`：图型、变量、误差线（SD）、`n = 11/12`、描述性统计说明、数据来源 |
| F4 数值一致 | 无 meta，无法回算 | `figure_meta.json` 存每组 n/mean/sd + 数据 sha256，`figure_check` 独立重算逐组比对（3/3 通过） |
| F5 配色 | 默认 `C0=#1f77b4`（不在 Okabe-Ito 表内） | Okabe-Ito 前 4 色；亮度差 ≥0.03 |
| F6 字号 | 默认 10pt（可能超小字） | 8/8/7/7 阶梯，最小 7pt |
| F7 画布 | 默认 6.4×4.8 in（162mm） | 85 mm 单栏（分类多时 120 mm） |
| F8 图型规则 | 无序分类柱状 vs 饼图凭直觉 | 规则表：分类≤8→bar、>8→barh、分类×分类→grouped/heatmap、时间→line、连续→scatter、单数值→hist |
| F9 中文字体 | 默认 DejaVu 无 CJK → 方块 | 自动挑已装 CJK 字体（示例环境为 Microsoft YaHei）；缺失时告警 |

结论（本地口径）：默认做法在 F1/F2/F3/F4/F5 上不通过（无图注、无单位、dpi 100、默认色、无可回算记录）；
本 Skill 的产物 9 项全过（`figure_check` `ok=true`，errors 0，warnings 0）。
