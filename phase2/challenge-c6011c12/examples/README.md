# 最小调用示例（合成系列图案例，非官方测试案例结果）

用一份**合成**的小案例（`case_synth`：两张已有 SVG（F1、F2，故意用 Comic Sans / Georgia / Times、品红 / 荧光绿 / 天蓝 等杂色、线宽 4.5 / 3.2 / 2.8）
＋ 一张待新增 F3（小鼠→纳米粒→细胞））跑通全链。**不是官方案例的答案。**

## 复现

```bash
python scripts/run_all.py --input work/case_synth --out work/out --work work/run
```

本地试跑输出（`PYTHONIOENCODING=utf-8`）：

```
case_brief: figures=3 assets=3 colors=['橙','灰','蓝'] fonts=['Arial'] missing=0
style: palette=['#0072B2', '#E69F00', '#009E73', '#D55E00', …] fonts=['Arial','Helvetica','DejaVu Sans'] stroke=1.5 canvas=1200x800
build_series: figures=3 modes=['author','restyle'] png_ok=3/3
  F1 restyle nodes=2 labels=3 png=True
  F2 restyle nodes=2 labels=3 png=True
  F3 author  nodes=3 labels=3 png=True
check_series: PASS | errors=0 warnings=0 figures=3 objects=3 png_ok=3/3
run_all: status=success figures=3
```

## 本目录文件

| 文件 | 说明 |
|---|---|
| `example_case_brief.json` | `case_brief.py` 抽出的图稿/素材/样式要求/输出契约（含 missing 列表） |
| `example_figures_spec.json` | `figures_spec.json`：每张图的模式、节点、边、必须保留标签、节点数、方向 |
| `example_style.json` / `example_style.md` | 唯一风格源：调色板、角色色、字体栈、字号/线宽阶梯、画布、`color_map` |
| `example_asset_map.json` | 素材 → 对象 → glyph → 出现在哪些图的哪些节点 |
| `example_series_build.json` | 每张图的模式、节点数、文本标签、改动计数（colors_mapped / font_fixed / font_size_snapped / stroke_snapped）、PNG 状态 |
| `example_F3_authored.svg` | author 模式生成的 F3 可编辑 SVG（`data-object` / `data-glyph` 留痕） |
| `example_series_report.json` | `check_series.py` 的复核结果（`ok: true`，assets 3/3 mapped，png_ok 3/3，含 `count_check`） |
| `example_result.json` | `run_all.py` 写出的 `result.json`（示意；含 required_files/must_keep/sources/count_check 的 v2_candidate 结构） |

## 这套合成案例里发生了什么

| 图 | 模式 | 动作 |
|---|---|---|
| F1 | restyle | 4 个颜色经 `color_map` 换 token、3 处字体改 `Arial, Helvetica, 'DejaVu Sans', sans-serif`、3 处字号吸附（20→22、15→16、15→16）、2 处线宽吸附（4.5→3.0、3.2→3.0）；文本「纳米粒递送核酸 / 纳米粒 / DNA」逐字未变 |
| F2 | restyle | 8 处颜色、3 处字体、3 处字号、2 处线宽（2.8→3.0、2.0→2.25）；文本「细胞摄取 / 细胞 / 纳米粒」未变 |
| F3 | author | 3 个节点按 `left-to-right` 自动布局，`小鼠`→mouse、`纳米粒`→nanoparticle、`细胞`→cell（glyph 库），同一 `style.json` 的角色色与字号 |

`color_map`（示例）：`#FF00FF→#CC79A7`、`#00FF00→#009E73`、`#1E90FF→#56B4E9`、`#87CEEB→#0072B2`、`#FFA500→#E69F00`、`#FFD700→#F0E442`；
无彩色（`#444444` 等）归到 `roles.line`/`roles.neutral`，白/黑归到 `roles.bg`/`roles.text`。
