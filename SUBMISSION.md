# 统计分析与结果解读 — 参赛 Skill 说明

## 一、好任务（解决什么真实问题）

- **科研分析痛点**：真实科研数据常夹杂缺失哨兵（`NA`、`-999`、`ND`、`bdl`、空串）、极端异常值、被自增主键掩盖的重复观测、混合单位（`mg/L` vs `ug/L`）、编码与注释行、SQLite 多表与存储亲和性错位、多变量共线性，以及多指标多重检验陷阱。科研人员不仅需要精确数值，更需要可复跑脚本、可靠效应量/95% CI 与严谨的科学解读。
- **无 Skill 基线常见失效模式**：① 把缺失符或非数值串当 `0` 参与运算、忽略排除主键后的真重复；② 跳过正态性与方差齐性检验，对 `≥3` 组直接套用未校正两样本 t 检验；③ 仅报 `p` 值而遗漏效应量、95% CI 与多重比较校正；④ 面对多表 SQLite、`VIF` 共线性、损坏库、`n < 3` 或零方差列时强行编造结论，或将 JSON Schema 元关键字泄漏到 `result.json`。
- **交付目标**：打造轻量化、高稳健的外骨骼 Skill，使 Agent 在容器与本地纯标准库环境中均能稳定交付**契约对齐、数据变更透明、方法路由严谨、可独立子进程复跑且异常诚实降级**的科研统计分析成品。

---

## 二、好作品（方案、流程、生态复用与适用边界）

### 1. 核心架构与第 2 轮能力设计
采用 **“异构契约优先 + 可选零依赖统计原语 + 双段式只读探底与硬审计（`inspect` + `audit`） + 科学语义复核”** 四步流水线：
1. **前置只读探底（`stat_kit.py inspect`）**：纯标准库（含 `sqlite3`）自动解析四态异构 `output_contract`、编码/分隔符方差/前置注释、SQLite 多表结构与存储亲和性错位（`type_affinity_mismatches`）、排除 `pk`/`id`/`*_id` 的真实重复行（`non_id_duplicate_rows`）、缺失哨兵、IQR 异常值、零方差列、`n < 3` 小样本组、输入 SHA-256 及 `resources.yaml` 运行环境。
2. **可选统计原语与可复现计算（`stat_methods.py`）**：提供纯 Python 3.11 标准库零依赖可运行、并在检测到 `scipy`/`numpy` 时自动加速的统计计算原语（**按需导入、非强制 DSL**），覆盖描述统计、Shapiro/JB 正态性、Brown-Forsythe 齐性、Student/Welch/Mann-Whitney/Paired-t/Wilcoxon（含 Hedges' $g$、Rank-biserial $r$ 与 Hodges-Lehmann/Bootstrap 95% CI）、ANOVA/Welch/Kruskal-Wallis 及 Tukey/Games-Howell/Dunn 事后检验（无 `studentized_range` 时诚实回退 Holm）、卡方/Fisher、Pearson/Spearman、OLS 多元回归 + VIF 共线性诊断与双层多重校正（组内两两 × 跨指标 BH-FDR）；100% 优先服从 `output_contract` 键名与内嵌/独立结构，主动在 `matplotlib` 可用时以 `Agg` 后端生成 `dpi>=150` 图表，并在 `result.json` 透明记录 `change_records`。
3. **后置分级硬审计（`stat_kit.py audit`）**：执行 Check 1–8 审计、`.py` 产物 `ast.parse` 语法检查、`.png`/`.svg`/`.pdf` 确定性文件头与尺寸校验（无需纯文本模型“肉眼看图”）、`change_records` 与多表/`JOIN` 算术守恒核验、统计数值合法性（`0 ≤ p ≤ p_adj ≤ 1`、`ci_low ≤ est ≤ ci_high`）及诚实降级检查（修复上限 `2` 轮，绝不清空磁盘已有合法产物）。

### 2. 提交包文件布局（8 个 UTF-8 纯文本文件，约 `106 KB`，远低于 `2 MB` 上限）
- `SKILL.md`（53 行）：YAML frontmatter、4 条防错红线、路径状态表与 4 步三段式确定性流水线。
- `FORMAT.md`：`output_contract` 100% 优先规则、默认回退 Schema（支持独立 JSON 或内嵌字典）、`change_records`、SQLite 多表/图表规范、最小样例及第 5 节 6 项科学语义复核清单。
- `references/stat_rules.md`：13 类方法路由表（含 OLS/VIF）、双层多重比较校正、SQLite 存储亲和性与 PK 去重及 9 类边界退化处置。
- `scripts/data_probe.py`、`scripts/stat_methods.py`、`scripts/stat_kit.py`：3 个独立微工具（均 `≤ 400` 行）。
- `SUBMISSION.md` & `GITHUB_URL.txt`：参赛说明与公开仓库链接。

