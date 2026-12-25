# 论文转学术 PPT（证据锚定版）· 提交说明

包内文件（全部为 UTF-8 文本）: `SKILL.md`、`SUBMISSION.md`、`scripts/`（12 个脚本）、`assets/`（schema、预算、方法说明）、`examples/`（示例大纲、示例 case/result 等）。

---

## 1. 好任务

**真实问题**：把一篇论文变成组会/会议用的学术 PPT，最难的不是"生成幻灯片"，而是一次**结构重写**——
论文按段落连续叙述，幻灯片按"一页一个主张"离散表达；主张背后要挂着论文的某张图、某个数、某句话。
现在常见的失败产物都能对上真实科研场景里的坑：

- 把摘要和正文按顺序切块贴进页面 → 主线丢失，讲到第 3 页已经不知道贡献是什么；
- 数字在搬运中被改写（23% → 26%）、图号张冠李戴（引用不存在的 Fig. 30）；
- 讲稿备注缺失，或者只是把页面文字复述一遍；
- 长句塞进文本框溢出、模板配色/母版被覆盖、换台机器打开字体崩了。

**为什么值得做**：论文转汇报是每个研究生每周都在做的事；而"可核验"正是 AI 产物能不能进真实科研流程的分水岭——
用户要能指着某一页说"这条结论出自论文第 7 页，原句在这里"。这道题把"可核验"做成可机器检查的约束，正好卡在痛点上。

## 2. 好作品

**是什么**：一个可被 Agent 加载的 Skill（`SKILL.md` 给人/Agent 看流程与硬规则），配 12 个标准库脚本与 1 个 schema：
把 **论文 PDF + 模板/起始稿 + 受众/时长/页数约束** 变成 **可编辑 pptx + 讲稿备注 + 页级证据映射 + result.json**。

**怎么用（两段式；默认手写大纲优先）**：

```bash
SKILL=/skills/weekly-skill
python3 "$SKILL/scripts/run.py"          # 1) 写安全骨架 + 抽 paper ground；没有 outline 会提示 OUTLINE_REQUIRED
# 读 /app/work/ground/paper_text.md + anchors.md，按 SKILL Step 2/3 写 /app/work/outline.json
python3 "$SKILL/scripts/run.py"          # 2) 复用 outline → lint → 建稿 → 自检/版式/继承/渲染 → result.json
```

- 第 2 段**不会重新抽取/覆盖** `work/outline.json`；只有显式 `--fresh` 才重建 ground 并重建默认 outline（自动草稿；显式 `--outline` 仍保留）。自动草稿只是脚手架，不能直接交。
- **手写页级大纲**（claim + 逐字 evidence + notes + 图表引用）是 v1 拿到 74.33 的核心，保留为主路径。
- `case.json` 只读；不靠改 case.json 传参数，路径用 `--template`/`--deck`/`--pdf`。
- 一条命令也能在外部渲染器场景下接管：`adopt_preview.py → render_check.py → finalize_result.py`（不重跑建稿；参数与路径见 SKILL 第 6 节）。

**关键设计（证据闸门 + 工程防线）**

| 环节 | 做法 |
|---|---|
| E1 引文逐字 | 每条 `quote` 必须是该 `page` 页文本的逐字子串（归一化空白/引号/连字符后比较） |
| E2 数字可追溯 | 页面每个数字 token 必须能在论文全文里搜到 |
| E3 图号存在 | 正文提到的 Fig./Table 编号必须在题注清单里 |
| E5 备注不复述 | notes 与页面文字的 3-gram 重合率 ≤ 0.35（可调） |
| E6/E7 | 密度预算（bullets≤5、单条≤110、正文≤380）与页数上限/主线四项 |
| 建稿 | 按模板版式选 TITLE/TITLE+BODY/PICTURE/TABLE；模板示例页默认清空后重建；图片等比放入占位符；表格原生可编辑 |
| 真实渲染 | `build_deck` 找 `soffice/libreoffice/lowriter/unoconv` 导出 PDF/PNG；无后端如实 `partial`；`render_check` 核对页数/标题/字体/图片 |
| 版式与继承 | `layout_audit` 查 L1–L8；`template_inheritance` 对母版/版式/主题逐字节 sha256 证明 |
| 结果契约 | `case_id` 认 `id`；`output_contract` 原样保留，顶层只填真实路径/列表/`null`，非默认 pptx/pdf 名复制真实产物；`must_keep` 结构化；开跑先写安全骨架 `result.json` |
| lint 失败 | 仍产可打开 partial `slides.pptx`，错误进 `selfcheck`/`status_reasons`；不丢整册 |
| 论文事实源 | `paper_ground` 无 `pdftotext` 时回退 `pypdf`；数字/图号/引文/来源页对应；备注写讲法不复读 |

