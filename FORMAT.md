# FORMAT.md — 输出契约、交付结构与科学语义复核规范

本文档定义「统计分析与结果解读」Skill 的异构 `output_contract` 适配规则、默认回退交付 Schema、SQLite 与图表规范、最小调用示例、适用边界、`status` 判定表及第五节科学语义复核清单。

---

## 一、异构 `output_contract` 适配与命名优先原则

构建 `/app/output/result.json` 前，必须以 `stat_kit.py inspect` 解析出的 `output_contract` 为唯一结构基准：

1. **四态契约解析规则**：
   - `json_schema`：提取展开后的业务必填键（支持 `required`、`properties`、`allOf` 浅层合并）；若无 `required` 则提取非元关键字属性名。
   - `list`：直接将字符串列表视为 `result.json` 必填字段名。
   - `dict`：提取非元关键字的业务键名及其期望类型/路径。
   - `none`：未显式声明契约时，默认要求 `case_id`、`status`、`statistical_results`、`analysis_report`、`reproducible_analysis`、`sources`、`change_records`。
2. **零 Schema 污染禁令**：严禁将 `$schema`、`properties`、`required`、`allOf`、`items`、`additionalProperties` 等 JSON Schema 元关键字写入 `result.json`。
3. **命名与结构 100% 优先原则**：`output_contract`（及 `task.md` 约定）的键名、路径或内嵌结构拥有 **100% 优先级**（如 `stats_file`、`report_md`、`cleaning_summary`、`plots` 等自定义键，或直接将统计结果字典内嵌在 `result.json` 中）；**仅当 `output_contract` 未规定自定义键名或输出结构时，才回退使用第二节的默认参考 Schema**。
4. **相对路径与零清空铁律**：相对路径优先相对 `result.json` 所在父目录解析，回退 `cwd`；标量 `0` 与 `False` 均属于有效非空值；已在磁盘真实生成的合法文件，任何情况下严禁清空为 `null` 或 `[]`。

---

## 二、默认回退交付结构与规范（无定制契约时适用）

> 本节为 `output_contract` 未指定自定义结构时的**默认回退参考结构**；既支持将 `statistical_results` 作为独立 JSON 文件路径引用，也支持作为内嵌 `dict` 直接写入 `result.json`。

### 1. 入口清单：`result.json`
包含：
- `case_id`、`status`（`"success" | "partial" | "needs_review"`）
- `sources`（输入文件列表与 SHA-256 摘要）
- `change_records`（**数据修改记录列表**，透明记录清洗、去重、过滤、单位换算及类型转换操作，每条建议含 `step`、`action`、`target`、`rule`、`affected_rows`、`reason`；若原表无需任何修改，可记为 `[{"action": "no_modification", "reason": "input_clean"}]` 或空列表 `[]` 并在摘要说明）
- `limits`（列表）、`uncertainty`（列表）、`analysis_summary`（简明核心结论）
- 各交付产物路径或内嵌对象（默认：`statistical_results`、`analysis_report`、`reproducible_analysis`，以及已生成的图表路径如 `charts`/`plots`）

### 2. 结构化统计结果：`statistical_results.json`（或内嵌字典）
- `data_hygiene`：`table_name`（SQLite 多表时必填主分析表名或 `JOIN` 逻辑名）、`filter_rule`（若有条件筛选须声明）、`n_raw`、`n_removed`、`non_id_duplicate_rows`（排除主键/ID 列后的真实重复行数）、`n_after_dedup`、`n_missing`、`n_valid`、`missing_handling`（严禁出现 `fill_zero`/`impute_zero`）、`outlier_summary`（IQR/MAD 异常点数与敏感性策略）、`unit_standardization`、`type_affinity_notes`（如存在 SQLite 存储亲和性错位时记录）。
- `descriptive_stats`：按变量/分组输出 `n`、`missing`、`mean`、`sd`、`median`、`q1`、`q3`、`iqr`、`min`、`max`、`unit`、`skewness`。
- `assumption_checks`：逐项记录正态性检验（Shapiro-Wilk 或 Jarque-Bera `statistic`、`p_value`、`passed`、`engine`、`note`）与方差齐性检验（Brown-Forsythe Levene `statistic`、`p_value`、`passed`、`engine`）及样本量/设计结构判断。
- `hypothesis_tests`：每条包含 `comparison`、`group_count`、`method`、`statistic`、`df`（或 `df1`/`df2`）、`p_value`、`p_adj`（若适用）、`correction_method`、`assumption_checks`（或引用顶层）、`effect_size`（含 `metric`、`value`、`magnitude`）、`ci_low`、`ci_high`、`ci_level`（默认 `0.95`）。
- `regression_models`（当存在多元回归/预测任务时）：`r2`、`adj_r2`、`f_stat`、`df1`、`df2`、`p_value`、`coefficients`（含估计值、`se`、`t_stat`、`p_value`、`ci_low`、`ci_high`）、`vif`（含 `collinear` 标记，若 `VIF >= 10` 或 $R_j^2 \ge 1-10^{-12}$ 显式警示）、`residual_normality`。
- `effect_sizes` & `confidence_intervals`：与 `hypothesis_tests` 一一对应，保证 `ci_low <= estimate <= ci_high` 且无 `NaN`/`Inf`。
- `multiple_comparison`：`family_size`、`method`（涵盖组内两两事后校正 `Tukey HSD` / `Games-Howell` / `Dunn + Holm` 及跨指标 `Benjamini-Hochberg FDR` / `Holm-Bonferroni` 双层策略）、`pairwise_results`。
- `chart_recommendations`：推荐与已生成的图表类型（如 `boxplot_with_jitter`、`scatter_with_ci`、`residual_plot`）、图表文件路径（如有生成）、坐标轴单位、`n` 标注与误差棒口径（`SD` / `95% CI` / `IQR`）。
- `reproducibility`：`python_version`、`packages`、`random_seed`（`42`）、`input_sha256`、`sql_queries`（SQLite 查询及 `JOIN` 逻辑必填）、`reproducible_command`。

