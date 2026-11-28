---
name: method-experiment-writer
description: 方法与实验章节写作：从代码/配置/日志/数据说明中抽取实验要素（参数、环境、种子、数据集、指标、运行命令，全部带来源），对齐正文数值抓"为顺畅补出"的数字，生成可复现性清单与作者追问清单。当任务涉及写方法章节、实验设置、参数表、数据集描述、对照实验、复现清单，或给出论文材料+配置/日志要求产出方法与实验章节时触发。不编造材料中不存在的数值，不做引言或相关工作。
---

# 方法与实验章节写作台（method & experiment writer）

把"论文材料 + 代码/配置/日志"变成**每步可复做、每个数值有来源、每个缺口有追问**的方法与实验章节。核心机制：**事实库驱动写作**——脚本先从材料抽出带出处的事实库，正文每个数值必须能对回事实库，对不回去的列入"疑似补写"，需要追问作者的列入缺口清单。

## 适用边界

- 适用：方法步骤整理、实验设置描述、参数表（名称/取值/单位/来源）、数据集与划分、对照实验条件、复现清单、限制条件落到具体失效场景。
- 不适用：无材料的自由写作、编造参数数值、引言/相关工作。
- 输入定位：读 `/input/case.json` 与 `/input/task.md`，定位材料目录（代码/配置/日志/底稿）。材料目录为空或只有底稿 → `partial`，事实库为空时所有数值只能标注"作者确认"。

## 阶段 0：事实库抽取（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/collect_facts.py <材料目录> --out /app/work/facts.json
```

六类要素，每条带来源 `文件:行号`：params / env / seeds / datasets / metrics / runs（命令与 checkpoint）。**只原样记录，不归一、不推断**。

## 阶段 1：章节规划（模型 1-2 次请求）

按 `templates/section_plan.md` 规划：方法（步骤序列，每步输入/操作/输出/判断条件）+ 实验设置（训练/验证/测试分开，硬件软件版本种子重复次数）+ 参数表 + 数据集与划分 + 对照实验 + 复现与限制。**每节列出该节要覆盖的事实库条目**（从 facts.json 引用 source），覆盖不到的事实就是缺口。

## 阶段 2：成稿（模型请求，主消耗）

写作纪律（违反会被阶段 3 抓住）：
- 正文每个数值/参数/数据集名后面用行内标注来源：`（config/train.yaml:12）`、`（run.log:88）`、`（作者确认）`——三选一，禁止无来源数值；
- 步骤写作格式：每步一句"输入 → 操作 → 输出/判断条件"，禁止把多步压成一句；
- 限制条件必须写具体失效场景（"在分辨率 > 1024 时 Fig.2 的控件失效"），禁止"存在一定局限"式套话；
- 训练与评测条件分开写，禁止串台。

**预算规则**：≤ 50 次成稿+修订，留 8 次复核；每次请求携带 facts.json 相关片段，不重复读文件。

## 阶段 3：对齐与审校（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/align_draft.py /app/output/method_experiment.md /app/work/facts.json --out /app/work/align.json
python3 /skills/weekly-skill/scripts/repro_checklist.py /app/work/facts.json /app/work/align.json --out /app/work/checklist.json
```

- `align_draft.py`：`aligned`（数值有来源）/ `unsupported`（正文有而材料无——疑似补写，高危）/ `missing`（材料有而正文没写——追问清单）；
- `repro_checklist.py`：8 项复现清单 present/missing。

## 阶段 4：修订与交付（模型请求）

按 needs_human 修订：unsupported 数值要么补来源标注要么删改；missing 项补写或向作者追问。修订后**重跑阶段 3**，直至无 unsupported 或逐条说明。

`/app/output/` 交付：

1. `method_experiment.md`：方法+实验章节成稿（数值带来源标注）；
2. `parameter_table.md`：参数表（名称/取值/单位/作用对象/来源）；
3. `repro_checklist.md`：复现清单（逐项 present/missing/动作）；
4. `questions_for_author.md`：缺口追问清单（missing + unsupported + checklist 缺项）；
5. `align.json` / `checklist.json` / `result.json`（case_id + output_contract + status + uncertainty + change_records）。

**预算兜底**：请求耗尽时交付当前稿，`status: "partial"`，所有未覆盖缺口写入 questions_for_author.md 与 uncertainty。

## 失败自查清单

- [ ] 正文数值 100% 有来源标注（facts 来源 / 作者确认）？
- [ ] unsupported = 0，或每条已说明？
- [ ] 六类要素齐全（步骤/设置/参数/数据/对照/复现与限制）？
- [ ] 复现清单 8 项均有结论或追问？
- [ ] 限制条件都是具体场景而非套话？
- [ ] 训练/评测条件未串台？
