# FORMAT.md — 输出契约、交付结构与科学语义复核规范

本文档定义「统计分析与结果解读」Skill 的异构 `output_contract` 适配规则、标准交付物 Schema、最小调用示例、适用边界、`status` 判定表及 6 项科学语义复核清单。

---

## 一、异构 `output_contract` 适配与命名优先原则

构建 `/app/output/result.json` 前，必须以 `stat_kit.py inspect` 解析出的 `output_contract` 为唯一结构基准：

1. **四态契约解析规则**：
   - `json_schema`：提取展开后的业务必填键（支持 `required`、`properties`、`allOf` 浅层合并）；若无 `required` 则提取非元关键字属性名。
   - `list`：直接将字符串列表视为 `result.json` 必填字段名。
   - `dict`：提取非元关键字的业务键名及其期望类型/路径。
   - `none`：未显式声明契约时，默认要求 `case_id`、`status`、`statistical_results`、`analysis_report`、`reproducible_analysis`、`sources`。
2. **零 Schema 污染禁令**：严禁将 `$schema`、`properties`、`required`、`allOf`、`items`、`additionalProperties` 等 JSON Schema 元关键字写入 `result.json`。
3. **命名 100% 优先原则**：若 `output_contract` 或 `task.md` 指定了特定键名或文件名（如 `stats_file`、`report_md`、`cleaning_summary`、`plots`），**100% 优先服从案例指定命名**；未指定时使用第二节默认结构。
4. **相对路径与零清空铁律**：相对路径优先相对 `result.json` 所在父目录解析，回退 `cwd`；标量 `0` 与 `False` 均属于有效非空值；已在磁盘真实生成的合法文件，任何情况下严禁清空为 `null` 或 `[]`。

---

## 二、默认交付结构与最小 Schema

### 1. 入口清单：`result.json`
包含 `case_id`、`status`（`"success" | "partial" | "needs_review"`）、`sources`（输入文件与 SHA-256 摘要）、`limits`（列表）、`uncertainty`（列表）、`analysis_summary`（简明核心结论），以及各交付产物路径（`statistical_results`、`analysis_report`、`reproducible_analysis` 及可选图表路径）。

### 2. 结构化统计结果：`statistical_results.json`
- `data_hygiene`：`table_name`、`n_raw`、`n_removed`、`n_after_dedup`、`n_missing`、`n_valid`、`missing_handling`（严禁出现 `fill_zero`/`impute_zero`）、`outlier_summary`（IQR/MAD 异常点数与处理策略）、`unit_standardization`。
- `descriptive_stats`：按变量/分组输出 `n`、`missing`、`mean`、`sd`、`median`、`q1`、`q3`、`iqr`、`min`、`max`、`unit`、`skewness`。
- `assumption_checks`：逐项记录正态性检验（如 Shapiro-Wilk `statistic`、`p_value`、`passed`）与方差齐性检验（如 Levene `statistic`、`p_value`、`passed`）及样本量/设计结构判断。
- `hypothesis_tests`：每条包含 `comparison`、`group_count`、`method`、`statistic`、`df`（或 `df1`/`df2`）、`p_value`、`p_adj`（若适用）、`correction_method`、`assumption_checks`（或引用顶层）、`effect_size`（含 `metric`、`value`、`magnitude`）、`ci_low`、`ci_high`、`ci_level`（默认 `0.95`）。
- `effect_sizes` & `confidence_intervals`：与 `hypothesis_tests` 一一对应，保证 `ci_low <= estimate <= ci_high`。
- `multiple_comparison`：`family_size`、`method`（如 `Holm-Bonferroni` / `Benjamini-Hochberg FDR` / `Tukey HSD` / `Games-Howell`）、`pairwise_results`。
- `chart_recommendations`：推荐图表类型（如 `boxplot_with_jitter`、`scatter_with_ci`、`qq_plot`）、坐标轴单位、`n` 标注与误差棒口径（`SD` / `95% CI` / `IQR`）。
- `reproducibility`：`python_version`、`packages`、`random_seed`（`42`）、`input_sha256`、`sql_queries`（若为 SQLite）、`reproducible_command`。

