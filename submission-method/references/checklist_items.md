# 复现清单 8 项（repro_checklist.py 的判定规则）

| 项 | 判定 present 的条件 | 缺失时的动作 |
|---|---|---|
| code | 材料目录含 .py/.sh/.ipynb | 向作者确认仓库地址与 commit |
| env | facts.env 非空（python/torch/cuda/GPU 任一条） | 补 python/torch/cuda 版本与 GPU 型号 |
| data | facts.datasets 非空 | 补数据集名称、版本、splits、预处理 |
| params | facts.params 非空 | 列出 lr/batch/epochs 关键参数与来源文件 |
| seed | facts.seeds 非空 | 写明种子、重复次数与是否确定性 |
| command | facts.runs 中有非 checkpoint 的命令行 | 给出可复制的训练/评测命令 |
| baseline | 恒标 present* | *须人工确认基线版本与算力对齐（同预算对照） |
| artifacts | facts.runs 中有 checkpoint 路径 | 提供权重路径或说明不公开 |

## 追问清单优先级

1. unsupported 数值（疑似编造，最高优先）；
2. 复现清单 missing 项；
3. 正文缺失但材料存在的关键要素（seeds/env/数据集划分）；
4. 限制条件的具体失效场景确认。

## 参数表模板（parameter_table.md）

| 名称 | 取值 | 单位 | 作用对象 | 来源 |
|---|---|---|---|---|
| learning_rate | 1e-4 | — | 优化器（AdamW） | config/train.yaml:12 |
| batch_size | 4 | 样本 | 训练 | run.log:88 |
| seed | 42 | — | 全局 | train.py:34（作者确认） |

规则：单位列没有就写"—"，禁止空着像漏填；来源三选一（文件：行 / 表x / 作者确认）。
