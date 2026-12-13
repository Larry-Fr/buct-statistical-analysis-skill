---
name: scientific-statistical-analysis
description: 科研统计分析与结果解读 Skill（Statistical Analysis & Interpretation）。适用于 CSV/TSV/JSON/SQLite 科研数据集的缺失与异常治理、重复记录去重、正态性与方差齐性假设检验、参数/非参数推断统计路由、多重比较校正、效应量与 95% 置信区间计算、图表选择及可复跑代码与结构化科学解读交付。触发词：统计分析、结果解读、描述统计、推断统计、假设检验、效应量、置信区间、多重比较、SQLite 科研数据、statistical analysis、hypothesis testing、effect size、confidence interval。
---

# 科研统计分析与结果解读（Statistical Analysis & Interpretation）

## 一、核心防错红线

1. **严禁记忆套数或调用内置数据集**：必须 100% 现场读取 `/input/` 真实文件或 SQLite 数据库并记录 `input_sha256` 与实际行数；禁止使用 `sklearn`/`seaborn` 内置样本或凭记忆补写数值。
2. **缺失、异常与重复透明治理**：严禁将 `NA`/`-999`/`ND`/空串当 `0` 参与计算或静默整行删除；必须输出 `n_raw / n_removed / n_missing / n_valid`，均值±SD 与中位数(IQR)双口径并列，并在有异常值时补充敏感性对比。
3. **先验假设、匹配效应量与多重比较校正**：必须先检正态性与方差齐性再路由检验方法，严禁 ≥3 组直接套用未校正两样本 t 检验；每项主检验必须绑定效应量与 95% CI，多组两两比较/多指标检验必须执行校正（Holm / BH-FDR / Tukey / Games-Howell）。
4. **区分统计显著与实际意义，诚实降级**：严禁把 `p < 0.05` 夸大为“证明有效/因果”，严禁把 95% CI 误读为个体取值范围；`audit` 修复上限 `2` 轮，遇客观阻塞按 `FORMAT.md` 置 `"partial"` 或 `"needs_review"` 并写明 `limits`/`uncertainty`，绝不清空已有磁盘产物。

## 二、关键路径与状态对照

| 项 | 容器默认约定（支持本地回退） | 关键要求 |
| :--- | :--- | :--- |
| Skill 入口 | `/skills/weekly-skill`（回退相对路径 `scripts/stat_kit.py`） | 含 `SKILL.md`、`FORMAT.md`、`references/stat_rules.md` |
| 输入与工作区 | `/input/case.json` + `task.md` → `/app/work` | 动态探测 CSV/JSON/SQLite 与数据字典，严禁修改输入 |
| 最终交付 | `/app/output/result.json` 及契约声明产物 | 相对路径优先相对 `result.json` 所在父目录解析 |
| `status` 三态 | `"success"` / `"partial"` / `"needs_review"` | 非 `"success"` 必填非空 `limits` 或 `uncertainty` |

## 三、四步三段式确定性流水线

### Step 1：探底与数据健康画像（`inspect`）
- **01 交付要求**：运行探底命令（无 `/skills/weekly-skill` 挂载时回退 `scripts/stat_kit.py`）：
  ```bash
  python3 -B /skills/weekly-skill/scripts/stat_kit.py inspect --input /input/case.json --workdir /app/work
  ```
  解析 `case_id`、四态 `output_contract`、CSV/TSV/JSON/SQLite 表结构、缺失哨兵比例、重复行、IQR 异常值、零方差列、小样本组（`n<3`）及可用科学库。
- **02 事实边界**：未探底前严禁假设编码、分隔符、SQLite 表名或字段单位；严禁修改输入数据。
- **03 异常处理**：退出码为 `1`（`case.json` 缺失或损坏）或检测到损坏 SQLite/缺失主表时，停止分析并按 `FORMAT.md` 诚实置 `"needs_review"` 落盘。

### Step 2：契约锁定与统计方案对齐
- **01 交付要求**：完整读取同目录 `FORMAT.md` 与 `references/stat_rules.md`，锁定：`output_contract` 必填键与自定义文件名（100% 优先服从）、清洗与单位规则、假设检验路由、匹配效应量、95% CI 与多重比较校正方法及图表选择建议。
- **02 事实边界**：严禁将 `$schema`/`properties`/`required`/`allOf` 等元关键字写入 `result.json`；单位未定义或组别不足时禁止强行参数检验。
- **03 异常处理**：遇零方差列、小样本（`n<3`）或严重违背假设，按 `references/stat_rules.md` 切换非参数/精确检验或降级标注人工确认。

### Step 3：确定性统计计算与可复现落盘
- **01 交付要求**：优先调用环境 `scientific-python`（缺失时用纯标准库回退）编写并运行固定随机种子（`seed=42`）的可复跑脚本，在 `/app/output/` 交付：`statistical_results.json`（含 `data_hygiene`、`descriptive_stats`、`assumption_checks`、`hypothesis_tests`、`effect_sizes`、`confidence_intervals`、`multiple_comparison`、`chart_recommendations`、`reproducibility`）、`analysis_report.md`、`reproducible_analysis.py`（及契约要求的图表文件），汇总写全 `result.json`。
- **02 事实边界**：`n_raw - n_removed == n_after_dedup` 与 `n_valid + n_missing == n_after_dedup` 必须算术自洽；所有计算结果必须来自脚本真实输出；标量 `0` 与 `False` 绝不判空。
- **03 异常处理**：对无法执行检验的指标或失败 SQL 查询，在 `statistical_results.json` 与报告中保留原始统计摘要并记录限制，不填造 `p` 值。

### Step 4：硬审计与科学语义复核（`audit`）
- **01 交付要求**：运行只读审计命令：
  ```bash
  python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input <case.json> --output <result.json>
  ```
  退出码为 `0` 后，逐条完成 `FORMAT.md` 第六节 **6 项科学语义复核** 即可交付。
- **02 事实边界**：仅依据 `audit` 报告与磁盘真实文件下结论；严禁清空已有合法产物；存在 `[ERROR]` 时严禁标 `"success"`。
- **03 异常处理**：退出码为 `1` 时仅针对 `[ERROR]` 局部修补并重跑 `audit`（上限 **2 轮**）；仍受客观阻塞时诚实置 `"partial"` 或 `"needs_review"` 并写明 `limits` 与 `uncertainty` 后交付。
