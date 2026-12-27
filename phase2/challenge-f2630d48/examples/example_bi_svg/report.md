# G04 文字修正与中英双语排版 处理报告：g04-syn-bi-svg

- 语言版本要求：**bilingual**
- 源图：`C:\Users\zhaozhao\.bohrium\desktop\prod\sessions\978c53f8-8fe8-4aff-b701-12d4de3a7c03\bohrium\contest-p2-20261214\work\challenge-f2630d48\work\selftest\input\bi_svg\figure.svg`

## 逐标签核对

| 标签 | 原文字 | 修正/对照后文字 | 逐字一致 | 语言版本 | 字号 | 行数 | 框内放得下 | 备注 |
|---|---|---|---|---|---|---|---|---|
| L1 | 抗压强度 (MPa) | 抗压强度 (MPa) Compressive strength (MPa) | 是 | 是 | 13.0 | 2 | 是 |  |
| L2 | 水灰比 | 水灰比 Water–binder ratio | 是 | 是 | 16.0 | 2 | 是 |  |
| L3 | 龄期 | 龄期 Curing age | 是 | 是 | 16.0 | 2 | 是 |  |

- 逐字比较规则：NFC + 空白折叠 + 边界拼接（CJK–CJK、左括号后、右括号/标点前不加空格，其余加 1 空格；不删空格）；另记 `exact_match_compact`（去空白对照，仅用于诊断换行/空格差异）。
- 字体要求：中文字体 `Noto Sans CJK SC`，英文字体 `Arial`（写入 SVG `font-family`/`tspan`、edit_spec、生图提示词）。

## 输出文件
- `label_plan`：label_plan.json
- `updated_svg`：updated.svg
- `updated_image`：updated.svg
- `prompt`：prompt_for_image_model.md
- `label_check`：label_check.json
- `edit_spec`：edit_spec.json
- `report`：report.md
- `result_json`：result.json

## 局限
- 字宽为估算值（em 系数），实际字体渲染宽度可能与估算有 ±5–10% 差异；位图合成仅在装了 Pillow 且找到字体时进行。

