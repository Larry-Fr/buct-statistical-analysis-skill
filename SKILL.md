---
name: scientific-statistical-analysis
description: 科研统计分析与结果解读。处理 CSV、TSV、JSON、SQLite 的描述统计、假设检验、重复测量、相关、回归、效应量、置信区间、多重比较、敏感性分析及可复跑交付。Statistical analysis and interpretation.
---

# 科研统计分析与结果解读

先读 task.md、case.json、指定的契约文件和数据字典。没有内嵌契约时，检查同目录的 output_contract.json。题面指定的目标量、方法、output_contract、文件名和预算优先。简单问题直接计算并交付，避免无关检验、额外文件和重复描述。复杂结构查 FORMAT.md，统计方法与边界查 references/stat_rules.md。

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

若复跑时仍有 Skill，优先复用已匹配题意的函数，省去手写置换、区间反演和矩阵求解。独立交付时确保依赖可用。以下示例从任务目录运行，按实际挂载位置修改路径。

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path("skill/scripts").resolve()))  # 或 /skills/weekly-skill/scripts
import stat_methods, stat_exact
```

按契约选取返回字段。效应与区间常用 `estimate, ci_low, ci_high`，检验查 `p_value, p_method`。遇到空值先读 `note`，保留不可估计的原因。

- `stat_methods.two_group_test(a, b, target="mean")` 估计 A−B，独立组默认 Welch，加 `paired=True` 使用配对差。小样本强偏态需说明近似的局限。已指定方法可传 `method="student_t"` 等，避免让自动路由改变目标。
- `target="location"` 给出位置差，`"median"` 只做中位数点估计，独立组 `"rank"` 估计 A 胜过 B 的概率，平局计半。核对 estimate_metric 与区间单位。
- `stat_methods.correlation_test(x,y,method="kendall")` 给出 τ-b。Kendall 和 Spearman 在 n≤9 时按绝对统计量计算精确置换 p，含并列。前提是观察对可交换，重复测量需按设计限制置换。
- 时间戳、坐标等有大偏移量时，可用 `stat_methods.ols_regression(X,y)`。X 每行一个样本，无需截距列，`coefficients` 首项为截距，其后各项的 `beta` 为原单位斜率。核对区间、VIF、残差与样本量。
- 频数必须是非负整数。抽样权重按抽样设计处理。独立组二分类用 `stat_exact.risk_difference(事件数A,总数A,事件数B,总数B)`，返回 A−B 与 Newcombe-Wilson 区间，含零事件。
- `stat_exact.paired_sign(a,b)` 给出 A>B 在非平局对中的比例、精确双侧 p 和 Clopper-Pearson 区间。已有配对差值时与等长零向量比较。交代有效分母 `n_nonzero`、缺对、正差、负差与平局数。
- 怀疑单个单位改变结论时，可用 `stat_exact.leave_one_out(单位字典, 分析函数, threshold=阈值)`。回调接收剩余单位值列表，返回 estimate 和可选 p_value。整对或整簇留出，主分析保留全部合格样本。
- 多组事后比较与跨指标校正分开。`stat_methods.adjust_pvalues` 支持 holm、bh、bonferroni。预设族有无法检验的项目时，按方案保留位置，展示时标记不可检验。

### 回答研究问题

用题目要求的语言先回答能做出什么判断。说明比较对象、时间点、独立样本数，给出有方向的效应量、单位及同一目标量的区间。缺少可靠区间时交代理由。

将区间与无效值、实际意义阈值分别比较。即使改善有统计证据，收益也可能不足以支持采购或推广。因果表述需符合研究设计。

若排除、权重或多重校正影响判断，并列关键数字说明哪项结论改变。让主张能追溯至来源表、字段、筛选规则和计算结果。

## 3. 一次计算，生成全部交付

脚本从原文件计算，用同一结果生成 JSON、报告和所需图表。排除数、方向、区间、显著项名称和阈值判断都由数据驱动。固定随机种子 42。独立复跑不得依赖旧输出、临时目录或未随交付提供的库。需要图表时使用无界面后端，标明单位、n 和误差棒口径。

按契约写 /app/output/result.json 与指定产物，路径相对结果文件解析，不复制 Schema 关键字。没有定制契约时按 FORMAT.md 提供统计结果、报告、复跑脚本、sources 与 change_records。用干净目录复跑，核对关键数字与文字。

## 4. 只读验收

```bash
python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input /input/case.json --output /app/output/result.json
```

审计复核明确的统计量、双侧概率、效应方向与完整校正族。遇到复杂契约或信息不足，回查原始要求与计算。人工核对图表、文字和 JSON 中的分母、方向和阈值判断。局部修补并复验，最多两轮。

按题面填写状态值，封闭契约不追加未声明字段。无定制契约时，完成用 success，局部受阻用 partial，主分析无法进行用 needs_review，并说明限制。
