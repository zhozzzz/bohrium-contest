# examples｜合成样例的输入与输出（本地自测，**不是**官方测试案例）

数据与图稿都是本地随机/自造的合成样例，用来展示本 Skill 的接口、约定字段与产物；**没有任何官方分数**。

| 目录 | 场景 | 输入 | 输出 |
|---|---|---|---|
| `example_en_svg/` | 英文错字/单位修正（SVG 源） | `case.json`（3 个标签：`Temprature (°C)`→`Temperature (°C)`、`Presure (kPa)`→`Pressure (kPa)`、`Sampl`→`Sample ID`；`language: en`）、`figure.svg` | `updated.svg`（只改这 3 个 `<text>`，字号同步为拟合值；非目标文字 `Test group` 保留）、`label_check.json`、`label_plan.json`、`edit_spec.json`、`report.md`、`result.json` |
| `example_bi_svg/` | 中英双语（SVG 源） | `case.json`（`language: bilingual`；L1 给 `text_zh`+`text_en`，L2 给一行 `水灰比 \| Water–binder ratio`，L3 只给 `original: 龄期` 靠 `glossary` 的已确认对照 `Curing age`）、`figure.svg` | `updated.svg`（每标签两行 `<tspan>`：中文在上、英文在下）、`label_check.json`、`label_plan.json`、`edit_spec.json`、`report.md`、`result.json` |

`example_*/result.json` 里的路径已改写为 `/app/output/...` 示意；`*_svg` 两例的 `status=success`、`exact_match` 全为 true、`language_ok` 全为 true、`check_output.py` PASS。

**位图路线**（`figure.png` → `overlay.svg` + `prompt_for_image_model.md`，有 Pillow 与字体时再合成 `updated.png`）已在本地用合成 PNG 样例跑通，但 PNG 是二进制、不放提交包；用 `SKILL.md` 第 1 节命令在自有位图上即可复现。

复现（`case.json` 的 `image` 就是 `figure.svg`）：

```bash
SKILL_DIR="$(dirname "$(find /skills -name run_g04.py 2>/dev/null | head -1)")/.."
python3 "$SKILL_DIR/scripts/run_g04.py" --input <放 case.json 与 figure.svg 的目录> --out <输出目录> --work <工作目录>
python3 "$SKILL_DIR/scripts/check_output.py" --out <输出目录> --input <输入目录>
```
