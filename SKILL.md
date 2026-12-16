---
name: scientific-statistical-analysis
description: 科研统计分析与结果解读。处理 CSV、TSV、JSON、SQLite 的描述统计、假设检验、重复测量、相关、回归、效应量、置信区间、多重比较、敏感性分析及可复跑交付。Statistical analysis and interpretation.
---

# 科研统计分析与结果解读

先读 task.md、case.json 和数据字典。题面指定的目标量、方法、output_contract、文件名和预算优先。简单问题直接计算并交付，避免无关检验、额外文件和重复描述。复杂结构查 FORMAT.md，统计方法与边界查 references/stat_rules.md。

## 1. 核对输入与分母

```bash
python3 -B /skills/weekly-skill/scripts/stat_kit.py inspect --input /input/case.json --workdir /app/work
```

本地将路径换成本题目录和 Skill 目录下的 scripts/。读取原文件，不改写或重建数据。记录来源、实际行数和 input_sha256。结合字典核对编码、单位、缺失码、SQLite 类型和表关系。NA、ND、-999 等疑似缺失不能填 0，逗号小数不能直接去逗号。

- 确认一个独立样本是什么。非 ID 列相同只标为候选重复。不同个体的相同值、独立复测应保留。
- 配对按实体键和时点对齐，按方案处理技术重复，说明缺对。联表核对每个键的匹配数、未匹配记录、时间范围和行数变化，避免多算。
- 逐阶段核对原始数、排除原因、有效分母。不同指标缺失口径分开说明。缺少主表或数据损坏时不编造结果。

## 2. 保持统计问题不变

锁定对比方向、单位、预设检验族和实际意义阈值。按设计检查差值或残差的分布、方差齐性和回归共线性。均值差不能用秩位置差替代。主分析保留预设样本，异常值另做敏感性分析。

- 可用成熟库或 scripts/stat_methods.py。独立可交换的小样本秩相关可用 correlation_test(x, y, method="spearman")，n≤9 按 |ρ| 枚举含并列的置换。重复测量需按设计限制置换。
- 多组事后比较与跨指标校正分开。adjust_pvalues 支持 holm、bh、bonferroni。只在定义的检验族内校正，单一预设检验无需重复校正。

### Answer the research question in the requested language

Lead with the decision the evidence supports. Name the comparison, time point and independent n. Give the signed effect in its original unit and an interval for that same quantity, or explain why it cannot be estimated.

Compare the interval with both the null and any stated practical threshold. An improvement can be credible while its value remains uncertain. Without a threshold, describe the scale. Match causal language to the design.

If exclusions, weighting or multiplicity matter, show the relevant estimates or adjusted evidence side by side and say which decision changes. Link the main claim to the source table and fields, the selection rule and a result key or calculation. Use the requested format, without extra sections or files.

## 3. 一次计算，生成全部交付

脚本从原文件计算，用同一结果生成 JSON、报告和所需图表。排除数、方向、区间、显著项名称和阈值判断都由数据驱动。固定随机种子 42。独立复跑不得依赖旧输出、临时目录或未随交付提供的库。需要图表时使用无界面后端，标明单位、n 和误差棒口径。

按契约写 /app/output/result.json 与指定产物，路径相对结果文件解析，不复制 Schema 关键字。没有定制契约时按 FORMAT.md 提供统计结果、报告、复跑脚本、sources 与 change_records。用干净目录复跑，核对关键数字与文字。

## 4. 只读验收

```bash
python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input /input/case.json --output /app/output/result.json
```

检查脚本不能代替科学复核。对错误局部修补并复验，最多两轮，保留已有合法产物。完成才用 success，局部受阻用 partial，主分析无法进行用 needs_review，具体说明 limits 或 uncertainty。
