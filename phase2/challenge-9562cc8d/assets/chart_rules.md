# 图型选择规则（chart_advisor 使用）

输入：`profile.json` 里每列的 `dtype`（numeric / datetime / categorical / text）与 `unique`。

| 条件 | 图型 | 误差线/统计/标注 | 不推荐（理由） |
|---|---|---|---|
| `x` categorical / 低基数分组（≤8），无 hue | `bar` | 组均值 ± SD；`n=`；自动检验 + Holm；2–4 组括号，>4 组字母 | `pie`（角度夸大差异，无法精确比较）、3D 柱（透视扭曲长度） |
| 同上但 >8 类 | `barh`（按均值降序） | 同上 | 竖向柱（标签重叠）、`pie` |
| `x` 分类 + `hue` 分类（≤8×4） | `grouped_bar` | 组均值 ± SD；逐 hue 检验；图例 = hue | 堆叠柱（读不出绝对值）、双轴（量纲混用误导） |
| 组合超过 8×4 | `heatmap` | 单元数值 + colorbar（vmin/vmax 对齐源值） | 堆叠柱 |
| `x` 时间 | `line` | 均值折线 + SD 误差线；n | 并列柱（时间序列应连续）、`pie` |
| `x` 数值且 `unique ≤ 12`（题面要趋势） | `line` | 同上 | `pie` |
| `x` 数值（题面比较/分组）且 `unique ≤ 8` | `bar` | 组均值 ± SD + 检验 | 只列均值不检验 |
| `x` 数值（连续），`y` 数值问相关 | `scatter` | Pearson/Spearman r/p/n；不画误差线 | 柱状（连续 x 用柱暗示离散）、百分比堆积 |
| 仅单个 numeric `y` 且问分布 | `hist` | 自动分箱 + `n =` | `pie` |

## 配色（Okabe-Ito，色盲安全）

`#0072B2`（蓝）、`#E69F00`（橙）、`#009E73`（绿）、`#CC79A7`（紫红）、`#D55E00`（朱红）、`#56B4E9`（天蓝）、`#F0E442`（黄）、`#000000`（黑）。

使用规则：
- 类别 ≤4 时用前 4 色；>4 类改用 `barh` 或分面（不要堆到同张图）；
- 灰色打印/色觉障碍检查：前 4 色相对亮度差 ≥0.03（`figure_check` F5 会核）；
- 不要用彩虹色带（viridis 等连续色带只用于 heatmap 的数值映射）。

## 尺寸与导出

| 场景 | 宽 | 文件名 |
|---|---|---|
| 单栏（默认） | 85 mm | `figure.png` / `figure.pdf` |
| 分类 >4 类或分组柱 | 120 mm | 同上 |
| 双栏 | 180 mm | 同上 |

- PNG：`dpi=300`；PDF：矢量（`pdf.fonttype=42` 保留字体嵌入为 TrueType 子集）。
- 字号阶梯：正文 8pt、轴标目 8pt、刻度 7pt、图例 7pt、角标 6.5pt、最小 7pt。

## 统计标注口径

- 组间比较自动检验：2 组 Welch t（n 小/非参 Mann-Whitney）；≥3 组 ANOVA / Welch ANOVA / Kruskal-Wallis + 两两 Holm；图上画括号+星号/校正 p 或字母。
- 相关自动给 Pearson r/p + Spearman ρ/p/n；图注写明；不把相关当因果。
- 所有 p/均值/SD 由源表现算并写入 `figure_meta.json`，`figure_check` 独立回算；无法检验时写原因，不编造星号。
