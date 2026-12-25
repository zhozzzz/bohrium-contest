# deck diff（合成“生成+编辑”案例，非正式案例结果）


- old: `/app/output\slides.pptx`（8 页）
- new: `/app/output\slides_v2.pptx`（7 页）
- 变更页: 5，变更字段: 14，页数差: -1

## slide 3
- **claim**: "Synthetic Layout Adaptation for Academic Slides Abstract We propose a synthetic layout adaptation method for academic" → "8 分钟汇报路线：问题—方法—结果—局限"
- **notes**: "先把这句话念出来，然后用自己的话问一句：作者想解决的核心困难是什么。" → "先告诉大家这是 8 分钟的短汇报，路线只走四段，不展开细节。"

## slide 4
- **title**: "方法：Method" → "关键结果"
- **claim**: "We rebuild each slide from a structured outline and keep the target master unchanged." → "布局保真度达到 92.4%，返工率降低 63.0%。"
- **notes**: "先讲这一步在整条流水线里的位置，再念关键句；不要展开公式，等提问再翻原文。" → "先报结果再解释口径：这个数字是在什么设置下得到的、跟谁比；不要外推原文没做的实验。"
- **evidence**: "Section 2 p3" → "p4"

## slide 5
- **title**: "关键结果" → "方法：Method"
- **claim**: "2 Method Our approach scores the placeholder types of every target layout before placing a page." → "We rebuild each slide from a structured outline and keep the target master unchanged."
- **notes**: "先报结果再解释口径：这个数字是在什么设置下得到的、跟谁比；不要外推原文没做的实验。" → "先讲这一步在整条流水线里的位置，再念关键句；不要展开公式，等提问再翻原文。"
- **evidence**: "p3" → "Section 2 p3"

## slide 6
- **title**: "关键结果" → "关键结果（改写）"
- **claim**: "3 Results The method achieves 92.4% layout fidelity on 18 synthetic decks." → "2 Method Our approach scores the placeholder types of every target layout before placing a page."
- **evidence**: "p4" → "p3"

## slide 8
- **<slide>**: "removed" → null

未变页: 1, 2, 7