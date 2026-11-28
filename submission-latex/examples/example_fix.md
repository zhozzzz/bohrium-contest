# 最小调用示例（示意输出，非正式案例结果）

工程：main.tex + intro.tex + refs.bib，现象：`pdflatex` 报 `Undefined control sequence \toprule`。

```bash
python3 scripts/project_scan.py project/ --out work/scan.json
# → main=main.tex pkgs=6 bib=1 notes=[]
python3 scripts/tex_audit.py main.tex --root project/ --bib project/refs.bib --out work/audit.json
# → files=2 issues=3 kinds={unescaped_chars:1, undefined_cites:1, env_mismatch:1}
python3 scripts/compile_loop.py project/ --main main.tex --catalog references/error_catalog.json --out work/build.json
# → 环境无 TeX 时：status=blocked, required=[...]
# → 有 TeX 时：rounds=[...]，错误分类 common_packages 提示 \toprule→booktabs
```

修复循环（Agent 按 build.json 执行，示例）：

```markdown
## fix_log.md（示意）
| 轮 | 错误 | 分类 | 修复 |
|---|---|---|---|
| 0 | env_mismatch align/aligned | 静态 | 统一为 align 环境 |
| 0 | cite{vaswani17} 不在 .bib | 静态 | 改键为 vaswani2017attention |
| 1 | Undefined control sequence \toprule | undefined_control_sequence | \usepackage{booktabs} |
| 2 | Citation 'zhang2023' undefined | bib_missing | 补跑 bibtex 后两轮 latex |
| 3 | — | — | success，无 undefined 警告 |
```

repro_notes.md（示意）：引擎 xelatex（主文件含中文摘要）；宏包 booktabs/amsmath/graphicx；命令三轮见模板。
