# 学术 PPT 生成与编辑（证据安全版 v3）· 提交说明

包内文件（全部为 UTF-8 文本）: `SKILL.md`、`SUBMISSION.md`、`reference.md`、`GITHUB_URL.txt`、
`scripts/`（16 个脚本）、`assets/`（schema、预算、方法说明）、`examples/`（示例大纲、示例 edits、示例 diff、示例迁移大纲/映射、示例 result、版式报告、渲染核对、继承证明、对照说明）。

---

## 1. 好任务

**真实问题**：科研人员把同一份研究材料反复"翻译"成幻灯片（组会、开题、答辩、评审），真正的难点是
**取舍与重排**，以及**多轮修改中的可控性**：压缩到几页、把 claim 换成结论句、把讲稿改给不同受众、
调页序、删掉冗余页。现实里的失败很集中：

- 把摘要整段塞进文本框，页面被压满；
- 改稿时"顺手"把数字改了（23% → 26%）、把图号写错、把别页的数字搬过来；
- 改一页时改坏后面所有页，改完说不清哪一版是交付版，也回不到上一版；
- 讲稿备注缺失或复述页面；导出后字体/版式崩，图片被裁；
- 题目给的起始稿要迁到目标模板，结果只换了配色，母版/版式没继承、图片表格备注丢了。

**为什么值得做**：科研汇报的"迭代"和"证据"是同一件事——每次改稿都得保住数字、图号、证据归属，
又得让人看出这一版改了什么、能不能回退。这道题把"生成"与"编辑"放进同一套可机器检查的不变量里，
正好对应这个痛点。

## 2. 好作品

**是什么**：一个可被 Agent 加载的 Skill（`SKILL.md` 给人/Agent 看流程与硬规则）＋ 16 个标准库脚本：
把 **论文/起始稿 + 模板 + 受众/页数约束** 变成 **可编辑 pptx + 讲稿备注 + 页级证据映射**，
再**按指令做受约束的编辑**、出**逐版 diff 与版本账**、最后自检并写 `result.json`。

**一条命令入口（零参数）**：`python3 scripts/run.py` 自动找 `/input` 下的 case.json / 起始稿 / 模板 / 论文 / edits.json，
自动选 migrate 或 generate；有 `edits.json` 就自动进入编辑阶段；`--mode migrate|generate`、`--template`、`--deck`、`--pdf`、
`--edits`、`--no-edit`、`--fresh`、`--slide-limit` 可显式控制。

**v3 的关键能力**：

1. **迁移路线**：输入里有起始稿时，`deck_ingest.py` 逐页读标题、正文、备注、图片、表格：
   图片原样导出并按 sha256 去重，表格重建为原生可编辑表，超出密度预算的文字移入 notes，原备注保留并标
   `notes_origin=source`；每页带 `source.{deck,slide,layout}` 与逐字证据；`migration_map.json` 记录源页→新页/删除原因。
2. **生成路线**：没有起始稿时，`paper_ground.py` 抽页码化文本/题注/章节（无 `pdftotext` 回退 `pypdf`），
   `outline_draft.py` 自动起草 claim + 逐字引文 + 讲法备注；中文句读/中文关键字/单位口径都处理。
3. **受约束编辑**：`edit_deck.py` 支持 `set_title/set_claim/set_notes/replace_bullet/add_bullet/remove_bullet/compress/move_slide/drop_slide`；
   每条编辑过 I1 数字可追溯、I2 密度、I3 备注非空、I4 原证据页脚不丢；违规**回滚并记 `rejected`**。
   编辑后自动更新**页级证据映射**（slide 号与 slide_title 跟随 move/drop），并写 `versions.json`（v1 初版 + v2 改后版，含 sha256/页数/时间）。
4. **逐版 diff 与版本账**：`diff_decks.py` 输出 `diff.json`/`diff.md`（逐页 before→after、页数差）；
   `result.json` 汇总 `edit_summary`、`versions`、`diff_summary` 与最终 `artifacts.deck_pptx`（改后版）。
