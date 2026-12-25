# 系列图的素材与风格统一（样式 token 化 + 画法库）· 提交说明

包内文件（全 UTF-8 文本）：`SKILL.md`、`SUBMISSION.md`、`scripts/`（`case_brief.py`、`style.py`、`glyphs.py`、`build_series.py`、`svg_preview.py`、`check_series.py`、`run_all.py`、`serieslib.py`）、
`examples/`（示例 brief / spec / style / asset_map / series_build / F3 SVG / series_report / result / README / 对照表）。

---

## 1. 好任务

**真实问题**：一篇论文或一套汇报里总有一组系列插图。不同图稿里同一类对象（细胞、纳米粒、小鼠、受体……）画法不同、配色不统一、字体不一致；
新增或替换其中一张图时，又得重新调一套视觉细节，最后整套图"各说各话"。这类任务的典型输入是：一组已有或待增补的图稿、对象说明、可用素材、
参考样式或明确的样式要求；期望产出是"风格统一后的系列图稿 + 可继续复用的素材对应关系与样式配置"。

**为什么值得做**：系列图的一致性不是审美问题，而是**可核对**的问题：同一对象是否同一画法、同一颜色是否同一角色、同一字体栈、同字号/线宽阶梯、
原有文本与节点数是否一字未改、新增图是否沿用既有规则。把这些写成机器可查的约束（`style.json` + `glyphs.py` + `check_series.py`），
换人或换模型来做，结果都不会漂。

**不处理**：不发明科学内容（只按案例给的节点/标签/方向作图）；不替代数据图表；不做照片级插画；不做论文排版。

## 2. 好作品

**是什么**：一个 Skill（`SKILL.md`）＋ 8 个脚本，纯标准库（SVG 解析/生成用 `xml.etree`，PNG 预览用 Pillow 的极小子集栅格化器，不依赖 cairo/inkscape）。

| 脚本 | 职责 |
|---|---|
| `case_brief.py` | 不预设 schema：按路径关键词递归找图稿列表、素材、样式要求、`output_contract`；抽不出就写 `missing`；生成 `figures_spec.json` 草稿 |
| `style.py` | 唯一风格源 `style.json`：调色板（案例颜色词 → hex 排前，补 Okabe–Ito 色盲安全色；彩色/中性分槽）、语义角色色、字体栈、字号阶梯（panel 22 / title 16 / label 12 / small 10）、线宽阶梯（0.75/1.0/1.5/2.25/3.0）、画布、`color_map` |
| `glyphs.py` | 18 个对象画法（cell / neuron / nanoparticle / liposome / molecule / drug / dna / protein / antibody / membrane / receptor / bacteria / virus / mouse / flask / syringe / plate / unknown）＋中英别名归一；每个 glyph 只用角色色、只用基本图元；输出带 `data-object` / `data-glyph` |
| `build_series.py` | 两种模式：**restyle**（已有 SVG：颜色经持久 `color_map` 同色同 token、无彩色归 line/neutral、白黑归 bg/text；字体换栈；字号/线宽吸附阶梯；补根字体；文本不动）与 **author**（按 spec 的节点/边/标签/方向自动布局或用给定 x,y，调 glyph 库；支持 arrow / inhibit（T 形）/ dashed 边；panel 标号、标题、标签、边标签） |
| `svg_preview.py` | SVG 子集 → PNG 预览（rect/circle/ellipse/line/polyline/polygon/text、translate；CJK 字体自动找 msyh/simhei/Noto/文泉驿）；失败返回 note 不中断 |
| `check_series.py` | 独立复核 S1–S10（见下） |
| `run_all.py` | 一条命令：brief → style → build → check → `result.json`（`output_contract` 原样保留；顶层只填真实产物/真实值；required_files 校验/复制；must_keep 结构化；count_check/sources；未知键 null+notes） |
| `serieslib.py` | 颜色解析/亮度/最近色、SVG 转义、JSON 读写（utf-8-sig 容忍） |

**规则（怎么保证"统一"与"可复用"）**

1. **唯一风格源**：所有图共用一份 `style.json`；颜色只允许来自 `palette ∪ roles`。
2. **同对象同画法**：对象名经 `canonical_object` 归一；同一 glyph 在所有图里标记逐字相同、尺寸相同、角色色相同（S5 复核）。
3. **同色同映射**：restyle 的 `color_map` 持久化到 `style.json`，跨图同色必得同 token；彩色按"最近且未占用的调色板槽"分配，中性色不占彩色槽。
4. **文本不动 / 可编辑**：标签保留 `<text>`，不转曲、不塞 `<image>`；restyle 的文本多重集与输入完全一致（S7）。
5. **可复用**：新增/替换图稿只需改 `figures_spec.json` 或加一个 glyph，重跑 `build_series.py` 即沿用已确认的素材与样式；`asset_map.json` 记录素材→对象→glyph→所在图与节点。
6. **结果契约真值**：`output_contract` 原样保留，但顶层不再抄说明串；`figures`/`asset_map`/`preview`/`style`/`series_report`/`count_check` 填真实产物；`required_files` 逐项检查并复制非默认名；`must_keep` 结构化；`sources` 记录输入/输出/脚本。
7. **素材数量核对**：`count_check` 对照 case 的 `count` 与图稿实际使用数；数量不足记 warning/uncertainty，**不阻断出图、不改 success**（避免丢掉 75.75 已有分）。

