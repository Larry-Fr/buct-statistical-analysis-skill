# 统计分析与结果解读 — 参赛 Skill 说明

## 一、好任务

科研数据常有混合单位、技术重复、缺失哨兵、多个时间点和一对多联表。先识别真正的实验单位与有效分母，再按研究问题选择方法。例如，技术复测能帮助估计批内均值，却不能增加独立批次数。对照差异需要同时说明效应大小、区间、实际意义和结论边界。

本 Skill 面向 CSV、TSV、JSON、JSONL 及 SQLite 数据的描述分析、统计推断、回归诊断和结果解读。题面指定的方法、契约、产物与预算优先。实验方案设计、样本量规划与整篇论文写作超出本工具范围。

## 二、好作品

### 使用流程

1. 读取题面和数据字典。`inspect` 识别内嵌或独立契约、输入哈希、编码、候选重复、缺失、单位和 SQLite 表结构。核实主键与匹配关系，再决定聚合和排除规则。
2. 明确比较方向、目标量和独立单位。可导入 `stat_methods.py` 做配对或独立组比较、多组检验、相关、OLS、VIF 和多重校正。`stat_exact.py` 提供独立组 Newcombe-Wilson 风险差区间、精确配对符号检验和按独立单位留一分析。
3. 从原始输入一次计算，按契约生成结果、报告和需要的图表。仅在契约允许时添加来源与变更记录。让分析脚本在干净目录重跑，检查换数据后结论是否随之更新。
4. `audit` 检查常见契约、文件和数据守恒，按可用字段复核 t 检验、Pearson 相关、效应方向及完整 Holm/BH 检验族。审计无法证明联表逻辑、任意复杂 Schema 或研究解读正确。人工核对文字和图表中的单位、分母与判断。

### 文件和运行方式

入口为 `SKILL.md`。交付规则见 `FORMAT.md`，统计假设与边界见 `references/stat_rules.md`。四个 Python 模块位于 `scripts/`，其中 `data_probe.py` 负责输入和契约发现，`stat_kit.py` 是只读命令入口。另含本说明和 `GITHUB_URL.txt`。

Python 3.11 及以上可用标准库运行。部分推断可使用 SciPy，复杂契约可借助 jsonschema，缺少可选库时按支持范围降级。分析脚本如需绘图，应单独确认绘图库可用。容器内按实际挂载路径运行以下命令，两步之间完成分析和交付。

```bash
python3 -B /skills/weekly-skill/scripts/stat_kit.py inspect --input /input/case.json --workdir /app/work
python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input /input/case.json --output /app/output/result.json
```

[公开仓库](https://github.com/Larry-Fr/buct-statistical-analysis-skill)

## 三、好效果与证据边界

### 可复算的统计反例

- 令 X 为 1 到 8，Y 为 1 到 7 后接 100。Kendall τ-b 为 1，双侧精确置换 p 为 2/40320。使用 Pearson 会改变检验结论。
- 同一组 Y 与 9 到 16 比较，算术均值差为 +3.5，位置差为 −8。显式传入 `target="mean"` 保留均值问题，偏态风险仍需解释。
- 大偏移时间戳使用中心化、尺度调整和 QR 拟合。回归测试检验平移后斜率、区间和 R²，截距按原单位还原。
- 两组均无事件时，风险差点估计为零，区间仍反映分母和不确定性。配对符号推断使用有方向的非平局对，全部平局时条件概率不可估计。

### 早期三组独立对照

在六类合成文件任务上，无 Skill、v2 和精简候选版各运行 18 次。每份脚本在原始和变更输入上独立复跑，三组均通过 18/18。主测数值和盲评解读均未拉开差距。计时从读取任务到本地执行结束，中位数依次为 23.64、30.74、28.23 秒。独立脚本限用标准库，任务已明确多数方法。该实验不能证明对强模型有显著净增益，也不能换算为平台分数。

### Historical open-ended comparison before v4

Two synthetic studies left method choice open. A paired materials experiment distinguished evidence of improvement from evidence that a purchasing threshold was met. An observational energy study required a decision for the planned site mix. Each arm used the same input files, model, six shell calls at most and 360 seconds per study.

| Arm | Original and changed replay | Blind review per study | Mean full run time | Total shell calls |
| --- | --- | --- | --- | --- |
| Unaided | 2/2 | 10/10 | 81.81 s | 6 |
| Previous local candidate | 2/2 | 10/10 | 119.37 s | 9 |
| Released v3 | 2/2 | 10/10 | 105.40 s | 8 |

All six scripts updated their estimates and interpretations. The v3 version took less time than the previous local candidate and more than the unaided runs. Model request counts were unavailable. One run per arm per study cannot establish a consistent gain.

For a reproducible audit example, let two databases contain the same table with two and five rows. Identify the second file in `data_hygiene.source_file` and set `table_name` to the literal table name. The audit accepts five rows and flags two regardless of input order. An ambiguous source yields a warning. The audit checks files and selected statistical fields. It cannot validate arbitrary schemas, establish that a query is correct or judge the research conclusion.
