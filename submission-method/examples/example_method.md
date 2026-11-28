# 最小调用示例（示意输出，非正式案例结果）

材料目录含：train.py、config/train.yaml、run.log、notes.md。

```bash
python3 scripts/collect_facts.py materials/ --out work/facts.json
# → {'params': 12, 'env': 3, 'seeds': 2, 'datasets': 2, 'metrics': 5, 'runs': 3, 'files': 6}
# 阶段 1-2（模型）：按 section_plan.md 成稿 → output/method_experiment.md
python3 scripts/align_draft.py output/method_experiment.md work/facts.json --out work/align.json
# → {'claims': 21, 'aligned': 17, 'unsupported': 3, 'missing': 1}
python3 scripts/repro_checklist.py work/facts.json work/align.json --out work/checklist.json
# → items=8 missing=1（baseline 需人工确认）
```

成稿片段（示意）：

```markdown
## 4.1 实验设置
全部实验在单张 NVIDIA A100 80GB 上进行（run.log:3）；
使用 PyTorch 2.1 与 CUDA 12.1（run.log:4）。
每个配置以 3 个随机种子重复（种子 42/3407/2023，train.py:34）（作者确认）。

## 3.2 训练
我们以学习率 1e-4（config/train.yaml:12）训练 50 个 epoch
（config/train.yaml:7），批大小 4（run.log:88）。
```

追问清单片段（questions_for_author.md，示意）：

```markdown
## 疑似补写（正文有、材料无）
- 第 30 行 "batch size 设为 8"：材料中 batch_size = 4（run.log:88），请确认。
## 材料有而正文未写
- seeds：材料中有 2 条（train.py:34），正文 4.1 只写了重复次数。
## 复现清单缺项
- baseline：请提供基线版本与其算力预算，确认同预算对照。
```
