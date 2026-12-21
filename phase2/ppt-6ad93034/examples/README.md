# 最小调用示例（示例，不是正式案例结果）

本目录给出一组**示意**输入与**示意**输出，用来展示接口与完整流程；它们来自公开论文
*Adding Conditional Control to Text-to-Image Diffusion Models*（ControlNet, arXiv:2302.05543）的本地试跑，
**不是**平台固定案例的答案，也不代表官方评分结果。

| 文件 | 说明 |
|---|---|
| `example_outline.json` | 12 页的页级大纲（claim / bullets / evidence / notes），示意输入 |
| `example_edits.json` | 9 条编辑指令（压缩、换 claim、改备注、增删要点、移页、删页，含 1 条故意违规的 `37%`） |
| `example_diff.md` | `diff_decks.py` 的逐页 diff 示例（含被拒绝编辑的说明） |
| `example_result.json` | `result.json` 的示意输出（路径为示例环境路径） |
| `example_comparison.md` | 与"段落搬运"代理基线的同口径对照（示意） |

## 复现步骤（示例）

```bash
# 1) 抽论文地面真值
python scripts/paper_ground.py --pdf controlnet.pdf --out work/ground
# 2) 过证据闸门
python scripts/outline_lint.py --outline examples/example_outline.json \
    --ground work/ground/ground.json --out work/selfcheck_lint.json
# 3) 建稿（有模板传 --template；起始稿传 --deck）
python scripts/build_deck.py --outline examples/example_outline.json \
    --ground work/ground/ground.json --out out/slides.pptx \
    --template template.pptx --preview-dir out/preview --result out/result.json
# 4) 按指令编辑（不变量检查 + 回滚 + 版本账）
python scripts/edit_deck.py --deck out/slides.pptx --ground work/ground/ground.json \
    --edits examples/example_edits.json --out out/slides_v2.pptx --log out/edit_log.json
# 5) 逐版 diff
python scripts/diff_decks.py --old out/slides.pptx --new out/slides_v2.pptx \
    --out-json out/diff.json --out-md out/diff.md
# 6) 交付前自检（删过页就加 --expected-slides）
python scripts/check_deck.py --deck out/slides_v2.pptx --outline examples/example_outline.json \
    --ground work/ground/ground.json --out out/selfcheck.json --expected-slides 11
# 7) 合并自检到 result.json
python scripts/finalize_result.py --result out/result.json \
    --lint work/selfcheck_lint.json --check out/selfcheck.json
```

本地试跑输出（无 LibreOffice 环境）：

- `outline_lint: PASS | slides=12 evidence_covered=11 quotes=12/12 numbers=40/40`
- `edit_deck: applied=8 rejected=1 slides=11`（拒绝：`set_claim` 的 `37%` 不在 p5）
- `diff_decks: slides 12 -> 11 | changed 7 (21 fields) | unchanged 5`
- `check_deck: PASS | slides=11 notes=11 numbers=40/40`
- `result.status="partial"`（原因：`soffice_not_found`，预览未生成）

> 说明：第 1 页是封面（不需要证据锚），所以 `evidence_covered=11` 对应 11/11 的内容页全覆盖。
