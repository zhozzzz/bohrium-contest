# 最小调用示例（示例，不是正式案例结果）

本目录给出一组**示意**输入与**示意**输出，用来展示接口与完整流程；它们来自公开论文
*Adding Conditional Control to Text-to-Image Diffusion Models*（ControlNet, arXiv:2302.05543）的本地试跑，
**不是**平台固定案例的答案，也不代表官方评分结果。

| 文件 | 说明 |
|---|---|
| `example_outline.json` | 12 页的页级大纲（含 claim / bullets / evidence / notes），是"示意输入" |
| `example_result.json` | `build_deck.py` 写出的 `result.json`（示意输出；路径为示例环境路径） |
| `example_comparison.md` | 与"段落搬运"代理基线的同口径对照（示意） |

## 复现步骤（示例）

```bash
# 1) 抽论文地面真值
python scripts/paper_ground.py --pdf controlnet.pdf --out work/ground
# 2) 过证据闸门（示例大纲已带 12 条逐字引文）
python scripts/outline_lint.py --outline examples/example_outline.json \
    --ground work/ground/ground.json --out work/selfcheck_lint.json
# 3) 建稿（有模板传 --template；起始稿传 --deck）
python scripts/build_deck.py --outline examples/example_outline.json \
    --ground work/ground/ground.json --out out/slides.pptx \
    --preview-dir out/preview --result out/result.json
# 4) 自检
python scripts/check_deck.py --deck out/slides.pptx --outline examples/example_outline.json \
    --ground work/ground/ground.json --out out/selfcheck.json
# 5) 合并自检到 result.json
python scripts/finalize_result.py --result out/result.json \
    --lint work/selfcheck_lint.json --check out/selfcheck.json
```

本地试跑（无 LibreOffice 环境）的输出：`outline_lint: PASS | slides=12 evidence_covered=11 quotes=12/12 numbers=40/40`；
`check_deck: PASS | slides=12 notes=12 numbers=45/45`；`result.status="partial"`（原因：`soffice_not_found`，
预览未生成——在装了 LibreOffice 的评测容器里会补出 PDF/PNG 预览并把 status 升为 `success`）。

> 说明：第 1 页是封面（不需要证据锚），所以 `evidence_covered=11` 对应 11/11 的内容页全覆盖。
