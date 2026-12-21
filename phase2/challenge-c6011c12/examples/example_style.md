# 系列图样式规范（style.json 的可读版）

- 画布：1200 × 800（viewBox 0 0 1200 800）
- 字体栈（全系列统一）：Arial, Helvetica, 'DejaVu Sans', sans-serif
- 字号阶梯：panel 22 / title 16 / label 12 / small 10
- 线宽阶梯：[0.75, 1.0, 1.5, 2.25, 3.0]（默认 1.5）
- 节点大小：s = 57.142857142857146（同一图内所有对象同尺寸）

## 语义角色 → 颜色

| 角色 | hex | 用途 |
|---|---|---|
| primary | #0072B2 | 主体对象（细胞/粒子/仪器） |
| secondary | #E69F00 | 次级结构（细胞核/内腔） |
| accent | #009E73 | 强调（载荷/活性/关键标记） |
| highlight | #D55E00 | 警示/差异 |
| neutral | #999999 | 中性底（板、管体、膜带） |
| line | #333333 | 描边、连线 |
| text | #1A1A1A | 文字 |

## 规则

- `same_object_same_glyph`: True
- `same_role_same_color`: True
- `text_as_text`: labels kept as <text> (editable), never outlined
- `no_raster`: no <image> raster inside SVG unless the case supplies it
- `palette_only`: all fills/strokes must come from palette/roles

## 来源
- 颜色词：['蓝', '橙', '灰']
- 字体提示：['Arial']
