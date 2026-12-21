# 学术 PPT 生成与编辑（证据安全版）· 提交说明

包内文件（全部为 UTF-8 文本）: `SKILL.md`、`SUBMISSION.md`、`scripts/`（8 个脚本）、`assets/`（schema、预算、方法说明）、`examples/`（示例大纲、示例编辑指令、示例 diff、示例 result、代理基线对照）。

---

## 1. 好任务

**真实问题**：科研人员把同一份研究材料反复"翻译"成幻灯片（组会、开题、答辩、评审），真正的难点是
**取舍与重排**，以及**多轮修改中的可控性**：压缩到几页、把 claim 换成结论句、把讲稿改给不同受众、
调页序、删掉冗余页。现实里的失败很集中：

- 把摘要整段塞进文本框，页面被压满；
- 改稿时"顺手"把数字改了（23% → 26%）、把图号写错、把别页的数字搬过来；
- 改一页时改坏后面所有页，改完说不清哪一版是交付版，也回不到上一版；
- 讲稿备注缺失或复述页面；导出后字体/版式崩。

**为什么值得做**：科研汇报的"迭代"和"证据"是同一件事——每次改稿都得保住数字、图号、证据归属，
又得让人看出这一版改了什么、能不能回退。这道题把"生成"与"编辑"放进同一套可机器检查的不变量里，
正好对应这个痛点。

## 2. 好作品

**是什么**：一个可被 Agent 加载的 Skill（`SKILL.md` 给人/Agent 看流程与硬规则）＋ 8 个标准库脚本：
把 **论文 PDF + 模板/起始稿 + 受众/时长/页数约束** 变成 **可编辑 pptx + 讲稿备注 + 页级证据映射**，
再**按指令做受约束的编辑**、出**逐版 diff 与版本账**、最后自检并写 `result.json`。

**怎么用**（标准流程 9 条命令）：

```bash
python scripts/paper_ground.py --pdf paper.pdf --out work/ground                       # 1 页码化文本/题注/章节
python scripts/outline_lint.py --outline work/outline.json --ground work/ground/ground.json --out work/selfcheck_lint.json   # 2 证据闸门
python scripts/build_deck.py --outline work/outline.json --ground work/ground/ground.json \
    --out out/slides.pptx [--template t.pptx | --deck starting.pptx] --preview-dir out/preview --result out/result.json   # 3 建稿
python scripts/edit_deck.py --deck out/slides.pptx --ground work/ground/ground.json \
    --edits work/edits.json --out out/slides_v2.pptx --log out/edit_log.json              # 4 受约束编辑
python scripts/diff_decks.py --old out/slides.pptx --new out/slides_v2.pptx --out-json out/diff.json --out-md out/diff.md   # 5 逐版 diff
python scripts/check_deck.py --deck out/slides_v2.pptx --outline work/outline.json --ground work/ground/ground.json \
    --out out/selfcheck.json --expected-slides 11                                        # 6 自检
python scripts/finalize_result.py --result out/result.json --lint work/selfcheck_lint.json --check out/selfcheck.json      # 7 收尾
```

**关键设计（三道生成闸门 + 四条编辑不变量 + 版本账）**

| 闸门 | 卡什么 | 怎么判 |
|---|---|---|
| E1 引文逐字 | 编造/改写引文 | 每条 `quote` 必须是该 `page` 页文本的逐字子串（归一化空白/引号/连字符后比较） |
| E2 数字可追溯 | 搬运中改数字 | 页面每个数字 token 必须能在论文全文里搜到 |
| E3 图号存在 | 张冠李戴 | 正文提到的 Fig./Table 编号必须在题注清单里 |
| E5 备注不复述 | 备注变复读 | notes 与页面文字的 3-gram 重合率 ≤ 0.35（可调） |
| E6 密度预算 | 页面溢出 | bullets ≤5，单条 ≤110 单位，正文合计 ≤380 单位（汉字=2，英文=1） |
| **I1** | 编辑引入论文没有的数字 | 编辑后的标题/主张/要点里的数字，必须出现在**该页证据锚指向的论文页**（无锚则退回全文）或 `allowed_numbers` |
| **I2** | 编辑把页面塞满 | 密度预算同上；不过就回滚 |
| **I3** | 编辑清空备注 | notes 非空 |
| **I4** | 编辑丢掉证据锚 | 页脚 `EVIDENCE_FOOTER` 仍在 |
| 版本账 | "说不清哪版是交付版" | `edit_log.json`（applied/rejected + 原因）、`versions.json`（版本号/sha256/页数）、`diff.md`（逐页 before→after） |

**输入输出**：`/input/case.json` + `task.md` + 论文（可带模板/起始稿）→ `/app/output/` 下
`slides.pptx`/`slides_v*.pptx`、`preview/*.pdf|png`、`slides_evidence_map.json/.csv`、`edit_log.json`、
`versions.json`、`diff.json`/`diff.md`、`result.json`（含 case_id / status / artifacts / selfcheck / uncertainty / change_log）。
**适用**：论文转学术汇报、按模板套版、在起始稿上改内容、按指令做页级编辑与多轮迭代。
**不覆盖**：论文精读/文献综述、科研绘图的美化与取数、写作润色；图页只搬用论文原图。
**限制**：题注识别是启发式；纯扫描页需人工 OCR；预算为字符级启发式（是否溢出以预览为准）；
I1 是数字级校验，对 1–9 这类高频小整数无鉴别力（语义级错误需看 `diff.md` 人工核对）。

## 3. 好效果

**本地代理对照**（同一篇论文 ControlNet, arXiv:2302.05543；同一套脚本口径；**本地构造的代理基线，不是官方对照**）：

| 指标 | 基线 A：段落搬运 | 本 Skill B |
|---|---|---|
| 页数 | 2 | 12（生成）→ 11（编辑后） |
| 有页级 claim | 0/2 | 12/12 |
| 证据锚（page+逐字引文） | 0 | 12 条，12/12 逐字回查通过 |
| 讲稿备注 | 0 | 12/12 |
| 数字可追溯 | 5/5 | 40/40（生成后与编辑后一致） |
| 单页正文密度（上限 380 单位） | 最高 577（超预算） | 最高 154 |
| 备注-页面 3-gram 重合（阈值 0.35） | — | 最高 0.256 |
| 编辑违规拦截 | 无检查 | 9 条编辑中 1 条违规（`37%` 不在锚点页）→ 拒绝并回滚，留痕 |
| 逐页 diff / 版本账 | 无 | `diff.md`（7 页变更、21 字段）、`versions.json`（sha256） |

**可复跑的运行证据**（本地跑，输出原文见 `examples/README.md`）：
`outline_lint: PASS | slides=12 evidence_covered=11 quotes=12/12 numbers=40/40`；
`edit_deck: applied=8 rejected=1 slides=11`；`diff_decks: slides 12 -> 11 | changed 7 (21 fields)`；
`check_deck: PASS | slides=11 notes=11 numbers=40/40`。

**说明**：本地环境没有 LibreOffice，示例运行的 `result.status="partial"`，`render.unavailable_reason="soffice_not_found"`——
如实记录，不是假装有预览；评测环境若有 office-renderer，`build_deck.py` 会自动导出 PDF 并出 PNG 预览。
示例大纲/示例编辑指令/示例 diff 仅作接口说明，不代表任何正式案例的结果。
