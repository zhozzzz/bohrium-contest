# 示例与本地试跑（v2）

> 合成/公开材料上的本地试跑（ControlNet, arXiv:2302.05543，33 页 + 16:9 示例模板），**不是官方定测案例的结果**。

## 复现

```bash
pip install python-pptx                     # 唯一外部依赖
python $SKILL/scripts/run.py --input /input --out /app/output --work /app/work
```

零参数等价于：`--input /input --out /app/output --work /app/work`，自动找 pdf / 模板 pptx / case.json。

## 本地试跑输出（`--fresh`，从 pdf + 模板从零开始）

```
outline_draft: slides=10（1 title | 2 agenda | 3 question | 4-5 method | 6 figure | 7-8 result | 9 limitation | 10 summary）
outline_lint:  PASS | slides=10 evidence_covered=8 quotes=9/9 numbers=15/15
build_deck:    slides=10（模板版式：Title Slide / Title and Content / Picture with Caption）
check_deck:    PASS | slides=10 notes=10 numbers=15/15
layout_audit:  slides=10 issues=0 by_code={} severe=0
finalize:      status=partial（无 LibreOffice 渲染）| selfcheck={'outline_lint': 'PASS', 'quotes': '9/9', 'numbers': '15/15', 'evidence_slides': '8/9', 'check_deck': 'PASS', 'notes': '10/10'}
```

## 本目录文件

| 文件 | 说明 |
|---|---|
| `example_outline.json` | 人工改写过的大纲示例（12 页，全页带逐字引文） |
| `example_layout_report.json` / `.md` | `layout_audit.py` 的版式体检输出（L1–L8；`severe=0`） |
| `example_result.json` | v2 零参数试跑的真实 `result.json`（`status=partial`，原因是本机无 LibreOffice） |

**说明**：本地无 LibreOffice，`render.pdf=null` 已在 `result.json` 如实记录；评测环境若有 office-renderer，`build_deck.py` 会自动导出 PDF/PNG 预览。
