---
name: latex-build-fixer
description: LaTeX 写作与编译：工程结构扫描（主文件/子文件树/宏包/文献库）、静态审校（环境配对、label/ref、cite 与 bib 对应、数学模式、未转义字符、表格列数）、编译-修复闭环（引擎选择、多轮编译、.log 错误分类与修复建议、收敛判定）。当任务涉及 .tex 编译报错修复、LaTeX 工程整理、模板适配、公式/表格/引用核对，或给出 LaTeX 源码要求编译通过与可重复构建时触发。不编造宏包行为，不在无来源时改写公式与数值。
---

# LaTeX 编译-修复闭环（latex build fixer）

把一个 LaTeX 工程变成**可编译、错误有分类、修复有建议、构建可复现**的状态。核心机制：**先静态审校、再编译闭环、每轮错误对照分类目录给修复建议**，而不是停在第一条报错上。

## 适用边界

- 适用：编译失败定位与修复、工程结构整理（主文件/子文件/宏包）、公式/表格/引用静态核对、模板适配检查、可重复构建记录。
- 不适用：无源码只有 PDF 的"逆向重建"（可另请 OCR）、改写论文科学内容。
- 输入定位：读 `/input/case.json` 与 `/input/task.md`，定位工程目录与主文件。找不到 .tex → `blocked`。

## 阶段 0：工程扫描（脚本，零模型请求）

```bash
python3 /skills/weekly-skill/scripts/project_scan.py <工程目录> --out /app/work/scan.json
python3 /skills/weekly-skill/scripts/tex_audit.py <主文件> --root <工程目录> --bib <refs.bib> --out /app/work/audit.json
```

- `project_scan.py`：主文件判定、input 树、宏包加载顺序、bib/cls/sty 文件存在性；
- `tex_audit.py`：环境配对、label/ref、数学模式、未转义字符、表格列数、cite 键在 .bib 中存在性——**全部静态错误先修完再编译**，省掉无意义的编译轮次。

## 阶段 1：编译闭环（脚本 + 模型修复）

```bash
python3 /skills/weekly-skill/scripts/compile_loop.py <工程目录> --main main.tex --catalog /skills/weekly-skill/references/error_catalog.json --out /app/work/build.json
```

- 引擎选择：主文件含中文 → xelatex；否则 pdflatex；biblatex 工程优先 latexmk；
- 编译链：latex → bibtex/biber（有 .bib 且正文有 \cite）→ latex ×2；
- 每轮 `.log` 解析：errors（message + file:line + 上下文）、undefined ref/citation、overfull > 20pt；
- 错误对照 `error_catalog.json` 分类并给修复建议；**脚本不直接改源文件**——修复动作由 Agent 执行（每次建议附理由，保持可审计）；
- 收敛判定：两轮错误集合不再缩小 → 停止并输出剩余错误 + 人工接管建议（不无限重试）。

**预算规则**：编译闭环自身零模型请求；Agent 修复每次对照建议执行，≤ 40 次；优先修 error，警告（overfull/undefined）在 error 清零后处理。

## 阶段 2：质量核对（模型 2-4 次请求 + 脚本）

error 清零后做语义核对（只做有材料依据的检查）：
- 公式：正文叙述的符号与公式内符号一致（变量正斜体：变量 $x$、函数 $\sin$、单位 upright）；
- 表格：表头与正文引用一致、数值与来源材料一致（有事实库时对照）；
- 引用：\cite 键与参考文献条目一一对应、编号经多遍编译后收敛（build.json 最后一轮无 LaTeX Warning: Citation undefined）；
- 模板必填项：\title/\author/\abstract 或模板特有命令齐全（对照 scan.json 的 documentclass）。

## 阶段 3：交付（必须完成）

`/app/output/` 下：

1. `main.tex`（及修改过的子文件）——结构清楚、可继续编辑的源码；
2. `build.json`：引擎、轮次、每轮 errors/warnings、最终状态（success/stuck/blocked）；
3. `audit.json`：静态审校结果（修复前后各跑一遍，展示 delta）；
4. `repro_notes.md`：TeX 发行版需求（引擎+关键宏包）、编译命令与轮次、字体依赖、他人复现步骤；
5. `fix_log.md`：每个错误 → 分类 → 修复动作 → 验证轮次（change_records 同款）；
6. `result.json`：`case_id` + output_contract 全部字段 + status + uncertainty。

**环境兜底**：无 TeX 引擎 → compile_loop 输出 `blocked` + 所需组件清单，交付源码 + 静态审校结果，status 如实标 `partial`。

## 失败自查清单

- [ ] 静态审校 issues = 0 后才进入编译？
- [ ] 每轮编译错误都分类并附修复建议？两轮不收敛即停？
- [ ] 最终无 Citation/Reference undefined 警告（或已说明）？
- [ ] overfull > 20pt 已处理或说明接受理由？
- [ ] repro_notes 能让别人复现同一构建（引擎/宏包/命令/轮次）？
- [ ] 无引擎时的 blocked 降级路径已记录？
