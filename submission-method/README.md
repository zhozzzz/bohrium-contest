# 使用说明：method-experiment-writer

## 这个 Skill 做什么

把论文材料（底稿）与实验材料（代码/配置/日志/数据说明）变成方法+实验章节：事实库抽取（参数/环境/种子/数据集/指标/命令，全部带来源）→ 正文数值与事实库对齐 → 抓出"为段落顺畅而补出的数值" → 生成可复现性清单与作者追问清单。

## 与基础 Agent 的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 数值 | 凭印象写"batch size 32"，可能编错 | 每个数值必须带来源标注（文件：行号 / 作者确认），无来源即报 |
| 步骤 | 多步压成一句"我们训练模型" | 步骤序列化：输入/操作/输出/判断条件逐步成句 |
| 复现 | "代码将开源" | 8 项复现清单逐项 present/missing，缺项给动作 |
| 缺口 | 静默跳过 | unsupported/missing/追问清单三通道，全部显式 |
| 限制 | "存在一定局限" | 强制具体失效场景 |

## 调用步骤

```bash
# 0. 事实库（零模型请求）
python3 scripts/collect_facts.py <材料目录> --out work/facts.json
# 1-2. 章节规划与成稿（模型请求；数值来源标注语法见 SKILL.md 阶段 2）
# 3. 对齐与审校（零模型请求）
python3 scripts/align_draft.py output/method_experiment.md work/facts.json --out work/align.json
python3 scripts/repro_checklist.py work/facts.json work/align.json --out work/checklist.json
# 4. 按 needs_human 修订 → 重跑 3 → 交付
```

## 依赖

- Python 3.9+，无第三方依赖。
- 模型请求仅阶段 1/2/4 使用。

## 输入要求

- 材料目录（或 case.json 所在目录）下可含：`.py/.sh/.ipynb`、`.yaml/.yml/.json/.toml/.ini/.cfg`、`.log/.out/.txt`。
- 只有底稿没有实验材料时事实库为空，所有数值只能标"作者确认"，脚本如实降级。

## 输出契约

- `method_experiment.md`、`parameter_table.md`、`repro_checklist.md`、`questions_for_author.md`；
- `align.json`、`checklist.json`、`result.json`。

## 失败处理

- 材料目录为空 → blocked/partial + 说明；
- 抽取不到种子/环境等 → checklist 标 missing 并给动作；
- 正文数值与材料冲突 → 以材料为准或列双方值进追问清单，不擅自取舍。

## 维护信息

版本 1.0（2026-11-25），为玻尔高校挑战赛北化分站赛第一期「方法与实验章节写作」题开发。清单模板见 `references/checklist_items.md`，章节规划见 `templates/section_plan.md`。