### 3. 人类可读解读：`analysis_report.md`
必须依次包含：1) 数据来源、多表关联与质量口径（含 `change_records` 变更摘要、清洗前后 `n` 与单位）；2) 描述统计（均值±SD 与中位数[IQR] 双口径）；3) 假设检验与方法选择依据（含回归 VIF 与残差检查）；4) 推断结果、效应量、95% CI 与双层校正解读（明确区分统计显著与实际意义，禁止因果外推）；5) 图表说明与误差棒口径；6) 适用边界、剩余不确定性与需人工确认项。

### 4. 可复跑脚本：`reproducible_analysis.py`
独立运行脚本，固定 `seed=42`，包含完整文件读取或 `sqlite3` SQL 查询逻辑、可选导入 `stat_methods.py`（或调用 `scipy`/`numpy`/`statsmodels`）、环境版本记录与 CLI 参数；必须通过 `ast.parse` 语法审计并实际复跑输出。

### 5. SQLite 多表处理与图表生成规范
- **SQLite 多表、存储亲和性与 PK 排除去重**：
  1. **主表与 `JOIN` 对齐**：面对多表 SQLite（如实验主表 + `dict`/`dictionary`/`metadata`/`glossary`/`lookup` 辅表），应在 `data_hygiene.table_name` 明确分析表名；若需跨表 `JOIN` 或过滤行，必须在 `reproducibility.sql_queries` 声明 SQL 并填写 `data_hygiene.filter_rule`。
  2. **PK/ID 排除去重**：检测重复样本时，必须排除 `pk=True` 主键列与 `id`/`*_id` 代理标识列（若无非 ID 列则跳过），分别核实全列重复与 `non_id_duplicate_rows`，防止自增主键掩盖真实重复观测。
  3. **存储亲和性陷阱**：警惕声明为 `TEXT` 实存数值或带单位字符串（如 `"12.5 mg/L"`）以及数值列混入非缺失文本的亲和性错位；执行可逆解析并在 `change_records` 留痕，遇无法唯一换算的混合单位禁止猜倍率。
- **图表主动生成与无视觉确定性校验**：
  1. **生成条件与绘图参数**：当任务包含组间对比、分布展示、相关性/回归趋势或契约要求图表，且运行环境含 `matplotlib` 时，必须在脚本开头设置非交互后端 `matplotlib.use("Agg")`，保存 `dpi >= 150` 的 `.png` / `.svg` / `.pdf` 图表。
  2. **图面标注规范**：每张图表须在坐标轴/标题/图注中写清物理单位、各组有效样本量 `n` 以及误差棒或箱体定义（`SD`、`95% CI` 或 `Median & IQR`）。
  3. **禁止纯文本“肉眼看图”**：在纯文本推理环境中，严禁要求模型“打开并肉眼查看 PNG”；图表有效性统一由 `stat_kit.py audit` 对 `.png`（魔数 `\x89PNG\r\n\x1a\n` + `IHDR` 宽高 `> 0` + 字节 `>= 256`）、`.svg`（含 `<svg`）或 `.pdf`（含 `%PDF`）进行确定性审计。

