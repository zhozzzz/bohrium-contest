# 示例与本地验证（v3 返修版）

> 下面全部来自**合成材料**上的本地试跑（`test_v3/`，不随包提交），**不是官方案例、白板或平台得分**。

## 复现方式

```bash
pip install python-pptx                     # 必需；PDF 文本回退与渲染核对另装 pypdf
python3 $SKILL/scripts/run.py --input /input --out /app/output --work /app/work
```

零参数等价于 `--input /input --out /app/output --work /app/work`。有起始稿走 migrate，没有起始稿走 generate。
**改 `work/outline.json` 后原样重跑会复用它**；要从起始稿重新抽取必须显式加 `--fresh`。
有论文 PDF 的迁移案例会额外抽 `work/ground_paper/ground.json`，`outline_lint`/`check_deck` 会同时搜论文 ground。

## 本目录文件

| 文件 | 说明 |
|---|---|
| `example_outline.json` | 论文生成路线的 12 页示例大纲（claim + 逐字 evidence + notes） |
| `example_migration_outline.json` | 起始稿迁移大纲（8 页，含 `source.{deck,slide,layout}`；第 2 页另带一条 `source="paper"` 的论文逐字证据） |
| `example_migration_map.json` | `work/migration_map.json`：源页→新页、原版式、图片/表格、被删页及原因 |
| `example_result.json` | **自定义 output_contract 案例**的真实本地 `result.json`：`deck` 指向真实的 `deck.pptx`、`preview` 为 `null`、`required_files`/`missing_required_files` 如实列出；`must_keep` 是结构化核对，不再是说明文案 |
| `example_layout_report.json` / `.md` | `layout_audit.py` 输出（8 页，L1–L8，`severe=0`） |
| `example_render_check.json` | `render_check.py` 输出结构（**由测试替身渲染**，不是真实 Office 渲染证据） |
| `example_template_inheritance.json` | 模板 25 个部件逐字节对比（0 缺失 / 0 改动 / 3 个新增 notesMaster+theme） |
| `example_comparison.md` | 返修前后的本地合成案例对照 |

**说明**：本机没有真实 LibreOffice/Office 渲染后端，`example_result.json` 的 `render.unavailable_reason` 是
`office_backend_not_found`；`preview` 为 `null` 且 `preview/slides.pdf` 列入 `missing_required_files`。
评测环境有 `soffice` 时同一条命令会走真实导出；若只有外部 Office 渲染工具，按 `SKILL.md` 第 4 节的三行
`adopt_preview.py → render_check.py → finalize_result.py` 恢复，**不要重跑 `run.py`/`build_deck.py`**。
