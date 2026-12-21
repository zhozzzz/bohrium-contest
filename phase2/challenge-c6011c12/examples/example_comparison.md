# 与“默认做法”的对照（本地构造，非官方白板）

> 用同一份合成小案例（F1、F2 已有 SVG 风格杂乱 + F3 待新增），按评分四条维度对照"每张图各画各的 / 让生图模型重画一遍"
> 与本 Skill 的产物。数字均来自本地试跑（`example_series_build.json` / `example_series_report.json`）。

| 评分维度 | 默认做法常见结果 | 本 Skill 在示例上的结果 |
|---|---|---|
| 指定对象和素材是否用对 | 素材名靠肉眼对；同一"纳米粒"在不同图里画成圆、六边形、方块 | 对象名 `glyphs.canonical_object` 归一（纳米粒→nanoparticle、细胞→cell、小鼠→mouse）；`asset_map.json` 记 3/3 素材 mapped、各自出现在哪些图的哪些节点 |
| 画法、配色、字体是否统一 | 每张图各自的调色板与字体（示例原图：Comic Sans / Georgia / Times，品红 / 荧光绿 / 天蓝，线宽 4.5 / 3.2 / 2.8 / 2.0） | 唯一 `style.json`：F1 改色 4 处、字体 3 处、字号 3 处、线宽 2 处；F2 改色 8 处、字体 3 处、字号 3 处、线宽 2 处；复核 S2 调色板合规、S3 字体统一、S4 线宽在阶梯、S5 同对象同 glyph 全过（3 个对象） |
| 需要保留的内容是否完整准确 | 让生图模型"重画"时标签易被改写/糊掉，节点数会漂移（栅格图无法逐字核对） | 文本以 `<text>` 保留：S7 用文本多重集比对（F1/F2 与输入一字不差）；F3 节点数 3 == `node_count`，`required_labels` 全在 |
| 图稿和配置是否符合交付要求 | 只交图，不给样式配置或素材映射，换图后无法复用 | 交付 `figures/F1|F2|F3.svg`（可编辑、无 `<image>`）+ `.png` 预览（3/3 出图）+ `style.json`（含 `color_map`）+ `asset_map.json` + `series_report.json` + `result.json` |

## 补充：复核拦截了哪些常见问题（本 Skill 的 check_series）

| code | 若不统一的典型表现 | 判据 |
|---|---|---|
| S2 | 某张图还留着 `#FF00FF` | SVG 里所有 hex ∈ palette ∪ roles |
| S3 | 某张图还用 Times / 宋体 | 根元素与所有元素 `font-family == style.font_family` |
| S4 | 某处线宽 4.5 / 2.8 | `stroke-width` ∈ 阶梯（或其比例倍） |
| S5 | 纳米粒在 F1 是圆、在 F3 是六边形 | 同 `data-object` 的 `data-glyph` 与 glyph 标记完全一致 |
| S6 | 新增图少了标签或节点数不对 | `required_labels` 全在 `<text>`；author 节点数 == `node_count` |
| S7 | restyle 把"DNA"改成了"DNA 分子" | 文本多重集与输入 SVG 完全一致 |
| S9 | 标签被转成轮廓、图里塞了位图 | 含 `<text>`、不含 `<image>` |

**本地试跑**：`check_series` PASS（errors 0 / warnings 0）；3 张图、3 个对象、PNG 3/3。

**已知限制（本地验证中未见失败，但属于设计边界）**：只已给节点/标签/方向作图，不发明科学内容；
输入 SVG 若用 path 曲线/渐变/滤镜，restyle 会保留其结构但不重绘（`<image>` 另计 warning）；
无 Pillow 环境只出 SVG，PNG 预览缺失会在 `result.json.uncertainty` 写明。
