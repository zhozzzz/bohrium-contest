# 最小调用示例（示意输出，非正式案例结果）

**输入**：任意论文 PDF，例如 `paper.pdf`；case.json 指定 `case_id: "demo-001"`。

**调用**：

```bash
python3 scripts/extract_pdf.py paper.pdf --out work/pages.json
python3 scripts/segment_sections.py work/pages.json --out work/sections.json
# Agent 阅读 sections.json 后填写 notes.json（字段见 references/field_dictionary.md）
python3 scripts/verify_anchors.py work/notes.json work/pages.json --out work/notes_review.json
```

**示意输出（notes.json 片段，内容为虚构示例）**：

```json
{
  "case_id": "demo-001",
  "status": "completed",
  "paper_card": {
    "research_question": {
      "text": "作者研究扩散模型在少样本条件下的图像生成质量。",
      "page": 1,
      "section": "1. Introduction",
      "paragraph": 2,
      "quote": "we study text-to-image generation under limited"
    },
    "key_findings": [
      {
        "text": "在 10-shot 设置下 FID 从 12.4 降至 8.7。",
        "page": 5,
        "section": "4. Experiments",
        "paragraph": 3,
        "quote": "FID improves from 12.4 to 8.7 in the 10-shot"
      }
    ]
  },
  "review": {"anchor_check": {"verified": 14, "anchor_page_mismatch": 0, "anchor_unverified": 0, "missing_quote": 0}}
}
```

**说明**：以上 quote 与数值均为演示格式编造，真实运行时每个 quote 必须逐字摘自提取文本并通过 verify_anchors.py 校验。
