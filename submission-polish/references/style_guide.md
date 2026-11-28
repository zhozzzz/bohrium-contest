# 学术润色风格指南（style guide）

## 修改类型表（change_log 的 type 字段）

| type | 含义 | 例子 |
|---|---|---|
| grammar | 语法句法：主谓一致、时态语态、冠词介词、单复数、悬垂修饰 | "results was" → "results were" |
| collocation | 搭配与用词：不符合英语/中文学术习惯的搭配 | "do an experiment" → "conduct an experiment" |
| punctuation | 标点：逗号粘连、分号误用、全半角 | 中文段落里混用的英文逗号 |
| sentence_split | 长句切分：一句超过 60 词或四层从句嵌套 | 拆为两句并补连接词 |
| register | 语域：口语化、宣传化、绝对化、人称误用 | "a huge breakthrough" → "a substantial improvement"；"我们"误用为"I" |
| chinglish | 中式英语：直译腔、冗余名词化、逻辑连接词滥用、主语与信息重心错位 | "along with the development of" → "with the development of" 或删除 |
| terminology | 术语统一：按术语表标准形替换漂移写法 | "pre-trained model" → "pretrained model"（按术语表） |
| kept_uncertain | 拿不准，保留原文 | 理由必须说明疑虑点 |
| auto_reverted | 守恒校验不通过，已自动回退 | 原因见 conservation.json |
| kept | 无需修改 | 校验脚本标记 |

## 限定词强度映射表（hedge mapping）

强度分四档，**只允许同档替换或表内中英等价替换**：

| 档位 | 英文 | 中文 |
|---|---|---|
| 0 必然 | must, shall, establish that | 必然、一定、证明 |
| 1 较强 | indicate, show, demonstrate | 表明、显示、说明 |
| 2 中等 | suggest, imply | 提示、暗示 |
| 3 较弱 | may, might, could, possibly, perhaps | 可能、或许、有望 |

- 禁止升级：might → must、suggest → prove、可能 → 必然。
- 禁止消失：原句有限定词，改后必须有同档或更弱（不允许更强）的限定词。
- 跨语言等价对：may↔可能、might↔可能、indicate↔表明、suggest↔提示、show↔显示。

## 最小编辑原则

1. 一句话里只解决该解决的问题；没有硬错误的句子不动。
2. 改写幅度以"消除错误"为限，不做风格化重写，不换同义词显摆。
3. 术语一律用术语表标准形；术语表没有的领域词保持原文。
4. 数据、单位、引用编号、图表指向、公式一律不碰（占位符已锁定，Agent 也不得改占位符）。
5. 否定范围、因果（cause/lead to）与相关（correlate/associate）的区分保持原样。

## 语域规则（按 task.md 指定文体选择）

- **期刊论文**：第三人称为主，避免 "we believe"，用 "we propose/observe"；避免绝对化（first-ever, perfect, revolutionary）。
- **学位论文**：允许"本文/本章"第一人称复数；语气稳健，避免口语缩写（don't, it's）。
- **基金申请书**：动词前置、突出可行性；避免宣传腔（"必将填补空白"）。
- **审稿回复**：礼貌直接，逐条对应；不用 "obviously, clearly"。
- **英文摘要**：信息密度高，背景一句话带过；避免 "In recent years, with the rapid development of..."。

## 术语表格式（term_table.json）

```json
{"term_table": [
  {"term": "diffusion model", "canonical": "diffusion model", "aliases": ["diffusion models", "扩散模型"],
   "abbr": null, "definition_zh": "扩散模型", "first_form": "diffusion model (扩散模型)"}
]}
```

- 同一概念全篇只允许 canonical 形式出现（单复数按语法需要属正常变化）。
- 缩写首次出现必须展开：全称（缩写）。
