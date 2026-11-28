# 最小调用示例（示意输出，非正式案例结果）

**输入**：稿件 `draft.md`（一段中式英语摘要）+ task.md 要求按期刊论文语域润色。

**调用**：

```bash
python3 scripts/protect_and_segment.py draft.md --out work/units.json --terms-out work/term_table.json
# Agent 按 references/style_guide.md 逐句改写，写 work/edits.json
python3 scripts/conservation_check.py work/edits.json --out work/conservation.json --terms work/term_table.json
# 还原占位符，生成 polished.txt / change_log.md / result.json
```

**示意输出（change_log 片段，内容为虚构示例）**：

```json
{
  "case_id": "demo-polish-001",
  "status": "completed",
  "change_log": [
    {"unit_id": "p1u1", "paragraph": "p1",
     "original": "Along with the rapid development of artificial intelligence, the deep learning method get widely application in image generation tasks.",
     "revised": "With the rapid development of artificial intelligence, deep learning methods have been widely applied to image generation tasks.",
     "type": "chinglish",
     "reason": "删除冗余介词短语 along with → with；主谓一致 get → have been applied；语域正式化。"},
    {"unit_id": "p1u2", "paragraph": "p1",
     "original": "Our model achieved 3.5 mm accuracy and results might improve further.",
     "revised": "Our model achieved an accuracy of ⟦P0⟧ and the results may improve further.",
     "type": "grammar",
     "reason": "accuracy 前补冠词 an；数字单位被占位符锁定未动；might→may 同为强度 3，映射等价。"}
  ],
  "conservation_report": {"passed": true, "reverted_count": 0}
}
```

**说明**：以上均为格式演示；真实运行时每个 revised 都必须通过 conservation_check.py 的占位符/数值/限定词/术语四项守恒校验。
