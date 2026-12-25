# 版面体检示例（`layout_audit.py`，示意输出）

## 模板体检（`pptx_probe.py`，示例模板为 python-pptx 默认模板改 16:9）

- 尺寸 13.33 × 7.50 in，母版 1 个，版式 11 个
- 关键版式：`Title Slide`（CENTER_TITLE, SUBTITLE）、`Title and Content`（TITLE, OBJECT）、
  `Section Header`（TITLE, BODY）、`Picture with Caption`（TITLE, PICTURE, BODY）、`Title Only`（TITLE）

## 正常产物（v3 合成迁移案例，8 页）

```
layout_audit: slides=8 issues=0 by_code={} severe=0
layouts_used={"Title Slide":1,"Title and Content":5,"Section Header":1,"Picture with Caption":1}
```

→ 版式全部来自目标模板（L8 为空）；无越界（L1）、无图片变形（L2）、无占位符残留（L4）；
字号阶梯（L5）、页脚一致性（L6）均无告警。起始稿的 layout 名在目标模板存在且占位符够用时被沿用
（Section Header 不再退化成 Title Slide）。

## 反面样例（故意注入 3 个缺陷，确认检查器真能抓到）

```
layout_audit: slides=13 issues=3 by_code={'L1': 1, 'L4': 1, 'L2': 1} severe=3
  - slide 13 L1: TextBox 1 out of bounds (12.50,6.50,3.00,1.20 in)
  - slide 13 L4: TextBox 1 leftover placeholder hint 'click to add'
  - slide 13 L2: Picture 2 aspect shown 5.000 vs native 0.773 (distort 547%)
```

→ 越界文本框、残留 "Click to add" 文本、被拉伸成 5:1 的图（原始 0.773）都被识别，退出码 5。
