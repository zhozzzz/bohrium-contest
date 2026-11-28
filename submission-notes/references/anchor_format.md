# 锚点格式（anchor format）

每条关键笔记携带一个锚点对象：

```json
{
  "page": 3,
  "section": "2.1 Dataset",
  "paragraph": 2,
  "quote": "We collected 12,847 images from three"
}
```

| 字段 | 规则 |
|---|---|
| page | PDF 物理页码，**1 起始**（与阅读器页码一致，不是印刷页码） |
| section | 章节标题原文（用 segment_sections.py 的切分结果，保持原文拼写） |
| paragraph | 该章节内段落序号，从 1 起始（按 sections.json 的 paragraphs 数组下标 +1） |
| quote | 原文**逐字**前 40 字左右，必须是提取文本的连续子串（空白归一化后） |

## 为什么用 quote 而不是只有页码

页码粒度太粗（一页可能有两栏、多个论断），评审无法快速核验"这条笔记到底对应原文哪句"。quote 提供逐字证据：

- 评审在 PDF 里搜索 quote 即可定位原文；
- verify_anchors.py 可以机器校验 quote 是否真实存在于所标注页，把"可核验性"从承诺变成检查结果。

## 机器校验

```bash
python3 scripts/verify_anchors.py /app/work/notes.json /app/work/pages.json --out /app/work/notes_review.json
```

输出每个锚点的状态：`verified`（quote 在标注页找到）/ `anchor_page_mismatch`（quote 真实存在但页码标错，应修正）/ `anchor_unverified`（quote 与原文不符，必须修正或删除该条）。`anchor_unverified` 的条目不允许进入最终 notes.json。