### 3. 运行环境、适用边界、最小调用示例与公开仓库
- **环境与依赖**：`Python 3.11+` **纯标准库零第三方强依赖**即可完成探底、全部统计计算与硬审计；当沙盒提供 `scipy`/`numpy`/`matplotlib` 时自动切换加速计算与 `Agg` 后端出图。
- **适用范围与限制**：适用于 CSV/TSV/JSON/多表 SQLite 科研数据的清洗治理、描述统计、推断检验、OLS 多元回归与共线性诊断、效应量/95% CI、双层多重比较校正、图表生成与科学解读；**明确不适用**于实验方案设计、先验样本量估算、整篇论文撰写润色及无随机化前提下的因果推断建模。
- **最小调用示例**：
  ```bash
  python3 -B /skills/weekly-skill/scripts/stat_kit.py inspect --input /input/case.json --workdir /app/work
  python3 -B /app/output/reproducible_analysis.py --input /input/case.json --output /app/output
  python3 -B /skills/weekly-skill/scripts/stat_kit.py audit --input /input/case.json --output /app/output/result.json
  ```
- **开源仓库地址**：`https://github.com/Larry-Fr/buct-statistical-analysis-skill`

---

## 三、好效果（本地 4 案例真实计算与子进程复跑对照证据）

> **客观验证边界声明**：以下数据全部为**本地自建 4 案例脱敏基准集（`tests/cases/`）真实计算与子进程复跑实测结果，非官方隐藏评测集得分**。

### 1. 自动化单元测试与提交包合规体检
- **单元测试与回归套件（`tests/test_stat_kit.py`）**：**27 / 27** 全部通过（耗时约 `7.8s`），覆盖 `ISS-01`–`ISS-09`、多种编码与 4 态契约、SQLite 多表/PK 排除去重/存储亲和性、OLS/VIF 数值精度与边界钳位、`ast.parse` 与 PNG 校验、极端尺度/损坏输入/契约边界与密钥脱敏回归及 1,200 行大表性能基线。
- **官方合规体检（`check_submission.py .\submission`）**：退出码 `0`，达成 **0 FAIL / 0 WARN**（8/50 文件，约 106 KB，3 个脚本均 `≤ 400` 行，无 `__pycache__`）。

### 2. 本地 4 案例真实计算与子进程复跑对照（`tests/eval_compare.py`，总耗时约 `4s`）
基准案例覆盖：`case_01`（多组非正态 SQLite）、`case_02`（强异常值与混合单位 CSV）、`case_03`（损坏 SQLite / 零方差 / `n<3` 小样本对抗退化）、`case_04`（多表 SQLite + PK 排除去重 + 多元 OLS 完全共线性诊断 `VIF=null`）。Skill 组真实调用 `inspect` + `stat_methods.py`，生成独立 `reproducible_analysis.py` 并在隔离目录**二次子进程复跑验证 100% 数值一致（`rel_tol=1e-12`）**。

| 评估维度 | 无 Skill 基线组 | 加载本 Skill 组 | 实测对比结论 |
| :--- | :---: | :---: | :--- |
| 独立 `stat_kit.py audit` 通过率 | **0 / 4** | **4 / 4 (100%)** | 基线每例触发 7–9 项 `[ERROR]`（总计 32 项）；Skill 组 **0 ERROR / 0 WARN** |
| 子进程 `reproducible_analysis.py` 复跑一致性 | 不支持 | **4 / 4 (100%)** | `n_raw`、`n_valid`、假设检验与 OLS 核心统计量二次复跑零偏差 |
| `contract_compliance` | `0.0000` | **`1.0000`** | `+1.0000`（`output_contract` 键名、合法 `status` 与 `change_records` 全对齐） |
| `sample_size_conservation` | `0.0000` | **`1.0000`** | `+1.0000`（杜绝缺失填 `0` 与未声明静默删行，保持样本守恒） |
| `assumption_and_method_validity` | `0.0000` | **`1.0000`** | `+1.0000`（先验假设检验、OLS `VIF` 共线性诊断、禁 ≥3 组错套 t 检验） |
| `reproducibility_and_audit_pass` | `0.0000` | **`1.0000`** | `+1.0000`（固定 `seed=42`、SHA-256 溯源、`ast.parse` 与确定性复跑通过） |
| `effect_size_and_ci_completeness` | `0.2500` | **`1.0000`** | `+0.7500`（全部主检验绑定效应量与 95% CI） |
| `schema_zero_pollution` | `0.7500` | **`1.0000`** | `+0.2500`（杜绝 JSON Schema 元关键字泄漏） |
| `multiple_testing_and_honesty` | `0.7500` | **`1.0000`** | `+0.2500`（执行校正且对损坏库/共线性/`n<3` 诚实标注与降级） |
| `artifact_existence` | `1.0000` | **`1.0000`** | 持平（全部声明交付产物均真实落盘） |
