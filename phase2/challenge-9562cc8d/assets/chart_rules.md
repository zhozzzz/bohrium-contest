# 图型选择规则（chart_advisor 使用）

输入：`profile.json` 里每列的 `dtype`（numeric / datetime / categorical / text）与 `unique`。

| 条件 | 图型 | 误差线/标注 | 不推荐（理由） |
|---|---|---|---|
| `x` categorical 且 `unique ≤ 8`，无 hue | `bar` | 组均值 ± SD；柱上 `n=` | `pie`（角度夸大差异，无法精确比较）、3D 柱（透视扭曲长度） |
| `x` categorical 且 `unique > 8` | `barh`（按均值降序） | 同上 | 竖向柱（标签重叠）、`pie` |
| `x` categorical + `hue` categorical（≤8×4） | `grouped_bar` | 组均值 ± SD；图例 = hue | 堆叠柱（读不出绝对值）、双轴（量纲混用误导） |
| 组合超过 8×4 | `heatmap` | 单元内标数值 + colorbar(带单位) | 堆叠柱 |
| `x` datetime | `line` | 均值折线 + SD 误差线 | 并列柱（时间序列应连续）、`pie` |
| `x` numeric 且 `unique ≤ 12` | `line` | 同上 | `pie` |
| `x` numeric 且 `unique > 12`，`y` numeric | `scatter` | 图注/角标给 Spearman ρ、n | 柱状（连续 x 用柱暗示离散）、百分比堆积 |
| 仅单个 numeric `y` | `hist` | 自动分箱 + `n =` | `pie` |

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

- 默认只做**描述性统计**：均值 ± SD、n；图注写明"未做假设检验"。
- 若题目要求检验：方法写全（如 t 检验 / Mann-Whitney U / ANOVA + 事后校正），在 `chart_plan` 与图注中写；不要在图上画未计算的显著性星号。
