# 使用说明：conservative-academic-polish

## 这个 Skill 做什么

对学术稿件做**保守式语言润色**：交付润色后完整文本 + 逐句修改说明（原文→改文→类型→理由），并自动校验四类守恒——公式引用等占位符、数值与单位、限定词强度、术语标准形——任何一条不过就自动回退该句。

## 与基础 Agent 润色的区别

| | 基础 Agent | 本 Skill |
|---|---|---|
| 公式/引用/数字 | 可能被顺手改写 | 预处理锁定为占位符，改后逐字还原 |
| 限定词强度 | 经常悄悄升级 | 四档强度映射表 + 机器校验，升级即回退 |
| 术语 | 随上下文漂移 | 先建术语表标准形，全文统一并校验 |
| 修改说明 | 整段重写无记录 | 逐句 change_log，含 kept 与 auto_reverted |

## 调用步骤

```bash
# 1. 保护性预处理（零模型请求）：锁定公式/引用/数字，切分句子，抽取术语候选
python3 scripts/protect_and_segment.py <稿件> --out work/units.json --terms-out work/term_table.json
# 2. Agent 按 references/style_guide.md 逐句改写，写 work/edits.json（1 次模型请求）
# 3. 守恒校验（零模型请求）：不过即回退
python3 scripts/conservation_check.py work/edits.json --out work/conservation.json --terms work/term_table.json
# 4. 可选：二审回读（1 次模型请求）
# 5. 还原占位符，输出 polished.txt / change_log.md / result.json
```

## 依赖

- Python 3.9+，无第三方依赖。
- 模型请求：阶段 2 必需 1 次；阶段 4 可选 1 次。

## 适用范围与限制

- 输入：Markdown / LaTeX / 纯文本，中文或英文稿件，含中英混排。
- 公式、代码块、URL 被锁定不编辑；扫描图片型公式不在处理范围。
- 超长稿件按段落分批处理，change_log 保持 unit_id 可追溯。
- 不做从零写作、不做整篇翻译、不改变任何科学内容。

## 失败处理

- 稿件缺失/为空 → `status: "blocked"` + 原因。
- 守恒校验不通过的句子自动回退原文，不中断整体流程；全部失败时 status 仍为 completed（因为 delivered 的就是忠实原文 + 说明）。
- 术语表冲突（两个候选标准形）→ 取 task.md 指定的为准，无指定则取首次出现形式，并在 uncertainty 中声明。

## 维护信息

版本 1.0（2026-11-25），为玻尔高校挑战赛北化分站赛第一期「学术语言润色」题开发。风格规则见 `references/style_guide.md`，输出契约见 `templates/result.template.json`。
