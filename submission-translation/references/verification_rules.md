# 译文核验规则（verify_translation.py 的规则手册）

所有规则**宁可误报、不瞒报**；每条 issue 必须带段号与可解释细节。

## 1. 数字多重集合（number_missing / number_extra）

- 抽取：`\d+(\.\d+)?` 含科学计数（`3×10^5`、`3e5`、`3×10^{-5}` 归一为同一数值）。
- 比较：源文 vs 译文做多重集合差。题注/公式/文献段跳过（图表编号、公式编号会海量误报）。
- 已知宽容：中文习惯把 "two" 译成 "2" 之类不处理（源文为数字才抽取）；百分比 `5%` 的数字 5 必须保留。

## 2. 计量单位（unit_missing）

- 源文出现的每个单位（nm, MPa, eV, mM, °C, % 等 40+ 种）必须在译文中以原形或映射中文出现：
  `nm→纳米, μm→微米, mm→毫米, cm→厘米, kg→千克, mg→毫克, mL→毫升, μL→微升`；MPa/GPa/kPa/eV/GeV/°C/% 中英同形直接查。
- 数值对必须一起核对（单位在场而数值缺席时数字规则已报）。

## 3. 公式与引用占位符（formula_ref_placeholder / placeholder_extra）

- 翻译前 `protect.py lock` 把公式/引用/图表编号锁定为 ⟦Fn⟧/⟦Rn⟧/⟦En⟧。
- 译文必须**原样包含**每个占位符（枚数一致、形态一致）；缺失或译文多出均报。

## 4. 否定与限定（negation_check → needs_human）

- 英文否定/限定词：no, not, never, without, hardly, barely, rarely, neither, nor, cannot, n't。
- 中文否定词：不、无、未、没有、勿、否、难以、很少、几乎不、缺乏。
- 源文有否定而译文完全没有否定词 → 必报；计数差 ≥ 3 → 报人工确认。此规则只进 needs_human，不自动判错（否定转换可能合法，如 "not uncommon"→"常见"）。

## 5. 术语锁定（term_lock）

- 术语表中 `zh` 非空的条目：源文段出现该 `en`（词边界、忽略大小写）而译文段不含锁定 `zh` → 违例。
- 统计口径：术语一致率 = 1 - 违例出现次数 / 锁定术语总出现次数。

## 6. 未译段（untranslated）

- 任何段缺 `translation` 字段即列入，必须进入 needs_human，禁止静默跳过。

## 六维汇总优先级

`formula_ref_placeholder > term_lock > number > unit > negation_check > untranslated`，
translation_report.md 中按此顺序置顶高危项。
