# 引用格式规范速查

## 文献类型标识（GB/T 7714—2015）

| 标识 | 类型 | 判定 |
|---|---|---|
| [J] | 期刊文章 | 默认（有 venue/journal） |
| [C] | 会议论文 | venue 含 conference/proceedings 或常见会议名 |
| [M] | 专著 | 有 publisher 无 venue |
| [D] | 学位论文 | venue/来源含 thesis/dissertation/学位论文 |
| [EB/OL] | 电子/预印本 | 有 arXiv 号且无正式 venue |

## GB/T 7714—2015 顺序编码制模板

- 期刊：`[序号] 主要责任者. 题名[J]. 刊名, 年, 卷(期): 页码. DOI: ...`
- 会议：`[序号] 作者. 题名[C]//会议名. 年: 页码.`
- 英文作者 3 人以内全列，超过 3 人列前 1 人后加 ", et al"；中文作者全列。
- 中英文混排：中文条目用全角句点习惯（实现中统一用 `. ` 分隔，保持可解析），英文条目同规则。

## APA 7 模板

- 期刊：`Author, A. A., & Author, B. B. (Year). Title of article. *Journal Name*, *vol*(issue), pp–pp. https://doi.org/...`
- 预印本：`Author. (Year). Title. arXiv:XXXX.XXXXX.`
- 7 人以上作者取前 6 + 省略 + 最后 1 人（实现中取前 1 + et al 的保守简化，条目少时全列）。

## 去重决策规则（可解释，写入 merge_reason）

| 判据 | 条件 | 动作 |
|---|---|---|
| doi_equal | DOI 完全相同（大小写不敏感） | 自动合并（强判据） |
| arxiv_equal | arXiv 号相同 | 自动合并；venue 非空者优先（正式版） |
| title_fuzzy | 标题相似度 ≥ 0.90 **且** 第一作者姓相同 **且** 年份差 ≤ 1 | 合并（弱判据，三条全满足） |
| 仅标题相似 | 相似度 ≥ 0.90 但作者或年份不满足 | **不合并**，标 possible_duplicate_of:<key> |

字段合并：逐字段取更完整值；被合并条目的 key 进入 aliases，正文引用不受影响；原始条目内容保留在 merged 记录中可回溯。

## 一致性检查清单（dedupe_and_sync.py 自动执行）

1. 每个正文引用标记都能映射到条目（`\cite{key}` / `[n]` / `(Author, Year)`）；
2. 每个条目都被引用，或在报告中列 `uncited_entries`；
3. 重排后正文编号连续、无断档（自动检查）；
4. DOI 符合 `10.NNNN/...` 形态，异常列 `doi_invalid`（离线无法联网解析 DOI 时如实标 `doi_unresolved_offline`，不编造解析结果）；
5. key 无冲突（同名 key 指向不同条目 → `key_conflicts`）。
