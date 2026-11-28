# 最小调用示例（示意输出，非正式案例结果）

**输入**：`refs.bib`（含 4 条，其中 2 条是同一预印本的重复导出）+ `draft.tex`（`\cite{}` 引用，顺序乱）。

**调用**：

```bash
python3 scripts/parse_bibliography.py refs.bib --out work/entries.json
python3 scripts/dedupe_and_sync.py work/entries.json draft.tex --out work/synced.json
# Agent 做论断—文献匹配核验，写 work/match_report.json（1 次模型请求）
python3 scripts/render_formats.py work/synced.json --style gb7714 --out output/references_formatted.txt
```

**示意输出（synced.json 片段，内容为虚构示例）**：

```json
{
  "case_id": "demo-cite-001",
  "status": "completed",
  "citation_style": "cite_key",
  "report": {
    "merged": [{"kept": "zhang2023control", "aliases": ["zhang2023arxiv"],
                "reasons": ["zhang2023arxiv: arxiv_equal"]}],
    "unresolved_markers": [],
    "uncited_entries": ["unused_ref"],
    "doi_invalid": []
  },
  "citation_report": {"match_report": [
    {"marker": "\\cite{zhang2023control}", "entry_key": "zhang2023control",
     "verdict": "supported", "evidence": "条目 title 与引用句主张一致（方法名与任务匹配）"}
  ]}
}
```

**说明**：以上为格式演示；真实运行时 merge_reason 必须来自实际判据，match_report 中 insufficient 必须如实标注元数据不足，禁止编造核验结论。
