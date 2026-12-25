---
name: series-figure-style-kit
description: 把一组科研系列图做成"同一套画法/配色/字体"并产出可复用的素材与样式配置：读 case（图稿清单、素材、样式要求）→ 生成唯一风格源 style.json（语义角色配色、字体栈、字号/线宽阶梯、画布）→ 已有 SVG 图稿 restyle（颜色经持久 color_map 跨图同色同映射、字体/字号/线宽吸附到阶梯、文本一字不动）或新增图稿 author（同一对象调用同一 glyph，节点/标签/方向按规格）→ 栅格化 PNG 预览 → 独立复核（调色板/字体/线宽/画法一致/内容保留/文本未改/素材映射/可编辑 SVG）→ style.json + asset_map.json + figures/*.svg|png + result.json。适用于"系列图素材与风格统一 / 替换或增补图稿仍沿用既有样式 / 对象画法与图标统一"类任务。
---

# 系列图的素材与风格统一（样式 token 化 + 画法库）

把一组"各画各的"科研图稿，收进**同一套样式 token 与同一套对象画法**里；新增或替换图稿时，只要还读同一个 `style.json` 与 `glyphs.py`，风格就自动延续。

三条纪律：**样式只认一个源（`style.json`）；同一对象永远调同一个 glyph；原有文本与节点数一字不改。**

## 0. 适用与不适用

- 适用：一套（≥2 张）科研示意图/流程图/机制图的风格统一；已有 SVG 的改造（restyle）；新增/替换图稿按既有风格续画（author）；输出可复用的 `style.json` 与 `asset_map.json`。
- 不适用：替用户发明科学内容（只按 case 给的节点/标签/方向作图）；照片级写实插画；数据图表（那是另一类）；论文排版。
- 运行时：`/input/case.json`、`/input/task.md` 与素材；工作 `/app/work`；产物 `/app/output`。

## 1. 硬规则

1. **唯一风格源**：所有图共用一份 `style.json`（角色色、字体栈、字号阶梯 panel 22 / title 16 / label 12 / small 10、线宽阶梯 0.75/1.0/1.5/2.25/3.0、画布、边距）。
2. **同对象同画法**：对象名（中英混写皆可）经 `glyphs.canonical_object` 归一到 glyph；同一 glyph 在所有图里用同一段标记、同一尺寸、同一角色色（`data-object` / `data-glyph` 留痕，供复核）。
3. **同色同映射**：restyle 时原色 → 调色板 token 的映射写在 `style.json.color_map`（持久），跨图再遇同色必得同一 token；白/黑自动归到 `roles.bg` / `roles.text`。
4. **文本不动**：restyle 只改颜色/字体/字号/线宽，`<text>` 内容一字不改（`check_series` S7 用文本多重集比对）；标签保持为 `<text>` 可编辑，不转曲、不塞 `<image>` 栅格。
5. **原有内容为准**：节点数、标签、方向（left-to-right / right-to-left / top-to-bottom / bottom-to-top / ring）按 case 与 `figures_spec.json`；author 图的节点数必须等于 `node_count`。
6. **素材有对应**：`asset_map.json` 写清"素材 → 对象 → glyph → 出现在哪些图的哪些节点、计数"；没映射上的素材列进 `unmapped_assets`（进 `uncertainty`）。
7. **生成图稿而不是写建议**：交付实际 `figures/<id>.svg`（+ `.png` 预览）、`style.json`、`asset_map.json`、`series_report.json`、`result.json`。

## 2. 流程（按顺序做）

脚本在 `$SKILL/scripts/`（运行时通常 `/skills/weekly-skill/scripts/`）：

```bash
SKILL=/skills/weekly-skill          # 找不到就 find / -name build_series.py
```

### 第 1 步：先跑一遍拿到草稿（不判断任何东西）

```bash
python $SKILL/scripts/run_all.py --input /input --out /app/output --work /app/work
```

它会：`case_brief.py`（抽图稿/素材/样式要求 → `work/case_brief.json` + `work/figures_spec.json` 草稿）→
`style.py`（→ `/app/output/style.json` + `style.md`）→ `build_series.py`（→ `figures/*.svg|png`、`series_build.json`、`asset_map.json`）→
`check_series.py`（→ `series_report.json`）→ `result.json`。

### 第 2 步：读题、改 `figures_spec.json`（这一步是判断，别省）

打开 `/app/work/case_brief.json` 与 `/app/work/figures_spec.json`，对照 `task.md` 校正：

- 每张图 `id` / `title` / `mode`（`restyle` 有 SVG 输入；`author` 新增或替换）；
- `nodes`：`[{id, object, label}]`（可给 `x`,`y`；不给则按 `orientation` 自动布局，5 个以内排一行，多于 5 个自动分行）；
- `edges`：`[{from, to, type}]`，`type` 取 `arrow` / `inhibit`（T 形抑制）/ `dashed`；
- `required_labels`（必须原样保留的文字）、`node_count`（节点数）、`orientation`；
- restyle 图要给 `input_svg`（相对 `/input` 或绝对路径）。

改完再跑一遍同一条命令；`check_series` 要 PASS。

### 第 3 步：可选的样式微调

```bash
python $SKILL/scripts/run_all.py --input /input --out /app/output --work /app/work \
    --palette "#0072B2,#E69F00,#009E73" --fonts "Arial,Helvetica" --canvas 1200x800
```

`style.py` 也可以单独跑：`python $SKILL/scripts/style.py --brief work/case_brief.json --out out/style.json --palette ...`。

### 第 4 步：交付前自检

```bash
python $SKILL/scripts/check_series.py --out /app/output --spec /app/work/figures_spec.json --brief /app/work/case_brief.json
```

全过再交：`/app/output/{style.json, style.md, asset_map.json, figures/*.svg, figures/*.png, series_build.json, series_report.json, result.json}`。

## 3. 对象画法库（`glyphs.py`，18 个 glyph）

| 对象（canonical） | 常见叫法（自动归一） | 画法 |
|---|---|---|
| `cell` | 细胞 / cell / T 细胞 / 癌细胞 | 椭圆 + 核（primary + secondary） |
| `neuron` | 神经元 / neuron | 胞体 + 树突 + 轴突终末 |
| `nanoparticle` | 纳米粒 / 纳米颗粒 / 纳米载体 / NP | 圆 + 5 个载荷点（secondary + accent） |
| `liposome` | 脂质体 / 囊泡 / 外泌体 / 胶束 / vesicle | 双线环 + 10 个头基 + 核心 |
| `molecule` | 分子 / 化合物 / 小分子 | 六元环 + 顶点 + 侧链 |
| `drug` | 药物 / 胶囊 / 药片 | 双色胶囊 |
| `dna` | DNA / 核酸 / 基因 / 质粒 | 双螺旋折线 + 碱基对 |
| `protein` | 蛋白 / 酶 / 多肽 | 多边形团块 + 活性位点 |
| `antibody` | 抗体 / IgG / Fab | Y 形 |
| `membrane` | 膜 / 细胞膜 / 脂质双层 | 双线 + 头基 |
| `receptor` | 受体 / 抗原 / 配体 / 通道 | 膜 + Y 形受体 |
| `bacteria` | 细菌 / 大肠杆菌 / 菌 | 杆菌 + 鞭毛 |
| `virus` | 病毒 / 噬菌体 / AAV / 慢病毒 | 圆 + 8 根刺突 |
| `mouse` | 小鼠 / 鼠 / 动物 / 体内 | 躯干 + 头 + 耳 + 尾 |
| `flask` | 锥形瓶 / 烧瓶 / 反应瓶 | 锥形瓶 + 液面 |
| `syringe` | 注射器 / 注射 / 给药 | 针筒 + 活塞 + 针头 |
| `plate` | 孔板 / 培养板 / 96 孔板 | 板体 + 6 孔 |
| `unknown` | 认不出 | 虚线框 + 问号（并在 `uncertainty` 记"未识别对象"） |

配色角色（`style.json.roles`）：`primary` 主体、`secondary` 次级结构、`accent` 强调/载荷、`highlight` 差异、`neutral` 中性底、`line` 描边/连线、`text` 文字、`bg` 背景。
**跨图同一对象 = 同一 glyph = 同一角色色**；新对象请先在 `glyphs.py` 加一个函数再引用（改库而不是改单图）。

## 4. 复核（`check_series.py`）

| code | 查什么 | 判据 |
|---|---|---|
| S1 | 交付件 | 每张图 `figures/<id>.svg` 存在；PNG 预览存在（contract 提到 png 时缺失为 error） |
| S2 | 调色板合规 | SVG 里所有 hex 颜色 ∈ `palette ∪ roles` |
| S3 | 字体统一 | 根元素 `font-family == style.font_family`；任何元素自带字体也必须相等 |
| S4 | 线宽合规 | `stroke-width` ∈ 阶梯或其比例倍（0.8/1.3/1.4/1.6/2.6×，用于 glyph 细节线） |
| S5 | 画法统一 | 同一 `data-object` 在所有图里 `data-glyph` 与 glyph 内部标记完全一致 |
| S6 | 内容保留 | `required_labels` 全部出现在 `<text>`；author 图节点数 == `node_count` |
| S7 | restyle 文本未改 | 文本多重集 == 输入 SVG 文本多重集 |
| S8 | 素材映射/数量 | `asset_map.json` 存在；未映射素材列 warning；**count_check 对照 case 的 `count` 与图稿实际使用数，数量不足记 warning/uncertainty，不阻断出图** |
| S9 | 可编辑 | 含 `<text>`、不含 `<image>`（含栅格只 warning） |
| S10 | 配置齐全 | `style.json` / `series_build.json` / `asset_map.json` |

## 5. 异常处理（写进 `uncertainty` 再继续）

| 情况 | 处置 |
|---|---|
| case.json 字段名不熟 | `case_brief.py` 按路径关键词递归找（figure/fig/图、asset/素材/material、style/样式/palette/font/color）；找不到写进 `brief.missing`，再读 task.md 手工补 `figures_spec.json` |
| 图稿数量/编号变了 | `--spec` 指向新草稿；先跑一次看 `case_brief.json` 的 `figures` 列表 |
| 输入 SVG 带渐变/滤镜/`<image>` | restyle 保留结构（渐变引用不改），`<image>` 计数并 warning（S9）；必要时告知需人工确认 |
| 输入 SVG 无字体属性 | 根元素与所有 `<text>` 统一补 `font-family`（restyle 会补） |
| 对象名认不出 | 归到 `unknown` glyph，并在 `uncertainty` 记"未识别对象：…，请补 glyph" |
| 节点挤（间距 < 3.2×s） | `build_series` 自动缩小节点尺寸（下限 14）；仍挤则改 `orientation` 或给 `x,y` |
| 无 Pillow / 栅格化失败 | PNG 预览缺失：`png_ok=false` + `png_note` 写原因；SVG 仍交付；`check_series` 视 contract 给 error/warning |
| 文本里有 CJK | 预览用系统 CJK 字体（msyh/simhei/Noto/文泉驿）；找不到时用默认字体（可能出现方块，仅影响 PNG 预览，SVG 不缺字） |
| 需要"生图模型" | 可选：用 harness 的生图工具做纹理/背景素材放 `/app/output/assets/`；**图稿本体仍用可编辑 SVG**（生成模型是栅格，无法保证逐字标签与节点数不变）；若 case 明确要求图像模型出图，则在其 prompt 里嵌入 `style.json` 的角色色与构图，并把结果一并交付，同时说明 SVG 为准 |
| 需要多轮替换图稿 | 保持 `style.json` 与 `color_map` 不变，只改 `figures_spec.json` 重新跑 `build_series.py`，新图自动沿用既有风格 |
| 输出契约字段不熟 | `output_contract` 原样保留；顶层只填真实产物/真实值（`figures`/`asset_map`/`preview`/`style`/`series_report`/`count_check`）；`required_files` 逐项检查/复制、写 `missing_required_files`；`must_keep` 结构化；未知键 `null`+notes，不再镜像说明串 |

## 6. 交付清单

`style.json`（含 `color_map`）、`style.md`、`asset_map.json`、`figures/<id>.svg`、`figures/<id>.png`、
`series_build.json`（每图模式/节点数/改动计数/png 状态）、`series_report.json`、`result.json`
（case_id / status / artifacts / figures / objects / count_check / selfcheck / uncertainty / change_log /
required_files / missing_required_files / must_keep / sources）。

## 7. 自查清单

- [ ] 每张图都用了同一份 `style.json`、同一字体栈、同一字号/线宽阶梯？
- [ ] 同一对象（如"纳米粒"）在所有图里是不是同一个 glyph、同一个颜色？
- [ ] restyle 后的图文本有没有变（逐字比对）？节点数/方向对不对？
- [ ] author 新图的 `node_count` 与 `required_labels` 都对上了吗？
- [ ] `asset_map.json` 里每个素材都映射到对象并列出所在图了吗？
- [ ] SVG 是文本可编辑（`<text>`）、没有塞 `<image>`？PNG 预览都有？
- [ ] `check_series` PASS？`count_check` 是否如实写出（数量不足是 warning，不阻断出图）？
- [ ] `result.json` 有 case_id / status / count_check / uncertainty / sources，且顶层没有契约说明串？
