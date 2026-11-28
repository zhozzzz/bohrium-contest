---
name: intro-related-work-writer
description: 引言与相关工作写作：研究背景脉络化、相关工作按技术路线分组比较、研究空白由已引文献缺口推导、贡献条目与本文图表逐条对齐，全文论断-引用绑定（[[C:key]] 锚点），配空转铺垫检测、引用元数据审校与覆盖报告。当任务涉及写引言、整理相关工作、补引用、核对贡献、组织文献综述段落，或给出论文材料/文献库要求产出引言与相关工作章节时触发。不处理全文翻译、不做与材料无关的泛泛综述。
---

# 引言与相关工作写作台（intro & related work writer）

把"论文材料 + 文献库"变成**四段齐全、论断有据、空白成立、贡献可查**的引言与相关工作章节。核心机制：**论断-引用绑定**——成稿中每条论断句必须带 `[[C:key]]` 文献锚、`[[A:作者判断]]` 显式声明、或 `[[S:...]]` 本文内部证据，缺一不可机器核验。

## 适用边界

- 适用：起草/改写引言与相关工作；按路线分组比较文献；推导研究空白；贡献条目对齐本文证据；补引用与核对引用元数据。
- 不适用：全文翻译、润色已有全文、无材料支撑的自由综述。
- 输入定位：读 `/input/case.json` 与 `/input/task.md`，用 `scripts/inventory.py` 盘点材料（底稿、文献库、目标期刊/语言）。材料为空 → `blocked`；文献库为空 → 相关工作只能基于材料内提到的工作，如实标注。

## 阶段 0：材料盘点（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/inventory.py /input/case.json --out /app/work/inventory.json
```

确认：底稿文字、章节/图表清单、文献库条目数与元数据缺口、目标格式。PDF-only 且无法抽取文字时，先用环境中可用抽取器；仍失败则 `partial` 并说明。

## 阶段 1：相关工作分组（模型 1-2 次请求 + 模板）

按**技术路线**分组（不按时间罗列），维度固定为：问题设定 / 方法路线 / 数据与评价 / 局限。每组输出：
组名 → 代表工作（每条：作者年 + 一句话转述 + 适用条件 + 局限，转述必须忠实原文结论）。
分组证据写入 `related_groups.md`；每组至少 1 条、每组局限合计 ≥1 条，否则该组不成立，合并或删除。

## 阶段 2：四段成稿（模型请求，主消耗）

结构固定，彼此承接（沿用 `templates/section_plan.md` 的承接句式逻辑）：

1. **研究背景**：从领域脉络 → 具体问题 → 技术约束，3-5 句；禁止"近年来受到广泛关注/随着…发展/具有重要意义"式空转铺垫（`scripts/audit.py` 会逐条抓）。
2. **相关工作**：阶段 1 的分组比较成段；同维度上比较取舍，转述与引用一一对应。
3. **研究空白**：从已引工作的共同限制/未覆盖场景/相互冲突结论推导，每行空白 = 「已引证据 → 缺口 → 本文回应」三段式，禁止无依据断言。
4. **贡献**：3-5 条，每条格式「贡献描述 → 证据：第 x 节 / Fig. n / Table m」，与本文实际章节图表一一对应。

**绑定规则（成稿语法，必须严格执行）**：
- 论断句尾加 `[[C:bibkey]]`（可多个，分号分隔）；bibkey 必须来自 inventory 的文献库键。
- 无文献支撑的表述句尾加 `[[A:作者判断]]`。
- 指向本文内部证据的句子用 `[[S:fig3;tab2;sec3.2]]`。
- 每段至少一处锚点；整段无锚点的段落禁止出现。

**预算规则**：总请求 ≤ 56（留 8 次给审校后修订）。分组 1-2 次 + 背景/相关工作 2-4 次 + 空白+贡献 2-3 次 + 修订 3-6 次；每次请求把 inventory 中相关文献元数据与分组结果一并携带，避免反复读取。

## 阶段 3：机器审校（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/claim_bind.py /app/output/intro_related_work.md --bib /app/work/inventory.json --out /app/work/claims.json
python3 /skills/weekly-skill/scripts/audit.py /app/output/intro_related_work.md --bib /app/work/inventory.json --claims /app/work/claims.json --out /app/work/audit.json
python3 /skills/weekly-skill/scripts/contribution_check.py /app/output/intro_related_work.md --inv /app/work/inventory.json --out /app/work/contribution_check.json
```

- `claim_bind.py`：每条论断的锚点解析、文献键存在性、未绑定论断、从未被引的文献条目；
- `audit.py`：空转铺垫句式、无来源量化词、引用元数据完整性、近三年覆盖、四段齐全；
- `contribution_check.py`：每条贡献的节/图/表指针在本文中真实存在。

## 阶段 4：修订与交付（模型请求）

按审校 needs_human 逐条修订（优先：unbound_claim → metadata → coverage → hollow_opener），修订后**重跑阶段 3 全部脚本**，直至无高危项或说明无法修复的原因。

`/app/output/` 交付：

1. `intro_related_work.md`：四段成稿（保留 `[[C:]]/[[A:]]/[[S:]]` 锚点——它们是来源映射，最终排版可去掉但审计依赖它们）；
2. `related_groups.md`：分组比较表（问题设定/方法路线/数据与评价/局限 × 各组）；
3. `gap_derivation.md`：研究空白推导表（已引证据 → 缺口 → 本文回应）；
4. `claims.json` / `audit.json` / `contribution_check.json`：论断-引用绑定矩阵与审校报告；
5. `result.json`：`case_id` + output_contract 全部字段 + status + uncertainty + sources + change_records（每轮修订记一条）。

**预算兜底**：请求耗尽时交付当前稿，`status: "partial"`，未修订的 needs_human 项全部写入 uncertainty。

## 失败自查清单

- [ ] 四段齐全且顺序正确？背景无空转铺垫（audit hollow_opener = 0）？
- [ ] 每条论断都有 C/A/S 锚点之一？引用键全部在文献库中？
- [ ] 空白推导每一行都能指回已引文献的具体限制？
- [ ] 每条贡献都有存在的节/图/表指针？
- [ ] 引用元数据无编造？近三年覆盖已检查？
- [ ] needs_human 全部处理或如实写入 uncertainty？