---

## 三、最小合法样例与端到端调用示例

> **【示意输出，非正式案例结果】**：以下脱敏样例仅用于展示默认回退结构、修改记录与调用流程，不代表任何官方真实考题或评测得分；若赛题 `output_contract` 指定了其他键名或内嵌字典结构，须 100% 以 `output_contract` 为准。

### 最小合法 `result.json` 样例（含 `change_records`）
```json
{
  "case_id": "demo-stat-01",
  "status": "success",
  "statistical_results": "statistical_results.json",
  "analysis_report": "analysis_report.md",
  "reproducible_analysis": "reproducible_analysis.py",
  "sources": ["experiment.sqlite (sha256: ab12cd34...)"],
  "change_records": [
    {
      "step": "dedup_and_clean",
      "action": "remove_non_id_duplicates",
      "target": "measurements",
      "rule": "exclude_pk_id_columns",
      "affected_rows": 2,
      "reason": "removed exact duplicate records across measurement columns"
    },
    {
      "step": "missing_normalization",
      "action": "parse_sentinel_to_null",
      "target": "measurements.strength_mpa",
      "rule": "sentinel_tokens_to_NA_not_zero",
      "affected_rows": 3,
      "reason": "converted '-999' and 'ND' to missing without zero-imputation"
    }
  ],
  "limits": [],
  "uncertainty": []
}
```

### 最小端到端调用流程
```bash
# Step 1: 探底输入文件、SQLite 多表/存储亲和性与 output_contract
python3 -B /skills/weekly-skill/scripts/stat_kit.py inspect --input /input/case.json --workdir /app/work

# Step 3: 运行可复跑分析脚本（可按需导入 /skills/weekly-skill/scripts/stat_methods.py）
python3 -B /app/output/reproducible_analysis.py --input /input/case.json --output /app/output

# Step 4: 执行只读 Check 1-8、AST 与图表确定性审计
python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input /input/case.json --output /app/output/result.json
```

---

## 四、适用边界与 `status` 三态判定

- **适用范围**：实验记录、临床随访表、材料/理化表、多表 SQLite 科研数据库的清洗治理、描述统计、假设检验与方法路由、多元 OLS 回归与 VIF 诊断、效应量与 95% CI 计算、双层多重比较校正、图表生成及科学解读。
- **明确不适用**：实验方案设计、先验样本量/检验效能估算、整篇论文撰写润色、因果推断建模（如无随机化前提下的工具变量/孟德尔随机化）及数据库运维管理。

| `status` | 触发条件 | 必填附加字段 |
| :--- | :--- | :--- |
| `"success"` | `audit` 退出码 `0`、主分析与假设/效应量/CI/校正完整、无阻塞性输入缺陷 | `sources` 非空 |
| `"partial"` | 存在局部阻塞（如某列高缺失 `>50%`、部分组 `n<3` 仅能报描述统计、严重共线性或缺图表渲染器），但其余主体分析已真实完成 | 非空 `limits` 与 `uncertainty` |
| `"needs_review"` | 致命阻塞（`case.json` 缺失、SQLite 损坏、必需表缺失、全列缺失或零方差无法统计） | 非空 `limits` 与 `uncertainty` |

---

## 五、科学语义复核清单（`audit` 通过后逐项确认）

1. **口径溯源与修改留痕**：`n_raw`、非 ID 去重数（`non_id_duplicate_rows`）、缺失数、有效样本数与 `change_records` 在 `result.json`、统计结果及 `analysis_report.md` 间 100% 一致，未把 `NA`/`-999`/`ND` 当 `0`。
2. **方法、回归前提与设计匹配**：独立 vs 配对、2 组 vs ≥3 组、正态/齐性结果、OLS 共线性（`VIF < 10`）与残差检查和最终选用的检验/模型逻辑自洽。
3. **效应量、区间与双层校正一致性**：所有 95% CI 均围绕点估计且方向与检验结论一致，无 `p_adj < p_value`，无 `NaN`/`Inf`。
4. **显著性 vs 实际意义**：大样本下微弱差异（`p < 0.05` 但效应量极小）已明确提示实际意义有限；小样本不显著已提示检验效能受限。
5. **反因果与防误读**：报告中无“证明有效/因果成立”等越界断言，且未把置信区间解释为“95% 的个体取值范围”。
6. **单位、误差棒与图表合规**：数值均带原始/标准化单位；生成/推荐图表的坐标轴单位、样本量 `n` 与误差棒口径（SD / 95% CI / IQR）清晰且通过 `audit` 确定性文件校验。
