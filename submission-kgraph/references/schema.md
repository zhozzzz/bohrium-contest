# 图谱 Schema（graph_validate.py 的判定依据）

## 节点类型（受控枚举）

researcher / method / material / task / dataset / metric / conclusion / concept / tool / institution

规则：
- 实体必须真实出现在其 source_doc 文本中（name 或任一 alias 命中，规范化后）——防止模型凭常识补全；
- 同一实体的别名/缩写/全称放入 aliases；大小写与连字符差异不构成新节点；
- 同名不同对象（如两个 "Zhang"）：保留两个节点，用 institution 或论文范围区分，标 disambiguation_note。

## 边（关系）

- predicate 必须在 `relations.csv` 受控词表内；
- direction：subject → object 必须与原文一致（A outperforms B 不得反向）；
- qualifier：条件/数据集/基线/预算；indirect 边必须给推断依据（confidence_basis）；
- evidence_quote：逐字原文片段，scripts 会回查 source_doc 全文，非逐字即违例。

## 证据强度

direct = 原文明说；indirect = 图表数据/多处拼合（confidence ≤ medium）。
共现（两实体出现在同一句但无语义关系）**不建边**。

## 冲突处置

同 (subject, predicate) 在不同文档中 object 不同 → 双边保留 + conflict 标记 + 不裁决，写入冲突清单。

## 增量更新

- 既有节点 id 永不改变；新节点冲突自动重编；
- 对齐依据 = 规范化名归一（name/alias），全部合并写入 merge 记录；
- 见 incremental.py。
