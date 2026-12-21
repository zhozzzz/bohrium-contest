# 学术 PPT 模板与格式适配（模板忠实版）· 提交说明

包内文件（全部为 UTF-8 文本）: `SKILL.md`、`SUBMISSION.md`、`scripts/`（7 个脚本）、`assets/`（schema、预算、方法说明）、`examples/`（示例大纲、示例体检报告、示例 result、代理基线对照）。

---

## 1. 好任务

**真实问题**：组会/答辩/评审的 PPT 很少能"自由发挥"——单位或会议给了模板，要照着它讲：母版、版式、主题字体与配色、
页脚规范不能动；页内要装得下、字号有层级、图表不能拉伸、整册要一致；导出 PDF 后还得跟 pptx 对得上。
现实里的失败很集中：

- 论文内容被贴进默认模板，**母版/版式没有真正继承**（母版仍是 python-pptx 默认那套）；
- 文本框溢出后靠把字号压到不可读来硬塞；标题过长顶出边界；
- 图表被拉伸变形（宽高比与原始像素比不一致），图号与正文引用错位；
- 只修好封面和前三页，其余页还是旧模板；页脚位置跨页漂移；
- 导出 PDF 后字体被替换、图片丢失，无法逐页复核。

**为什么值得做**：模板适配是"看起来像 PPT"和"能进真实科研流程"之间的那道墙。把"套用有没有真发生、
版面有没有塌、导出能不能复现"做成**可跑的检查**（`pptx_probe` + `layout_audit`），
评审就能拿报告逐页核对，而不是靠肉眼说"看着还行"。

## 2. 好作品

**是什么**：一个可被 Agent 加载的 Skill（`SKILL.md` 给人/Agent 看流程与硬规则）＋ 7 个标准库脚本：
**探模板 → 抽论文地面真值 → 页级大纲 → 证据闸门 → 按占位符套版建稿 → 版面体检（L1–L8） → 自检 → 收尾**。

**v2 一条命令入口（零参数）**：`python scripts/run.py` 自动找 `/input` 下 pdf / 模板 pptx / case.json，依次跑
`paper_ground → outline_draft（10 页逐字引文草稿）→ outline_lint → build_deck（用模板母版/版式）→ check_deck → layout_audit → finalize_result`；
改了 `/app/work/outline.json` 再跑同一条。`SKILL.md` 压到一页（快速开始 + 5 条硬规则 + L1–L8 表），长文档挪进 `reference.md`；
缺 `python-pptx` 时降级交 outline + lint 并在 `result.json` 标 `partial`。

**分步命令（需要逐步控制时用）**：

```bash
python scripts/paper_ground.py --pdf paper.pdf --out work/ground                     # 1 页码化文本/题注/章节
python scripts/outline_lint.py --outline work/outline.json --ground work/ground/ground.json --out work/selfcheck_lint.json  # 2 证据闸门
python scripts/pptx_probe.py --pptx template.pptx --out work/template_report.json    # 3 探模板：版式/占位符/尺寸/已有页
python scripts/build_deck.py --outline work/outline.json --ground work/ground/ground.json \
    --out out/slides.pptx --template template.pptx --preview-dir out/preview --result out/result.json   # 4 按占位符套版建稿
python scripts/layout_audit.py --deck out/slides.pptx --out out/layout_report.json --template template.pptx   # 5 版面体检 L1–L8
python scripts/check_deck.py --deck out/slides.pptx --outline work/outline.json --ground work/ground/ground.json --out out/selfcheck.json  # 6 自检
python scripts/finalize_result.py --result out/result.json --lint work/selfcheck_lint.json --check out/selfcheck.json   # 7 收尾
```

**关键设计**

