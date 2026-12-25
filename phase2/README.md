# 第二期参赛作品（科研绘图与学术 PPT · Skill 作者赛）

北京化工大学 · 赵照　｜　平台：玻尔科学空间（play.bohrium.com）北化分站

本目录收录第二期提交的 7 个 Skill 作品，每个子目录对应一道赛题，内容是该题提交包的完整原件（`SKILL.md`、`SUBMISSION.md`、`scripts/`、`assets/`、`examples/`，部分含 `reference.md`）。

| 目录 | 赛题 | 作品 |
|---|---|---|
| [ppt-c7b80f0d](ppt-c7b80f0d/) | 论文转学术 PPT：组织页面，也保留证据映射 | `SKILL.md` + 页级大纲/证据锚/建稿/自检脚本 |
| [ppt-6ad93034](ppt-6ad93034/) | 学术 PPT 生成与编辑 | 证据锚定大纲 + 受约束页级编辑（`edits.json` → `slides_v2.pptx` + `edit_log.json` + `diff.md`） |
| [ppt-710fbc72](ppt-710fbc72/) | 学术 PPT 模板与格式适配 | 模板母版/版式忠实套用 + 版式体检 `layout_audit`（L1–L8） |
| [challenge-9562cc8d](challenge-9562cc8d/) | 科研数据可视化：给出结果，也保留计算依据 | 数据画像 → 图型选择 → 出图 → `figure_check`（F1–F9） |
| [challenge-c0e1e220](challenge-c0e1e220/) | 统计分析与结果解读 | 假设检查先行 → 检验/效应量/CI/Holm → `stat_check`（C1–C8） |
| [challenge-a0e888fa](challenge-a0e888fa/) | 科研数据清洗与处理 | 规则外置 `rules.json` + 逐格 before/after/action/reason + `verify_clean`（V1–V10） |
| [challenge-c6011c12](challenge-c6011c12/) | 科研绘图·系列图的素材与风格统一 | 唯一风格源 `style.json` + 18 个 glyph 画法库 + restyle/author 双模式 + `check_series`（S1–S10） |
| [challenge-c429b75d](challenge-c429b75d/) | S05 曲线图片的数据恢复与可编辑重绘 | `digitize.py`：坐标框/刻度检测 → 像素↔数值标定（线性/对数）→ 按颜色分系列（折线跟踪 / 竖棒落基线）→ `data.csv` + 可编辑 `figure.svg` + `verify_output`（V1–V10） |
| [challenge-cf1995b5](challenge-cf1995b5/) | 实验方案生成与优化 | `run.py`：读 case（时间/预算/价目/排期/参数允许域/候选方案）→ 候选排序（先可行，再比预算与关键路径）或 `/app/work/plan.json` → `check_plan` V1–V12（六类要素+关键路径+预算+参数域）→ `plan.md` + `result.json` |
| [agent-6aefb2fd](agent-6aefb2fd/) | 多步骤数据分析 Agent：给出结果，也保留计算依据 | `data-analysis-flow`：`run_analysis.py` 一条命令五段（导入→画像→R1–R6 清洗留痕→描述/相关/分组检验/OLS→纯 SVG 图表）+ `report.md` 数字与 `stats.json` 同源 + `result.json` 合并 `output_contract` + `check_output.py` 自查 |
| [agent-f8fb8bda](agent-f8fb8bda/) | 深度研究 Agent：综合证据，也说明边界 | `deep-research-evidence`：子问题拆解（带依赖）→ IDF 加权检索 + 可复跑检索日志 → 逐字引文证据矩阵（`check_evidence.py` 回链 1.000）→ 覆盖矩阵/冲突比较表/由缺口推出的研究空白 → 每条结论挂证据 id |
G04 文字修正与中英双语排版 | `figure-text-bilingual-layout`：run_g04.py 一条命令（语言/标签/对照表解析→换行+字号阶梯拟合→SVG 文字层替换/叠加 + Pillow 可选合成→label_check.json→result.json）+ check_output 硬检查（逐字一致/语言版本/无重叠/非目标文字未改）

## 怎么用

每个作品的 `SKILL.md` 是一页快速开始：多数给出一条零参数命令（`python scripts/run.py` 或 `scripts/run_all.py`），自动找 `/input` 下的输入、产出写到 `/app/output`，并写 `result.json`（`case_id` / `status` / `artifacts` / `selfcheck` / `uncertainty` / `change_log`）。
`SUBMISSION.md` 说明设计动机、核心约束与本地试跑结果（试跑用的是公开论文/合成数据，已逐处标注）。

## 依赖

全部为纯 Python 3 标准库；仅 PPT 三题建稿需要 `python-pptx`（缺失时脚本降级并在 `result.json` 标 `partial`），数据三题出图需要 `matplotlib`，其余无第三方依赖。

## 第一期

第一期 10 个作品（阅读/写作类）在本仓库根目录的 `submission-*` 目录，见根 [README](../README.md)。