**输入输出**：`/input/case.json` + `task.md` + 论文（可带模板/起始稿）→ `/app/output/` 下 `slides.pptx`、
`preview/*.pdf|png`、`slides_evidence_map.json/.csv`、`layout_report.json`、`render_check.json`、
`template_inheritance.json`、`template_report.json`、`result.json`。
**适用**：论文或研究材料转学术汇报、按模板套版、以起始稿为母版基底重建。
**限制**：题注识别是启发式；纯扫描页需人工 OCR；预算为字符级启发式，是否真的溢出以 PDF/PNG 预览为准；
图/表页只搬用论文原图/原生表，不重绘、不取数；`pypdf` 回退不保留版面，引用页码需人工核对。

## 3. 好效果

### 3.1 v1 历史本地对照（保留作设计动机，不是本次新包的官方对照）

同一篇论文 ControlNet, arXiv:2302.05543；同一套脚本口径；**本地构造的代理基线**：

| 指标 | 基线 A：段落搬运 | v1 Skill B |
|---|---|---|
| 页数 | 2 | 12（含封面/问题/方法/图/结果/边界/总结） |
| 有页级 claim | 0/2 | 12/12 |
| 证据锚（page+逐字引文） | 0 | 12 条，12/12 逐字回查通过 |
| 讲稿备注 | 0 | 12/12 |
| 数字可追溯 | 5/5 | 40/40 |
| 单页正文密度（上限 380 单位） | 最高 577（超预算） | 最高 154 |
| 备注-页面 3-gram 重合（阈值 0.35） | — | 最高 0.256 |

v1 本地跑过：`outline_lint: PASS | slides=12 evidence_covered=11 quotes=12/12 numbers=40/40`；
`check_deck: PASS | slides=12 notes=12 numbers=45/45`。本轮升级没有删掉这套页级大纲/证据/备注结构。

### 3.2 12-25 升级后合成案例实测（本轮真实跑过）

合成论文（6 页，`pypdf` 回退抽文本）+ 16:9 模板 + 8 页手写/草稿大纲：

- `paper_ground`: pages=6 captions=2 figure=1 table=1 sections=6；`pdftotext` 不在时自动 pypdf 回退；
- `outline_lint: PASS | slides=8 evidence_covered=6 quotes=7/7 numbers=6/6`；
- `build_deck`: 8 页；`check_deck: PASS | slides=8 notes=8 numbers=6/6`；
- `layout_audit: issues=0 severe=0`；`template_inheritance: PASS`（25 个部件 0 缺失 0 改动，新增 3 个 notesMaster/theme）；
- 本机无 Office：`status=partial`、`render.unavailable_reason="office_backend_not_found"`；测试替身只验证代码路径，**不是真实渲染证据**；
- 大纲保留：手改默认 outline 的 claim → 原命令重跑 `marker_survived=True`；`--fresh` 才重建；
- 契约：`id=abc-123` + 全说明串契约 + 自定义 `renamed_deck.pptx` → `case_id=abc-123`、`deck="renamed_deck.pptx"`、无渲染时 `preview=null`、`missing_required_files` 如实列缺失 PDF、`must_keep` 结构化、未知键 `null` 进 `output_contract_notes`；顶层无说明文案；
- 强制 lint FAIL：仍产出 8 页可打开 `slides.pptx`，`status=partial`、`selfcheck.outline_lint=FAIL`，`run.py` 正常退出；
- 骨架：运行 0.4s 后强制停止，`result.json` 已存在（`status=partial`、`stage=started`、`case_id` 正确）；
- 外部渲染接管：`adopt_preview → render_check → finalize_result` 三行跑通；参数与路径在脚本 argparse 中真实存在；不重跑建稿。

**说明**：示例大纲与示例 result 仅作接口说明，不代表任何正式案例的结果；本机没有真实 Office，
评测环境有 `soffice` 时会走真实导出，若只有外部 Office 渲染工具则按 SKILL 第 6 节三行接管。