| 环节 | 做法 |
|---|---|
| 模板套用 | `pptx_probe.py` 先读出 11 类版式各自的**占位符类型**；`build_deck.py` 按类型打分挑版式（`TITLE`→标题、`TITLE+BODY`→内容、`TITLE+PICTURE`→图、`TITLE+TABLE`→表；同类型占位符多、或有多余内容占位符会扣分），**不新建母版、不改主题、不改版式几何**；`--deck` 模式保留起始稿母版、清空旧页重建 |
| 版式约束 | 密度预算（bullets≤5、单条≤110 单位、正文≤380 单位、标题≤46 单位）；字号随要点数 20/18/16pt 递减；`layout_audit.py` 查越界（L1）、溢出风险（L3）、字号阶梯（L5） |
| 字体颜色 | 不写显式字体名（继承主题字体；`layout_audit` L7 会报显式字体）；只用主题色与必要的灰色小字（页脚/题注），不覆盖模板配色 |
| 图表适配 | `insert_picture` 进 `PICTURE` 占位符（容器由模板决定）；`layout_audit` L2 按**显示宽高比 vs 原始像素比**（偏差 >5% 判变形）检查；题注 `FIG_CAPTION` 用论文原题注 |
| 批量一致性 | 页脚 `EVIDENCE_FOOTER` 位置由脚本统一给出，`layout_audit` L6 查跨页位置极差（>0.05in 报）；`layouts_used` 可查每版式用了几页 |
| 证据与可核验 | 三代生成闸门（引文逐字 E1 / 数字可追溯 E2 / 图号存在 E3）+ 备注复述检查 E5；`slides_evidence_map.json/.csv` 页级映射；`check_deck` C1–C6 |

**输入输出**：`/input/case.json` + `task.md` + 论文 + 模板（或起始稿）→ `/app/output/` 下
`slides.pptx`、`preview/*.pdf|png`、`slides_evidence_map.json/.csv`、`layout_report.json`、
`result.json`（case_id / status / artifacts / selfcheck / render / uncertainty / change_log）。
**适用**：按给定模板/起始稿把论文做成学术汇报；需要版式一致性、字号层级、页脚规范、图片等比、导出复核。
**不覆盖**：论文精读/综述、科研绘图美化、写作润色。
**限制**：`layout_audit` 的溢出（L3）是按字号×框宽估算的启发式，真正是否溢出以 PDF/PNG 预览为准；
大表格只透传不重排；无 `python-pptx` 时无法建稿（走 partial 交付）。

## 3. 好效果

**本地试跑（同一篇论文 ControlNet 33 页 + 16:9 示例模板，无 LibreOffice 环境）**：

| 检查 | 结果 |
|---|---|
| `pptx_probe` | layouts=11，版式占位符类型清单可读，模板 13.33×7.50 in |
| `outline_lint` | PASS：slides=12，evidence_covered=11/11，quotes 12/12，numbers 40/40 |
| `build_deck` | 12 页；版式：Title Slide ×1、Title and Content ×10、Picture with Caption ×1（全部来自模板） |
| `layout_audit` | `issues=0 severe=0`（无越界、无图片变形、无占位符残留、字号阶梯与页脚一致） |
| 体检器有效性（缺陷注入） | 故意加的越界文本框 / "Click to add" 残留 / 拉成 5:1 的图 → 检出 L1、L4、L2，`severe=3`，退出码 5 |
| `check_deck` | PASS：slides=12，notes 12/12，numbers 45/45 |
| `result.json` | `status=partial`（`render.unavailable_reason="soffice_not_found"`，如实记账） |

**与"段落搬运"代理基线对照**（本地构造、非官方白板）：基线 2 页 / 0 claim / 0 证据锚 / 0 备注 / 单页密度 577 单位（超 380）；
本 Skill 12 页 / 12 claim / 12 证据锚 / 12 备注 / 最大 154 单位，且模板版式继承可查（`layouts_used`）、版面体检 severe=0。

**说明**：示例模板为 python-pptx 默认模板改 16:9；示例仅作接口说明，不代表任何正式案例的结果。

**v2 零参数试跑（`--fresh`，从 pdf + 模板从头跑一条命令）**：
`outline_draft: slides=10` → `outline_lint: PASS | slides=10 evidence_covered=8 quotes=9/9 numbers=15/15` →
`build_deck: slides=10（模板版式）` → `check_deck: PASS | slides=10 notes=10 numbers=15/15` →
`layout_audit: slides=10 issues=0 by_code={} severe=0` → `result.json: status=partial（无 LibreOffice 渲染）`。
