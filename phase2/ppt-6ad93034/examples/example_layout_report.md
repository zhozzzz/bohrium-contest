# 版面体检示例（`layout_audit.py`，示意输出）

> 合成“生成 + 编辑”案例：初版 8 页 → 编辑后最终 7 页。

## 模板体检（`pptx_probe.py`，示例模板为 python-pptx 默认模板改 16:9）

- 尺寸 13.33 × 7.50 in，母版 1 个，版式 11 个
- 关键版式：`Title Slide`（CENTER_TITLE, SUBTITLE）、`Title and Content`（TITLE, OBJECT）、
  `Section Header`（TITLE, BODY）、`Picture with Caption`（TITLE, PICTURE, BODY）、`Title Only`（TITLE）

## 正常产物（编辑后的最终 deck，7 页）

```
layout_audit: slides=7 issues=0 by_code={} severe=0
layouts_used={"Title Slide":1,"Title and Content":6}
```

→ 版式全部来自目标模板（L8 为空）；无越界（L1）、无图片变形（L2）、无占位符残留（L4）；
字号阶梯（L5）、页脚一致性（L6）均无告警。编辑只动幻灯片内容，母版/版式/主题不变
（`template_inheritance.json`：模板 25 个部件 0 缺失 0 改动）。

## 反面样例（故意注入 3 个缺陷，确认检查器真能抓到）

```
layout_audit: slides=13 issues=3 by_code={'L1': 1, 'L4': 1, 'L2': 1} severe=3
  - slide 13 L1: TextBox 1 out of bounds (12.50,6.50,3.00,1.20 in)
  - slide 13 L4: TextBox 1 leftover placeholder hint 'click to add'
  - slide 13 L2: Picture 2 aspect shown 5.000 vs native 0.773 (distort 547%)
```

→ 越界文本框、残留 "Click to add" 文本、被拉伸成 5:1 的图（原始 0.773）都被识别，退出码 5。