5. **真实渲染与导出核对**：`build_deck.py` 渲染初版；编辑后用 `render_deck.py` 重新渲染最终版；
   `render_check.py` 查页数、标题可检索、字体替换、图片计数、无文本页；`adopt_preview.py` 可登记 Harness 外部 Office 工具的导出。
6. **模板继承证明**：`template_inheritance.py` 对模板与成品的 `slideMasters/slideLayouts/theme/notesMasters` 逐字节 sha256 对比。
7. **结果契约**：`case_id`（优先 case.json 的 `id`）、`status/status_reasons`、`stage`、`edited`、`slide_count`、`artifacts`、`selfcheck`、
   `sources`、`uncertainty` 三类分列、`change_log`/`change_records`；`output_contract` 原样保留，顶层只填真实值
   （`deck` → 最终 `slides_v2.pptx`、`preview` → 真实预览或 `null`、`edit_log`/`versions`/`diff`/`report` → 对应 artifact、`required_files`/`missing_required_files`、
   `must_keep` 结构化），未知键 `null` + `output_contract_notes`，**不抄契约说明文案**；运行初期先写安全骨架 `result.json`。

**分步命令**（需要逐步控制时用，见 `SKILL.md` / `reference.md`）：

```bash
python scripts/paper_ground.py --pdf paper.pdf --out work/ground
python scripts/outline_lint.py --outline work/outline.json --ground work/ground/ground.json --out work/selfcheck_lint.json
python scripts/build_deck.py --outline work/outline.json --ground work/ground/ground.json --out out/slides.pptx \
    --template template.pptx --preview-dir out/preview --result out/result.json --case case.json
python scripts/edit_deck.py --deck out/slides.pptx --ground work/ground/ground.json --edits work/edits.json \
    --out out/slides_v2.pptx --log out/edit_log.json --evidence-map out/slides_evidence_map.json \
    --evidence-map-out out/slides_v2_evidence_map.json --evidence-map-csv-out out/slides_v2_evidence_map.csv
python scripts/diff_decks.py --old out/slides.pptx --new out/slides_v2.pptx --out-json out/diff.json --out-md out/diff.md
python scripts/render_deck.py --deck out/slides_v2.pptx --outdir out/preview_v2 --json out/preview_v2/render.json
python scripts/check_deck.py --deck out/slides_v2.pptx --outline work/outline.json --ground work/ground/ground.json \
    --out work/selfcheck_check.json --expected-slides 7 --allowed-numbers-file work/edits.json
```

**输入输出**：`/input/case.json` + `task.md` + 论文/起始稿/模板/edits → `/app/output/` 下
初版与最终 pptx、预览 PDF/PNG、证据映射、`edit_log.json`、`versions.json`、`diff.json/.md`、`layout_report.json`、
`render_check.json`、`template_inheritance.json`、`template_report.json`、`result.json`。
**适用**：论文/起始稿转学术汇报、按模板套版、按指令做页级编辑与多轮迭代、需要证据与版本留痕。
**不覆盖**：论文精读/文献综述、科研绘图的美化与取数、写作润色；图页只搬用论文原图，不做重绘/取数。
**限制**：题注识别是启发式；纯扫描页需人工 OCR；预算为字符级启发式（是否溢出以预览为准）；
I1 是数字级校验，对 1–9 这类高频小整数无鉴别力（语义级错误需看 `diff.md` 人工核对）；
原生 chart 在本页没有真实表格时转成原生可编辑表；转不了/截断才记 `cannot_judge`。

## 3. 好效果（只写真实跑过的本地验证）

**本地环境**：Windows + Python 3.12 + python-pptx 1.0.2 + pypdf 6.21.4；**没有真实 LibreOffice/Office 渲染后端**，
没有 `pdftotext`/`pdftoppm`。所有材料均为自造**合成** fixture（`test_v3/`，不随包提交），**不是官方案例，也没有平台基准分**。

