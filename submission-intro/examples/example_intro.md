# 最小调用示例（示意输出，非正式案例结果）

输入：case.json 指向 draft.md（本文）与 refs.bib（8 条文献库）。

```bash
python3 scripts/inventory.py /input/case.json --out work/inventory.json
# → case_id=demo materials=2 bib=8
# 阶段 1-2（模型）：分组 + 四段成稿 → output/intro_related_work.md
python3 scripts/claim_bind.py output/intro_related_work.md --bib work/inventory.json --out work/claims.json
# → claims=14 types={literature: 9, judgment: 2, internal: 2, unbound: 1} unresolved=0 uncited=1
python3 scripts/audit.py output/intro_related_work.md --bib work/inventory.json --claims work/claims.json --out work/audit.json
python3 scripts/contribution_check.py output/intro_related_work.md --inv work/inventory.json --out work/contribution_check.json
```

成稿片段（intro_related_work.md，示意）：

```markdown
## 研究背景
扩散模型在文本到图像生成上已达到照片级真实感 [[C:rombach2022;saharia2022]]，
但对其生成过程的空间控制仍依赖后处理 [[C:hertz2022]]。本文关注的问题是：
如何在**不重新训练基础模型**的前提下注入结构条件——这一问题在
交互式创作中尤为突出，因为重训练成本与模型规模成正比 [[A:作者判断]]。

## 相关工作
### 基于训练注入条件的方法
ControlNet 通过可训练副本注入条件控制并保持原模型冻结 [[C:zhang2023]]，
T2I-Adapter 以更小参数开销达到相近效果 [[C:mou2024]]；两者均假设
条件图与目标域强对齐，在弱对齐场景精度下降 [[C:zhang2023]]。

## 研究空白
上述训练式方法 [[C:zhang2023;mou2024]] 均需为每个条件类型训练专用模块 →
条件类型组合时模块不可叠加 → 本文 C1 的免训练组合框架直接对应该缺口 [[C:zhang2023;mou2024]]。

## 贡献
- C1: 提出免训练的控件组合框架，无需为组合训练新模块 → 证据：第 3 节方法与 Fig. 2 架构图 [[S:fig2]]
- C2: 在 3 种弱对齐条件下验证，FID 不劣于专用训练模型 → 证据：第 4.2 节与 Table 1 [[S:tab1;sec4.2]]
```

核验输出示意：audit.json 报 hollow_opener=0；claim K007（"相关方法很多"）unbound → needs_human；refs.bib 中 ref8 从未被引 → 提示补引或说明。
