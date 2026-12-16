# 统计分析与结果解读 — 参赛 Skill 说明

## 一、好任务（解决什么真实问题）

- **科研分析痛点**：真实科研数据常夹杂缺失哨兵（`NA`、`-999`、`ND`、`bdl`、空串）、极端异常值、被自增主键掩盖的重复观测、混合单位（`mg/L` vs `ug/L`）、编码与注释行、SQLite 多表与存储亲和性错位、多变量共线性，以及多指标多重检验陷阱。科研人员不仅需要精确数值，更需要可复跑脚本、可靠效应量/95% CI 与严谨的科学解读。
- **本地反例模拟的失效模式**：① 把缺失符或非数值串当 `0` 参与运算、忽略排除主键后的真重复；② 跳过正态性与方差齐性检验，对 `≥3` 组直接套用未校正两样本 t 检验；③ 仅报 `p` 值而遗漏效应量、95% CI 与多重比较校正；④ 面对多表 SQLite、`VIF` 共线性、损坏库、`n < 3` 或零方差列时强行编造结论，或将 JSON Schema 元关键字泄漏到 `result.json`。
- **交付目标**：打造轻量化、高稳健的外骨骼 Skill，使 Agent 在容器与本地纯标准库环境中均能稳定交付**契约对齐、数据变更透明、方法路由严谨、可独立子进程复跑且异常诚实降级**的科研统计分析成品。

---

## 二、好作品（方案、流程、生态复用与适用边界）

### 1. 核心架构与能力设计
采用 **“异构契约优先 + 可选零依赖统计原语 + 双段式只读探底与硬审计（`inspect` + `audit`） + 科学语义复核”** 四步流水线：
1. **前置只读探底（`stat_kit.py inspect`）**：纯标准库（含 `sqlite3`）自动解析四态异构 `output_contract`、编码/分隔符方差/前置注释、SQLite 多表结构与存储亲和性错位（`type_affinity_mismatches`）、排除 `pk`/`id`/`*_id` 的候选重复行（`non_id_duplicate_rows`）、缺失哨兵、IQR 异常值、零方差列、`n < 3` 小样本组、输入 SHA-256 及 `resources.yaml` 运行环境。
2. **可选统计原语与可复现计算（`stat_methods.py`）**：提供纯 Python 3.11 标准库零依赖可运行、并在检测到 `scipy`/`numpy` 时自动加速的统计计算原语（**按需导入、非强制 DSL**），覆盖描述统计、Shapiro/JB 正态性、Brown-Forsythe 齐性、Student/Welch/Mann-Whitney/Paired-t/Wilcoxon（含 Hedges' $g$、Rank-biserial $r$ 与 Hodges-Lehmann/Bootstrap 95% CI）、ANOVA/Welch/Kruskal-Wallis 及 Tukey/Games-Howell/Dunn 事后检验（无 `studentized_range` 时诚实回退 Holm）、卡方/Fisher、Pearson/Spearman、OLS 多元回归 + VIF 共线性诊断与双层多重校正（组内两两 × 跨指标 BH-FDR）；100% 优先服从 `output_contract` 键名与内嵌/独立结构，主动在 `matplotlib` 可用时以 `Agg` 后端生成 `dpi>=150` 图表，并在 `result.json` 透明记录 `change_records`。
3. **后置分级硬审计（`stat_kit.py audit`）**：执行 Check 1–8 审计、`.py` 产物 `ast.parse` 语法检查、`.png`/`.svg`/`.pdf` 确定性文件头与尺寸校验（无需纯文本模型“肉眼看图”）、`change_records` 与多表/`JOIN` 算术守恒核验、统计数值合法性（`0 ≤ p ≤ p_adj ≤ 1`、`ci_low ≤ est ≤ ci_high`）及诚实降级检查（修复上限 `2` 轮，绝不清空磁盘已有合法产物）。

