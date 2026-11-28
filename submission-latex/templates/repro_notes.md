# 复现说明（repro_notes.md 模板）

## 环境
- TeX 发行版：TeX Live 2023+（或 MiKTeX 23+）
- 引擎：<pdflatex|xelatex|latexmk>（选择理由：<主文件语言/模板要求>）
- 关键宏包：<scan.json packages 列表>
- 字体依赖（xelatex 时）：<字体名，缺失时报错形态>

## 构建命令（按顺序）
```bash
<engine> -interaction=nonstopmode main.tex
bibtex main        # 有 .bib 且用 natbib；biblatex 改用 biber main
<engine> -interaction=nonstopmode main.tex
<engine> -interaction=nonstopmode main.tex   # 第三轮收敛交叉引用
```

## 预期结果
- 退出码 0；.log 无 `!` 开头错误行；
- 无 `LaTeX Warning: Citation/Reference ... undefined`（最后一轮）；
- overfull > 20pt：<数量与接受理由>。

## 已知限制
-<list>