### 3. 人类可读解读：`analysis_report.md`
必须依次包含：1) 数据来源与质量口径（缺失/异常/重复前后 `n` 与单位）；2) 描述统计（均值±SD 与中位数[IQR] 双口径）；3) 假设检验与方法选择依据；4) 推断结果、效应量与 95% CI 解读（明确区分统计显著与实际意义，禁止因果外推）；5) 图表建议与误差棒口径；6) 适用边界、剩余不确定性与需人工确认项。

### 4. 可复跑脚本：`reproducible_analysis.py`
独立运行脚本，固定 `seed=42`，包含完整 SQL 查询或文件读取逻辑、环境版本记录与输入路径参数。

---

## 三、最小合法样例与端到端调用示例

> **【示意输出，非正式案例结果】**：以下脱敏样例仅用于展示契约格式与调用流程，不代表任何官方真实考题或评测得分。

### 最小合法 `result.json` 样例
```json
{
  "case_id": "demo-stat-01",
  "status": "success",
  "statistical_results": "statistical_results.json",
  "analysis_report": "analysis_report.md",
  "reproducible_analysis": "reproducible_analysis.py",
  "sources": ["experiment.sqlite (sha256: ab12cd34...)"],
  "limits": [],
  "uncertainty": []
}
```

### 最小端到端调用流程
```bash
# Step 1: 探底输入文件、SQLite 表结构与 output_contract
python3 -B /skills/weekly-skill/scripts/stat_kit.py inspect --input /input/case.json --workdir /app/work

# Step 3: 运行原生 Python/scientific-python 分析脚本生成结果到 /app/output/
python3 -B /app/output/reproducible_analysis.py --input /input/case.json --output /app/output

# Step 4: 执行只读 Check 1-8 硬审计
python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input /input/case.json --output /app/output/result.json
```

---

## 四、适用边界与 `status` 三态判定

- **适用范围**：实验记录、临床随访表、材料/理化表、SQLite 科研数据库的清洗治理、描述统计、假设检验与方法路由、效应量与 95% CI 计算、多重比较校正及科学解读。
- **明确不适用**：实验方案设计、先验样本量/检验效能估算、整篇论文撰写润色、因果推断建模（如无随机化前提下的工具变量/孟德尔随机化）及数据库运维管理。

| `status` | 触发条件 | 必填附加字段 |
| :--- | :--- | :--- |
| `"success"` | `audit` 退出码 `0`、主分析与假设/效应量/CI/校正完整、无阻塞性输入缺陷 | `sources` 非空 |
| `"partial"` | 存在局部阻塞（如某列高缺失 `>50%`、部分组 `n<3` 仅能报描述统计、缺图表渲染器），但其余主体分析已真实完成 | 非空 `limits` 与 `uncertainty` |
| `"needs_review"` | 致命阻塞（`case.json` 缺失、SQLite 损坏、必需表缺失、全列缺失或零方差无法统计） | 非空 `limits` 与 `uncertainty` |

---

## 五、科学语义复核清单（`audit` 通过后逐项确认）

1. **口径溯源**：`n_raw`、去重数、缺失数、有效样本数在 `statistical_results.json`、`analysis_report.md` 与输入探底之间 100% 一致，未把 `NA`/`-999`/`ND` 当 `0`。
2. **方法与设计匹配**：独立 vs 配对、2 组 vs ≥3 组、正态/齐性结果与最终选用的检验方法（及事后校正）逻辑自洽。
3. **效应量与区间一致性**：所有 95% CI 均围绕点估计且方向与检验结论一致，无 `p_adj < p_value`。
4. **显著性 vs 实际意义**：大样本下微弱差异（`p < 0.05` 但效应量极小）已明确提示实际意义有限；小样本不显著已提示检验效能受限。
5. **反因果与防误读**：报告中无“证明有效/因果成立”等越界断言，且未把置信区间解释为“95% 的个体取值范围”。
6. **单位与图表规范**：数值均带原始/标准化单位，推荐图表的误差棒口径（SD / 95% CI / IQR）与数据类型匹配。
