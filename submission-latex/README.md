# 使用说明：latex-build-fixer

## 这个 Skill 做什么

把 LaTeX 工程变成可编译状态：**静态审校先行**（环境配对、label/ref、cite 键、数学模式、表格列数，带 file:line）→ **编译闭环**（引擎自动选择、latex→bibtex→latex×2、.log 错误分类、修复建议、两轮不收敛即停）→ **语义核对**（公式符号、表格数值、引用收敛、模板必填项）→ **可复现记录**。

## 与基础 Agent 的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 排错 | 编译→看第一条报错→改→再编译 | 静态审校先清一批零成本错误；编译错误按 catalog 分类给根因与修复建议 |
| 引擎 | 默认 pdflatex，中文工程挂掉 | 主文件含中文自动切 xelatex；biblatex 建议 latexmk+biber |
| 收敛 | 反复编译碰运气 | 错误集合两轮不缩小即停止并给人工接管建议 |
| 复现 | "编译通过了" | repro_notes：引擎+宏包+命令+轮次+字体依赖 |

## 调用步骤

```bash
# 0. 扫描 + 静态审校（零模型请求）
python3 scripts/project_scan.py project/ --out work/scan.json
python3 scripts/tex_audit.py main.tex --root project/ --bib project/refs.bib --out work/audit.json
# 1. 编译闭环（脚本驱动；修复动作由 Agent 按 build.json 建议执行，可多轮重跑）
python3 scripts/compile_loop.py project/ --main main.tex --catalog references/error_catalog.json --out work/build.json
# 2. 质量核对（模型 2-4 次）→ 3. 交付 output/
```

## 依赖

- Python 3.9+，无第三方依赖。
- 编译需要环境装有 TeX（texlive 或等效）。**无引擎时 compile_loop 输出 blocked + 组件清单**，源码与静态审校照常交付。

## 输入要求

- 工程目录含至少一个带 `\documentclass` 的 .tex；
- .bib 文件存在时才能做 cite 键存在性检查；
- cls/sty 缺失会被扫描标记，模板适配类问题人工确认。

## 输出契约

- 源码（修改后的 .tex）、`build.json`、`audit.json`、`repro_notes.md`、`fix_log.md`、`result.json`。

## 失败处理

- 无 .tex → blocked；
- 无引擎 → blocked（组件清单）+ partial 交付；
- 错误不收敛 → stuck，剩余错误全列 + 人工接管建议；
- 脚本不改源文件，所有修复经 Agent 执行并记入 fix_log。

## 维护信息

版本 1.0（2026-11-26），为玻尔高校挑战赛北化分站赛第一期「LaTeX 写作与编译」题开发。错误分类目录 `references/error_catalog.json` 可持续扩充。
