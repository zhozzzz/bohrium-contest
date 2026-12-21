# 论文转学术 PPT（证据锚定版）· 提交说明

包内文件（全部为 UTF-8 文本）: `SKILL.md`、`SUBMISSION.md`、`scripts/`（6 个脚本）、`assets/`（schema、预算、方法说明）、`examples/`（示例大纲、示例 result、代理基线对照）。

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

**是什么**：一个可被 Agent 加载的 Skill（`SKILL.md` 给人/Agent 看流程与硬规则），配 5 个标准库脚本与 1 个
schema：把 **论文 PDF + 模板/起始稿 + 受众/时长/页数约束** 变成 **可编辑 pptx + 讲稿备注 + 页级证据映射 + result.json**。

**怎么用**（标准流程 5 条命令）：

```bash
python scripts/paper_ground.py --pdf paper.pdf --out work/ground          # 1 页码化文本/题注/章节
python scripts/outline_lint.py --outline work/outline.json --ground work/ground/ground.json --out work/selfcheck_lint.json   # 2 证据闸门
python scripts/build_deck.py --outline work/outline.json --ground work/ground/ground.json \
    --out out/slides.pptx [--template t.pptx | --deck starting.pptx] --preview-dir out/preview --result out/result.json   # 3 建稿
python scripts/check_deck.py --deck out/slides.pptx --outline work/outline.json --ground work/ground/ground.json --out out/selfcheck.json   # 4 自检
python scripts/finalize_result.py --result out/result.json --lint work/selfcheck_lint.json --check out/selfcheck.json   # 5 收尾
```

**关键设计（三道闸门 + 两条工程约束）**

| 闸门 | 卡什么 | 怎么判 |
|---|---|---|
| E1 引文逐字 | 编造/改写引文 | 每条 `quote` 必须是该 `page` 页文本的逐字子串（归一化空白/引号/连字符后比较） |
| E2 数字可追溯 | 搬运中改数字 | 页面每个数字 token 必须能在论文全文里搜到 |
| E3 图号存在 | 张冠李戴 | 正文提到的 Fig./Table 编号必须在题注清单里 |
| E5 备注不复述 | 备注变复读 | notes 与页面文字的 3-gram 重合率 ≤ 0.35（可调） |
| E6 密度预算 | 页面溢出 | bullets ≤5，单条 ≤110 单位，正文合计 ≤380 单位（汉字=2，英文=1） |
| 版式 | 模板被破坏 | 有模板用模板的版式（`pptx_probe.py` 先看占位符类型），`--deck` 保留起始稿母版、只清空旧页重建 |

**输入输出**：`/input/case.json` + `task.md` + 论文（可带模板/起始稿）→ `/app/output/` 下 `slides.pptx`、
`preview/*.pdf|png`、`slides_evidence_map.json/.csv`、`result.json`（含 case_id / status / artifacts / selfcheck / uncertainty / change_log）。
**适用**：论文或研究材料转学术汇报、按模板套版、在起始稿上改内容。
**限制**：题注识别是启发式；纯扫描页需人工 OCR；预算为字符级启发式，是否真的溢出以 PDF/PNG 预览为准；表格页只透传不重排。

## 3. 好效果

**本地代理对照**（同一篇论文 ControlNet, arXiv:2302.05543；同一套脚本口径；**是本地构造的代理基线，不是官方对照**）：

| 指标 | 基线 A：段落搬运 | 本 Skill B |
|---|---|---|
| 页数 | 2 | 12（含封面/问题/方法/图/结果/边界/总结） |
| 有页级 claim | 0/2 | 12/12 |
| 证据锚（page+逐字引文） | 0 | 12 条，12/12 逐字回查通过 |
| 讲稿备注 | 0 | 12/12 |
| 数字可追溯 | 5/5 | 40/40 |
| 单页正文密度（上限 380 单位） | 最高 577（超预算） | 最高 154 |
| 备注-页面 3-gram 重合（阈值 0.35） | — | 最高 0.256 |

**可复跑的运行证据**（本地跑，脚本输出原文见 `examples/README.md`）：
`outline_lint: PASS | slides=12 evidence_covered=11 quotes=12/12 numbers=40/40`；
`check_deck: PASS | slides=12 notes=12 numbers=45/45`。

**说明**：本地环境没有 LibreOffice，示例运行的 `result.status="partial"`，`render.unavailable_reason="soffice_not_found"`——
这是如实记账，不是假装有预览；评测环境若有 office-renderer，`build_deck.py` 会自动导出 PDF 并出 PNG 预览。
示例大纲与示例 result 仅作接口说明，不代表任何正式案例的结果。