### 2. 提交包文件布局（8 个 UTF-8 纯文本文件，远低于 `2 MB` 上限）
- `SKILL.md`：入口、使用边界、分母检查、统计分析、复跑与验收命令。
- `FORMAT.md`：`output_contract` 100% 优先规则、默认回退 Schema（支持独立 JSON 或内嵌字典）、`change_records`、SQLite 多表/图表规范、最小样例及第 5 节 6 项科学语义复核清单。
- `references/stat_rules.md`：13 类方法路由表（含 OLS/VIF）、双层多重比较校正、SQLite 存储亲和性与 PK 去重及 9 类边界退化处置。
- `scripts/data_probe.py`、`scripts/stat_methods.py`、`scripts/stat_kit.py`：3 个独立微工具。
- `SUBMISSION.md` & `GITHUB_URL.txt`：参赛说明与公开仓库链接。

### 3. 运行环境、适用边界、最小调用示例与公开仓库
- **环境与依赖**：`Python 3.11+` **纯标准库零第三方强依赖**即可完成探底、全部统计计算与硬审计；可按需使用 SciPy 统计函数。需要作图时由分析脚本调用 matplotlib 的 Agg 后端。
- **适用范围与限制**：适用于 CSV/TSV/JSON/多表 SQLite 科研数据的清洗治理、描述统计、推断检验、OLS 多元回归与共线性诊断、效应量/95% CI、双层多重比较校正、图表生成与科学解读；**明确不适用**于实验方案设计、先验样本量估算、整篇论文撰写润色及无随机化前提下的因果推断建模。
- **最小调用示例**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/stat_kit.py inspect --input /input/case.json --workdir /app/work
  python3 -B /app/output/reproducible_analysis.py --input /input/case.json --output /app/output
  python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input /input/case.json --output /app/output/result.json
  ```
- **开源仓库地址**：`https://github.com/Larry-Fr/buct-statistical-analysis-skill`

---

## 三、好效果与证据边界

- **科研正确性**：4 对完全同序且无并列的独立观测，双侧绝对秩相关置换检验有 2/24 种同样极端的排列。旧近似给出 p=0，现为 1/12，不能在 5% 水平拒绝独立性。独立组位置差取所有组间差的中位数，配对位置差取 Walsh 均值的中位数。区间采用秩统计量的正态近似，严重并列的小样本可能无法可靠估计。
- **工程复跑**：本地四个预写流程覆盖多组 SQLite、混合单位、损坏输入和多表共线性，均通过审计与核心值复跑。对照脚本有意漏做清洗和校正，仅作负例。
- **早期独立代理小测**：两道同输入秩相关题，无 Skill、旧版和候选版均答对两题。新版可直接调用原语，旧版代理自行编写排列算法。样本量不足以推断稳定的质量或时间增益，未据此估算平台分数。


### 早期三组独立对照

在六类合成文件任务上，无 Skill、v2 和精简候选版各运行 18 次。每份脚本在原始和变更输入上独立复跑，三组均通过 18/18。主测数值和盲评解读均未拉开差距。计时从读取任务到本地执行结束，中位数依次为 23.64、30.74、28.23 秒。独立脚本限用标准库，任务已明确多数方法。该实验不能证明对强模型有显著净增益，也不能换算为平台分数。

### Open-ended local comparison

Two synthetic studies left method choice open. A paired materials experiment distinguished evidence of improvement from evidence that a purchasing threshold was met. An observational energy study required a decision for the planned site mix. Each arm used the same input files, model, six shell calls at most and 360 seconds per study.

| Arm | Original and changed replay | Blind review per study | Mean full run time | Total shell calls |
| --- | --- | --- | --- | --- |
| Unaided | 2/2 | 10/10 | 81.81 s | 6 |
| Previous local candidate | 2/2 | 10/10 | 119.37 s | 9 |
| This candidate | 2/2 | 10/10 | 105.40 s | 8 |

All six scripts updated their estimates and interpretations. The current version took less time than the previous local candidate and more than the unaided runs. Model request counts were unavailable. One run per arm per study cannot establish a consistent gain.

For a reproducible audit example, let two databases contain the same table with two and five rows. Identify the second file in `data_hygiene.source_file` and set `table_name` to the literal table name. The audit accepts five rows and flags two regardless of input order. An ambiguous source yields a warning. The audit checks files and selected statistical fields. It cannot validate arbitrary schemas, establish that a query is correct or judge the research conclusion.