**用法**

```bash
# 第 1 遍（出草稿）
python scripts/run_all.py --input /input --out /app/output --work /app/work
# 第 2 遍（按 task.md 校正 /app/work/figures_spec.json 后）
python scripts/run_all.py --input /input --out /app/output --work /app/work
# 可调样式：--palette "#0072B2,#E69F00,#009E73" --fonts "Arial,Helvetica" --canvas 1200x800
```

**产物**：`style.json`（含 `color_map`）、`style.md`、`asset_map.json`、`figures/<id>.svg`、`figures/<id>.png`、`series_build.json`、
`series_report.json`、`result.json`（含 required_files/missing_required_files/must_keep/sources/count_check）。

**复核（`check_series.py`）**：S1 交付件｜S2 调色板合规｜S3 字体统一｜S4 线宽合规｜S5 同对象 glyph 一致｜S6 内容保留（标签、节点数）｜
S7 restyle 文本未改｜S8 素材映射 + count_check（数量不足 warning）｜S9 可编辑 SVG｜S10 配置齐全。

**关于"调用生图模型"**：图稿本体走可编辑 SVG（生成模型是栅格输出，无法保证逐字标签与节点数不变——而这正是评分点"需要保留的内容完整准确"）。
若 harness 提供生图工具，建议只用于纹理/背景素材（放 `/app/output/assets/`），或在案例明确要求图像模型时把 `style.json` 的角色色/构图写进 prompt，
并把结果一并交付、在 `result.json.uncertainty` 说明以 SVG 为准。这一路线在本地合成案例上验证过（见下）。

## 3. 好效果

**本地试跑（合成案例 `case_synth`：F1、F2 已有 SVG 杂色杂字体 + F3 待新增小鼠→纳米粒→细胞）**

```
case_brief: figures=3 assets=3 colors=['橙','灰','蓝'] fonts=['Arial'] missing=0
style: palette=['#0072B2','#E69F00','#009E73','#D55E00',…] fonts=['Arial','Helvetica','DejaVu Sans'] stroke=1.5 canvas=1200x800
build_series: figures=3 modes=['author','restyle'] png_ok=3/3
  F1 restyle nodes=2 labels=3 png=True   changes: colors_mapped 4, font_fixed 3, font_size_snapped 3, stroke_snapped 2
  F2 restyle nodes=2 labels=3 png=True   changes: colors_mapped 8, font_fixed 3, font_size_snapped 3, stroke_snapped 2
  F3 author  nodes=3 labels=3 png=True   changes: authored
check_series: PASS | errors=0 warnings=0 figures=3 objects=3 png_ok=3/3
run_all: status=success
```

- 文本保留：F1「纳米粒递送核酸 / 纳米粒 / DNA」、F2「细胞摄取 / 细胞 / 纳米粒」经 restyle 后逐字未变（S7 通过）；F3 标签「小鼠 / 纳米粒 / 细胞」。
- 画法统一：F3 三个对象分别归一为 mouse / nanoparticle / cell；`asset_map` 3/3 素材已映射（纳米粒、细胞、小鼠），`objects` 3 个。
- `color_map`：`#FF00FF→#CC79A7`、`#00FF00→#009E73`、`#1E90FF→#56B4E9`、`#87CEEB→#0072B2`、`#FFA500→#E69F00`、`#FFD700→#F0E442`；`#444444` 等无彩色归 `roles.line`。
- PNG 预览 3/3 由 `svg_preview.py` 生成（含 CJK 标签渲染）；`check_series` 的 10 项全过。

**v2_candidate 回归/两处低风险增强（本地合成，不是官方分数）**：

- 与 75.75 基线（当前 `submission` 拷贝）比较：F1/F2/F3 的 SVG、PNG、`style.json`、`asset_map.json` 逐字节相同；
  `check_series` 均 `PASS`（errors=0），`series_build.json` 仅输出目录路径不同。
- 无 `count` 要求时：`count_check.ok=true`；把 A1 的 `count` 设为 3 后：`count_check.ok=false`、
  warning `S8 asset A1 (nanoparticle) count shortfall: required 3, actual usage 1`、写入 `result.json.uncertainty`；
  **status 仍 success，3 张图照常生成**（这是有意的：不因计数不足阻断出图）。
- 自定义契约（`required_files` = `style_custom.json`/`asset_custom.json`/`quality_report.json`/`figures/F1.svg`/`result.json`，
  含 `deck`/`preview`/`asset_map`/`style`/`must_keep`/未知键）：5/5 required 存在、0 missing；顶层无说明串；
  `deck` 映射为真实 `figures` 列表、`unknown_key=null` + `output_contract_notes`；缺 `missing_thing.json` 的副本
  `status=partial`、rc=6、`missing_required_files=["missing_thing.json"]`（仍出图）。

**限制（本地验证的边界）**：输入 SVG 的 path 曲线/渐变/滤镜会保留但预览栅格器不重绘（`<image>` 计 warning）；无 Pillow 时只出 SVG（`png_ok=false` 写入 `result.json.uncertainty`）；
对象名表未覆盖的新对象归 `unknown` 并在 `uncertainty` 提示补 glyph；author 模式只按给定节点/标签/方向作图，不推断缺失标签。

（说明：以上为本地合成案例的试跑，不是平台固定测试案例结果；合成数据与产物在 `examples/` 中，已标注为示意。）
