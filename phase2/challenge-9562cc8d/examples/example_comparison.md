# 与“默认出图 / 旧包”的对照（示例，本地构造，非官方白板）

> 说明：不是官方“基础 Agent vs 加载 Skill”对照；是把默认 matplotlib 出图和旧包常见行为，
> 与本包按同一套 F1–F12 检查表逐项对照。数据同示意图（3 组 × 12，含 2 个缺失）。

| 检查/能力 | 默认 `plt.bar`+`savefig` 或旧包 | 本 v2 |
|---|---|---|
| 输入 | 手填列名；无表头首行易被当表头；SQLite 只读单表 | 读 `case.json` 自动选列；**首行保护**；SQLite `query/table/最大表` + 表清单 |
| 图数 | 单图 | 多题多面板 A/B/C；无 `--x/--y` 也可跑 |
| 统计 | 只 mean±SD，旧包明确“不做假设检验” | 2 组 Welch t/Mann-Whitney；≥3 组 ANOVA/Welch/Kruskal + Holm；相关 Pearson/Spearman |
| 显著性 | 无 | 括号+星号/校正 p 或紧凑字母；图注写方法和 n |
| F1 导出 | 默认 dpi 100，只有 PNG | 300 dpi PNG + 矢量 PDF |
| F2 标目单位 | 常漏单位 | 列名/单位解析；坐标轴标目带单位 |
| F3 图注 | 无或只有标题 | 方法/p/n/SD/面板/数据源；可独立读懂 |
| F4 数值 | 无回算 | `figure_meta` 现算 n/mean/sd（或 r/p）；`figure_check` 源表重算比对 |
| F5 配色 | 默认 C0 | Okabe-Ito；前 4 色灰度亮度差 ≥0.03 |
| F6/F7 | 默认字号/画布 | 最小 7pt；宽 70–190mm；300dpi |
| F8 图型 | 凭直觉，可能饼图 | 数据结构规则：分类>8→barh、连续→scatter、分布→hist；禁 pie/3D |
| F9 中文 | 缺 CJK 变方块 | 自动挑选 CJK 字体（本机 Microsoft YaHei 实际渲染）；缺时 warning |
| F10 统计回算 | 无 | 从源表重算 p/统计量/post-hoc/相关，与 meta 比对 |
| F11 面板 | 无 | A/B 编号与图注编号一致 |
| F12 数据 | 无 | 数据 sha256 与 meta 一致 |

本地四组真实公开数据形态（Concrete/Iris 无表头/Wine 无表头/SQLite 两表）的旧 vs 新实测见 `SUBMISSION.md` §3；测试图片/PDF 不在包内，在 `diag/v2_local_out/`。
