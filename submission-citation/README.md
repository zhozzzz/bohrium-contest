# 使用说明：citation-guardian

## 这个 Skill 做什么

把"稿件 + 文献库"整理成：编号连续且正文—列表同步、重复条目按可解释判据合并、GB/T 7714—2015 或 APA 7 格式渲染、每条引用有论断匹配核验报告。

## 与基础 Agent 的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 去重 | 凭感觉合并，可能误并同名作者 | DOI/arXiv 强判据 + 标题/作者/年份三合一弱判据，仅标题相似只标记不合并 |
| 编号 | 改一处漏一处 | 按首次出现连锁重排，正文/列表/图表注同步，断档自动检出 |
| 核验 | 声称"已核验" | 离线只做形态校验；论断匹配逐条给 verdict，元数据不足如实标 insufficient |
| 回溯 | 无 | 合并保留 aliases 与 merge_reason，重排记录旧号→新号映射 |

## 调用步骤

```bash
# 1. 解析文献库（零模型请求）
python3 scripts/parse_bibliography.py refs.bib --out work/entries.json
# 2. 去重 + 正文同步（零模型请求）
python3 scripts/dedupe_and_sync.py work/entries.json draft.tex --out work/synced.json
# 3. 论断—文献匹配核验（1 次模型请求，可跳过 -> status partial）
# 4. 渲染（零模型请求）
python3 scripts/render_formats.py work/synced.json --style gb7714 --out output/references_formatted.txt
# 5. 生成 result.json / manuscript_synced.txt / citation_report.md
```

## 依赖

- Python 3.9+，无第三方依赖。
- 模型请求仅阶段 3 需要 1 次。

## 适用范围与限制

- 文献库：BibTeX、纯文本编号列表（GB/T 风格行）。RIS/EndNote 未内置解析（遇到时先转 BibTeX 或在阶段 0 标注 unsupported）。
- 正文标记：`\cite{key}`、`[n]`、`(Author, Year)` 三种，自动检测票数最高者；混用会标 `+mixed`。
- `numeric` 模式的编号映射：文献库为编号列表解析产物时按 `ref{n}` 键对应；文献库为 BibTeX 时回退为"条目顺序 = 原始编号 [1..N]"。越界编号如实列入 `unresolved_markers`。
- 作者名渲染同时兼容 "First Last"、"Surname, First"、"He K"（姓前缩写）三种形态；>3 作者按 GB/T 7714 取前 1 加 et al。
- 正文请勿在段内夹带编号参考文献表（`[n]` 会被整体重排）；正文与文献库分开提供。
- DOI 核验为离线形态校验；联网解析不可用时会如实声明，不伪造解析结果。
- 不改动正文科学内容，只做引用标记与文末列表。

## 失败处理

- 文献库缺失/无法解析 → `blocked` + 原因 + 建议转换格式。
- 引用标记全部无法解析 → `partial`，输出解析失败清单。
- 合并冲突（key 指向多条）→ 全部保留并标 `key_conflicts`，不擅自取舍。

## 维护信息

版本 1.0（2026-11-25），为玻尔高校挑战赛北化分站赛第一期「参考文献与引用管理」题开发。格式规则见 `references/format_spec.md`，输出契约见 `templates/result.template.json`。