| 合成案例 | 真实结果 |
|---|---|
| 生成 + 编辑（合成 PDF + 模板，初版 8 页） | `outline_lint` PASS（quotes 7/7、numbers 6/6）；编辑 applied=7 / rejected=1（`37%` 不在证据页 → 回滚）；最终 7 页；`check_deck` PASS（numbers 5/5）；`layout_audit` severe=0；`template_inheritance` PASS（模板 25 个部件 0 缺失 0 改动）；证据映射 kept=6 / dropped=1；`versions.json` v1（8 页）+ v2（7 页，sha256）；`diff` 5 页变更 14 字段 |
| 迁移 + 编辑（8 页英文起始稿 + 模板） | `deck_ingest` 保留图片 1、表格 1、notes 8/8；编辑 applied=5 / rejected=1（`37%` 不在起始稿页 → 回滚）；最终 7 页；`check_deck` PASS（numbers 12/12）；`layout_audit` severe=0；继承 PASS；证据映射跟随 move/drop；`diff` 7 页变更 25 字段 |
| 中文迁移（6 页中文起始稿 + 模板） | `check_deck` PASS（numbers 9/9）；`layout_audit` severe=0；继承 PASS；中文短标题（9 字）的证据自动回退 notes |
| 只有起始稿、文件名无角色线索、模板带 2 张示例页、`slide_limit=5`、备注与页面文字重复、超预算文字、多图页 | 均按预期：复用自己的母版；按结构判角色；示例页清空并记录；删页留清单；原备注保留并标 source；超预算文字移入 notes；多图在图片区等比排网格 |
| 无输入失败路径、外部预览登记、纯中文大纲草稿 | 均跑过：失败也写 failed 结果；外部 PDF 可登记后重跑核对；中文草稿 8 页 |

**12-25 返修验证（按 SciMaster 008/013）**：

| 返修点 | 真实结果 |
|---|---|
| A1 outline 覆盖 | 手改默认 `outline.json` 后原命令重跑修改保留；加 `--fresh` 才重建 |
| A2 契约镜像 | 说明串不再进顶层：`deck` 指向最终 `slides_v2.pptx`，无渲染时 `preview=null`；自定义 `renamed_deck.pptx` 被真实复制；`required_files`/`missing_required_files` 如实列；未知键 `null` 且进 `output_contract_notes` |
| C 保底骨架 | 开跑先写 `status=partial` 骨架 `result.json`；强制 lint FAIL 仍建出可打开 partial pptx、rc=0 |
| 013 同类防线 | `case_id` 认 `id`；`source_slide_count` 不误限页数；有论文 PDF + 起始稿时生成 `ground_paper` 并支持 `source="paper"` 证据；`case.json` 只读；chart 转原生表 |

**渲染分支**：本机无真实 Office，`result.render.unavailable_reason="office_backend_not_found"`、`status=partial`（如实）；
用**测试替身**（`test_v3/fake_office/soffice.cmd`，明确标注不是渲染证据）验证了
`build_deck → edit_deck → render_deck → render_check` 的代码路径：编辑后 7/7 页、页数匹配、`render_check` 无 error。
在评测环境有 `soffice` 时，同一条命令会走真实导出与逐页 PNG；若只有外部 Office 渲染工具，按 `SKILL.md` 第 4 节三行恢复。

**与上一版对比（本地同口径）**：上一版编辑后 `result.artifacts.deck_pptx` 仍指向初版、`check_deck` 只查初版、
证据映射不随 move/drop 更新；v3 把最终 deck、最终证据映射、最终检查、版本账与 diff 全部对齐到改后版。
没有官方分数可引用，故不写任何基准分。

**说明**：示例模板为 python-pptx 默认模板改 16:9；示例仅作接口说明，不代表任何正式案例的结果。
