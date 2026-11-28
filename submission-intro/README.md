# 使用说明：intro-related-work-writer

## 这个 Skill 做什么

把论文材料与文献库变成四段齐全（研究背景/相关工作/研究空白/贡献）、**论断有据可查**的引言与相关工作章节。核心机制是**论断-引用绑定**：成稿每条论断句带 `[[C:bibkey]]` 文献锚、`[[A:作者判断]]` 显式声明或 `[[S:fig3;tab2]]` 本文内部证据，之后由脚本机器核验——引用是否真实存在、元数据是否完整、空白是否有已引证据、贡献是否有本文图表对应。

## 与基础 Agent 的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 背景 | "近年来受到广泛关注…"空转铺垫 | 空转句式库逐条检测 + 改写方向建议 |
| 相关工作 | 按时间罗列摘要 | 强制按技术路线分组，固定四维度比较（问题设定/方法路线/数据评价/局限） |
| 空白 | "然而，现有工作没有…"张口就来 | 三段式推导：已引证据 → 缺口 → 本文回应，每行可回查 |
| 贡献 |  bullet 罗列、夸大范围 | 每条贡献必须带第 x 节/Fig. n/Table m 指针，脚本比对本文图表清单 |
| 核验 | "已完成" | 论断-引用绑定矩阵 + 元数据 + 近三年覆盖 + 未引条目，全带证据 |

## 调用步骤

```bash
# 0. 盘点（零模型请求）
python3 scripts/inventory.py /input/case.json --out work/inventory.json
# 1. 分组（1-2 次模型请求）→ work/related_groups.md
# 2. 四段成稿（模型请求，锚点语法见 SKILL.md 阶段 2）→ output/intro_related_work.md
# 3. 审校（零模型请求）
python3 scripts/claim_bind.py output/intro_related_work.md --bib work/inventory.json --out work/claims.json
python3 scripts/audit.py output/intro_related_work.md --bib work/inventory.json --claims work/claims.json --out work/audit.json
python3 scripts/contribution_check.py output/intro_related_work.md --inv work/inventory.json --out work/contribution_check.json
# 4. 按 needs_human 修订 → 重跑 3 → 交付 result.json
```

## 依赖

- Python 3.9+，无第三方依赖。
- 模型请求仅阶段 1/2/4 使用；预算分配见 SKILL.md。

## 输入要求

- case.json 中可定位：底稿（md/tex/txt，pdf 需先抽取）、文献库（.bib 或编号列表）、目标期刊/语言（可选）。
- 文献库为空时相关工作只能基于材料内提及的工作，脚本会标注 coverage 限制。

## 输出契约

- `intro_related_work.md`（含锚点）、`related_groups.md`、`gap_derivation.md`；
- `claims.json`、`audit.json`、`contribution_check.json`；
- `result.json`：case_id、status、uncertainty、sources、change_records。

## 失败处理

- 材料缺失 → `blocked`；文献库缺失 → 降级 partial；
- 图表清单为空（PDF 未解析）时贡献指针存在即通过，标注人工复核；
- 任何字段缺失不编造，写入 needs_human/uncertainty。

## 维护信息

版本 1.0（2026-11-25），为玻尔高校挑战赛北化分站赛第一期「引言与相关工作写作」题开发。分组维度与锚点语法见 `references/` 与 `templates/`。
