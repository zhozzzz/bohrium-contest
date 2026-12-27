---
name: deep-research-evidence
description: 人机协同的深度研究/证据综合：v1 脚本负责确定性的证据底座（问题拆解、IDF 词面检索、逐字引文、证据矩阵、覆盖/冲突/缺口、回链检查）；Agent 必须亲自读证据与原句，撰写有信息增量的 synthesis.json（总综述、逐子问题结论、冲突机制、空白展开），再用 apply_synthesis.py 回填；apply_synthesis 只更新 result/report 对应文字并保留 10 个报告章节和证据表，check_evidence.py 只读验收。绝不联网补文献、不补造引用或数字、不把推断写成事实；不适用时不得伪造。
---

# 深度研究：证据底座 + Agent 人机协同综述（v4）

**分工**：脚本做确定性的“查、切、算、验”，**你（Agent）做语义综合**。  
v1 的 `run_research.py` 会给你一份可信的证据底座，但它的结论是模板句；拿分靠你在**第 2 步**读完证据后亲手写出有信息增量的综述，不是跑完底座就交差。

## 硬约束（先读）

1. **只综合给定材料**：不联网、不补文献/数字/样本；来源里的样本量、条件、年份、地名照抄。
2. **事实 / 推断分开**：`type=fact` 才可带数字/统计；机制解释写 `inference`，不得把推断写成事实。
3. **冲突不取单边**：有支持也有反对时要并列双方、样本/方法/条件差异与成立边界；不能只挑一方，也不能只写“尚存争议”。
4. **研究空白由覆盖矩阵 no-hit / 单来源 / 冲突未决推出**，不是凭印象；不声称全球完整性/新颖性。
5. **诚实**：来源读取失败、字段缺失、无证据子问题都要留在 uncertainty；底座 `partial` 不得改写成 success。

## 四条工作流（严格按顺序）

### 第 1 步：只跑一次证据底座

先读 `/input/case.json`、`task.md`，确认研究问题、`subquestions`、约束、来源与 `output_contract`；然后：

```bash
SKILL=/skills/weekly-skill
if [ ! -f "$SKILL/scripts/run_research.py" ]; then
  SKILL=$(dirname "$(dirname "$(find /skills -name run_research.py 2>/dev/null | head -1)")")
fi
python3 "$SKILL/scripts/run_research.py" --input /input --out /app/output --work /app/work
```

它会生成骨架和底座：`result.json`、`report.md`、`evidence_matrix.csv`、`search_log.json`、`coverage_matrix.csv`。  
**这一步的 `conclusions` 是模板句，只能作为检索底稿，不能作为最终答案。**

### 第 2 步：Agent 亲自读证据，写 `work/synthesis.json`

打开 `result.json.evidence_matrix`（或 `evidence_matrix.csv`）看每个子问题命中的 `quote`、`locator`、`relation`、`type`、样本/方法/条件；必要时回来源原文上下文。**禁止只读模板结论；禁止把证据原文拼接成综述。**

写 `/app/work/synthesis.json`：

```json
{
  "summary": "Agent 写的总综述：跨子问题的整体判断、主要冲突与边界（不是模板句）",
  "conclusions": [
    {"subquestion_id": "SQ1", "text": "深度分析：方向/大小/关键数值 + 样本或方法差异 + 证据强弱/适用边界", "strength": "conflicting", "evidence_ids": ["E1", "E2"]},
    {"subquestion_id": "SQ2", "text": "…", "strength": "none", "evidence_ids": []}
  ],
  "conflict_notes": "（可选）冲突机制分析：为什么两个结果不同，条件/样本/方法/年份如何解释",
  "research_gaps_prose": "（可选）研究空白展开：由哪一行的 no-hit 推出、还需要什么证据"
}
```

要求：
- **每个子问题都写**一段，不能漏；`text` 要有信息增量（方向、关键数字/条件、样本/方法差异、证据强弱/边界），不能是“综上所述有待进一步研究”。
- `evidence_ids` 必须取自该子问题/底座里的真实证据 id；`strength` 只能用 `consistent / consistent-negative / conflicting / context-only / none`；`none` 必须 `evidence_ids=[]` 并写明“给定来源内无可回链证据，不能回答”。
- 有冲突的子问题用 `conflicting`，并把两边差异写进 `conflict_notes`；不要把证据不足说成“没有争议”。

### 第 3 步：回填一次（用 Agent 稿覆盖模板）

```bash
python3 "$SKILL/scripts/apply_synthesis.py" --out /app/output --input /input \
  --synthesis /app/work/synthesis.json
```

它校验所有 subquestion/evidence id 后，才把 `summary`、每条 `conclusions[].text`、保留/验证后的 `evidence_ids` 回填到 `result.json`；替换 `report.md` 的 `## 6. 综合结论`，追加 `§5` 冲突分析 / `§7` 空白展开；并确保 `result.json.output_contract` 保留 case 原对象。  
**铁律：`apply_synthesis` 之后绝对不要再跑 `run_research.py`**——那会用模板覆盖你刚写好的综述。底座只跑一次。

### 第 4 步：只读验收（失败只改 synthesis 再回填）

```bash
python3 "$SKILL/scripts/check_evidence.py" --out /app/output --input /input
```

必须看到 `CHECK PASS` 且 `check_report.json.ok == true`、`backlink_rate` 正常；它只写 `check_report.json`，**不会改 report/result**。若 FAIL：按报错修 `synthesis.json`，**只重跑第 3 步 `apply_synthesis.py` + 本步 check**；不要重跑底座。最后确认 `result.json.status` 诚实、`output_contract` 原对象及契约字段齐全、`report.md` 10 个 `##` 标题与全部证据 `| eid |` 表行仍在。

## 交付物

`report.md`（10 节：问题拆解/检索/证据矩阵/覆盖/冲突/综合/空白/事实推断/局限/复现）｜`result.json`（含 `output_contract` 原对象、Agent conclusions/summary）｜`evidence_matrix.csv`｜`search_log.json`｜`coverage_matrix.csv`｜`check_report.json`。  
`report.md` 的 §6 应读起来是**你**写的综述（带 `[E#]`），不是“最强证据：…”的模板句。

## 边界

- 检索是词面 IDF + 长度归一化，不是语义检索；no-hit 只表示检索词无命中，不等于领域无研究。
- `relation/type` 是极性词/数字启发式，必须按引文人工复核；`locator` 无页码时只到段落/小节。
- 不联网、不做定量合并、不把推断当事实、不声称完成实验或全球新颖性。  
细节见 `reference.md`；示例见 `examples/`（合成样例，不是官方答案）。
