---
name: scientific-statistical-analysis
description: 科研统计分析与结果解读 Skill（Statistical Analysis & Interpretation）。适用于 CSV/TSV/JSON/SQLite 科研数据集的缺失与异常治理、非 ID 重复记录去重、正态性与方差齐性假设检验、参数/非参数推断统计路由、多元回归与 VIF 诊断、双层多重比较校正、效应量与 95% CI 计算、图表生成及可复跑代码交付。触发词：统计分析、结果解读、描述统计、推断统计、假设检验、效应量、置信区间、多重比较、回归分析、SQLite 科研数据、statistical analysis、hypothesis testing、effect size、confidence interval。
---

# 科研统计分析与结果解读（Statistical Analysis & Interpretation）

## 一、核心防错红线

1. **严禁记忆套数或内置数据集**：必须现场读取 `/input/` 真实文件或 SQLite 并记录 `input_sha256` 与实际行数；禁止使用 `sklearn`/`seaborn` 内置样本或凭记忆补写数值。
2. **缺失、异常、重复与变更透明治理**：严禁将 `NA`/`-999`/`ND`/空串当 `0` 或静默删行；去重须排除主键/ID 列检出真重复；必须输出 `n_raw / n_removed / n_missing / n_valid`、双口径描述统计及 `result.json` 中的 `change_records`。
3. **先验假设、效应量与双层校正**：先检正态性与方差齐性再路由（含 OLS/VIF 共线性诊断），严禁 ≥3 组套用未校正两样本 t 检验；每项检验须绑效应量与 95% CI，执行“组内两两 × 跨指标 BH-FDR”双层校正。
4. **区分显著性与实际意义，诚实降级**：严禁将 `p < 0.05` 夸大为因果或将 95% CI 误读为个体范围；`audit` 修复上限 `2` 轮，遇阻塞按 `FORMAT.md` 置 `"partial"` 或 `"needs_review"` 并写明 `limits`/`uncertainty`，绝不清空已有产物。

## 二、关键路径与状态对照

| 项 | 容器默认约定（支持本地回退） | 关键要求 |
| :--- | :--- | :--- |
| Skill 入口 | `/skills/weekly-skill`（回退相对路径 `scripts/`） | 含 `SKILL.md`、`FORMAT.md`、`references/stat_rules.md` |
| 原语库（可选） | `/skills/weekly-skill/scripts/stat_methods.py` | 纯标准库+SciPy 加速统计原语（按需导入，非强制 DSL） |
| 输入与工作区 | `/input/case.json` + `task.md` → `/app/work` | 探测 CSV/JSON/SQLite、多表/存储亲和性与字典，禁改输入 |
| 最终交付 | `/app/output/result.json` 及契约声明产物 | `output_contract` 键名与结构 **100% 优先**；路径相对父目录解析 |
| `status` 三态 | `"success"` / `"partial"` / `"needs_review"` | 非 `"success"` 必填非空 `limits` 或 `uncertainty`；标量 `0`/`False` 有效 |

## 三、四步三段式确定性流水线

### Step 1：探底与数据健康画像（`inspect`）
- **01 交付要求**：运行探底命令（无 `/skills/weekly-skill` 时回退相对路径 `scripts/stat_kit.py`）：
  ```bash
  python3 -B /skills/weekly-skill/scripts/stat_kit.py inspect --input /input/case.json --workdir /app/work
  ```
  解析 `case_id`、`output_contract`、多表 SQLite/存储亲和性错位、非 ID 重复行、缺失哨兵、异常值、零方差、`n<3` 组及可用科学库。
- **02 事实边界**：未探底前严禁假设编码、分隔符、SQLite 表名或单位；严禁修改输入文件。
- **03 异常处理**：退出码 `1` 或损坏 SQLite/缺失主表时停止分析，按 `FORMAT.md` 置 `"needs_review"` 落盘。

### Step 2：契约锁定与统计方案对齐
- **01 交付要求**：读取同目录 `FORMAT.md` 与 `references/stat_rules.md`，**100% 优先锁定 `output_contract` 指定键名与结构**（支持独立 JSON 文件或内嵌字典；仅在未定制时回退 `FORMAT.md` 第二节默认结构），对齐清洗规则、方法路由与图表规范。
- **02 事实边界**：严禁将 `$schema`/`properties`/`required`/`allOf` 写入 `result.json`；单位未定义或样本不足禁止强行参数检验。
- **03 异常处理**：遇零方差、`n<3`、共线性（`VIF>=10`）或违背假设，按 `stat_rules.md` 切换非参数/精确检验或降级标注。

### Step 3：确定性统计计算、绘图与可复现落盘
- **01 交付要求**：可按需导入 `/skills/weekly-skill/scripts/stat_methods.py`（或 `<skill_dir>/scripts/stat_methods.py`、相对回退 `scripts/stat_methods.py`，非强制 DSL）或直接用 `scientific-python` 编写固定种子（`seed=42`）可复跑脚本 `reproducible_analysis.py`；有对比/分布/趋势可视化需求且 `matplotlib` 可用时，主动以 `Agg` 后端生成 `dpi>=150` 图表（标明单位、`n` 与误差棒口径）。严格按 `output_contract` 键名与结构交付结果（未定制时回退 `FORMAT.md` 第二节默认 `statistical_results.json`、`analysis_report.md`、`reproducible_analysis.py`），并在 `result.json` 中记录 `change_records`。
- **02 事实边界**：`n_raw - n_removed == n_after_dedup` 与 `n_valid + n_missing == n_after_dedup` 须算术自洽（SQLite `JOIN` 须在 `sql_queries` 声明）；严禁要求纯文本模型“肉眼看图”，图片有效性由 `audit` 确定性校验。
- **03 异常处理**：无法检验指标或失败 SQL 保留原始摘要并记录限制，不填造 `p` 值或输出 `NaN`/`Inf`。

### Step 4：硬审计与科学语义复核（`audit`）
- **01 交付要求**：运行只读审计命令（含契约、算术、AST 语法与 PNG 文件头/尺寸校验）：
  ```bash
  python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input <case.json> --output <result.json>
  ```
  退出码为 `0` 后，逐条完成 `FORMAT.md` 第五节（`第五节 科学语义复核清单`）的 **6 项科学语义复核** 即可交付。
- **02 事实边界**：仅依据 `audit` 报告与磁盘真实文件下结论；严禁清空已有合法产物；存在 `[ERROR]` 时严禁标 `"success"`。
- **03 异常处理**：退出码 `1` 时仅针对 `[ERROR]` 局部修补并重跑 `audit`（上限 `2` 轮）；仍受客观阻塞时诚实置 `"partial"` 或 `"needs_review"` 并写明 `limits` 与 `uncertainty` 后交付。
