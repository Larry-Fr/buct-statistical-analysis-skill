# 统计方法路由、回归与双层校正、SQLite 规范及边界退化速查

## 一、研究设计与假设检验路由表（13 类方法）

Choose the target quantity and independent unit before using the table. Test diagnostics guide the uncertainty calculation. They cannot change a requested mean into a rank shift. Check `estimate_metric` after `two_group_test`. For a mean, calculate the mean contrast directly and use design-appropriate uncertainty, resampling whole pairs or clusters when relevant.

| 研究设计 | 假设检查结果 | 推荐推断方法 | 匹配效应量 | 95% CI 方法 | 多重比较校正 | 推荐图表与误差棒口径 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **两组独立连续** | 正态 + 方差齐性 | Student t 检验 | Hedges' g（小样本修正） | 非中心 t / Bootstrap CI | 多指标时 BH-FDR 或 Holm | 散点+箱线图（中位数/IQR）或均值±95% CI |
| **两组独立连续** | 正态 + 方差不齐 | Welch t 检验 | 标准化均值差（说明分母） | Welch-t / Bootstrap CI | 多指标时 BH-FDR 或 Holm | 散点+箱线图或均值±95% CI（标明 Welch） |
| **两组独立连续** | 比较秩或位置 | Mann-Whitney U 检验 | Rank-biserial $r$ | Hodges-Lehmann 组间两两差值的中位数及区间（位置平移假设） | 多指标时 Holm / BH-FDR | 箱线图+散点（中位数与 IQR） |
| **两组配对连续** | 差值正态 | 配对 t 检验 | Cohen's $d_z$ | 差值均数 95% CI | 多指标时 Holm / BH-FDR | 配对连线图 / 差值分布图 |
| **两组配对连续** | 差值近似对称，目标为位置 | Wilcoxon 符号秩检验 | Matched-pairs rank-biserial $r$ | 伪中位数 95% CI | 多指标时 Holm / BH-FDR | 配对连线图 + 差值箱线图 |
| **≥3 组独立连续** | 正态 + 方差齐性 | 单因素 ANOVA | $\omega^2$（偏 $\eta^2$ 辅助） | $\omega^2$ / 两两均值差 95% CI | Tukey HSD（回退 Holm） | 分组箱线图+散点（标明组间校正 p） |
| **≥3 组独立连续** | 正态 + 方差不齐 | Welch ANOVA | $\omega^2$ / 调节后解释率 | Games-Howell 95% CI | Games-Howell（回退 Welch+Holm） | 分组箱线图+散点 |
| **≥3 组独立连续** | 非正态 | Kruskal-Wallis H 检验 | $\epsilon^2$（或 $\eta_H^2$） | Bootstrap 95% CI | Dunn 检验 + Holm / BH-FDR | 分组箱线图+散点（标明中位数/IQR） |
| **分类变量关联** | 期望频数 ≥5（≥80% 格） | Pearson $\chi^2$ 检验 | Cramér's $V$（2×2 报 OR） | OR / $V$ 95% CI | 逐对卡方 + Holm / BH-FDR | 堆叠百分比柱状图（标明各格 n） |
| **分类变量关联** | 期望频数 <5 | Fisher 精确检验 | Odds Ratio / Cramér's $V$ | 精确 / Haldane-Anscombe 95% CI | Holm / BH-FDR | 堆叠百分比柱状图（标明 n） |
| **两连续变量相关** | 双变量正态无极端异常 | Pearson $r$ | $r$ / $r^2$ | Fisher z 变换 95% CI | 多对相关时 BH-FDR / Holm | 散点图 + 线性拟合带（95% CI 带） |
| **两连续/有序变量** | 非正态或单调非线性 | Spearman $\rho$ / Kendall $\tau$ | $\rho$ / $\tau$ | 按独立单位重采样，注明适用条件 | 多对相关时 BH-FDR / Holm | 散点图 + 平滑趋势线（注明单调关系） |
| **多自变量预测连续结局** | VIF < 10、残差近似正态且同方差、$n > p+1$ | OLS 多元线性回归（整体 $F$ + 偏 $t$ 检验） | $R^2$ / 调整 $R^2$ / 标准化 $\beta$ | 回归系数 $t$ 分布 95% CI | 多变量/多模型时 BH-FDR 或 Holm | 预测值-实测值散点图 / 残差诊断图 / 系数森林图（标 95% CI） |

### 相关性与 OLS 回归补充规则
- **秩相关**：独立、可交换的观测对，Spearman 与 Kendall 必须显式选择并保持返回标签一致。n≤9 可调用 `correlation_test(..., method="spearman")` 或 `method="kendall"` 做精确置换 p，Kendall 返回 tau-b 并处理并列。更大样本优先使用可靠库，纯标准库回退为标明限制的近似。小样本或完美秩相关不输出 Fisher 区间，保留 note；若契约强制区间且无法可靠估计，说明限制并降级。
- **目标量锁定**：`two_group_test` 的自动路由只用于探索。题面比较均值时显式传 `target="mean"`，检查 `estimate_metric="mean_diff"`；只有题面要求位置、秩或优势概率时才使用 Mann-Whitney / Wilcoxon。秩位置差与算术均值差可能方向相反，不能混用。
- **OLS 多元回归与 VIF 诊断**：必须同步报告 $R^2$、调整 $R^2$（Adjusted $R^2$）、整体 $F$ 检验（$df_1 = p, df_2 = n - p - 1$）、各变量 $\text{VIF}_j = 1 / (1 - R_j^2)$ 及残差正态性/同方差性检查（如残差散点对比或 Shapiro/JB 检验）。若 $\text{VIF} \ge 10$ 必须触发共线性警示（有限值看 high_vif，勿当作秩亏）；若 $R_j^2 \ge 1 - 10^{-12}$、矩阵秩亏或特征零方差，令 `vif = null` 并标记 `collinear: true`，安全处理不可逆情况。

---

- 小样本秩检验：独立组标签须可交换，配对非零差值须在零假设下对称。读取 p_method 区分精确置换、符号翻转和正态近似。原语对无法可靠估计的区间以 null 和 note 说明。自动路由的秩位置差与算术均值差可能方向相反，不能混用。
- Fix the comparison family before calling `adjust_pvalues` (bh, fdr_bh, holm, bonferroni). If a planned test is unavailable, follow the protocol. For a fixed Holm family, a conservative option is to reserve its slot with 1 during adjustment only. Report that test as unavailable. Explain any change to the family size. Align paired, correlation and regression inputs before calling the helpers.

### 按需复核

- 均值、风险差的方向为 A−B。优势概率为 P(A>B)+½P(A=B)。配对 rank 给出符号秩的秩二列相关。配对 median 是差值的中位数。独立 median 是两组各自中位数之差。
- 在 scripts/ 可导入时，`from stat_exact import risk_difference, paired_sign, leave_one_out`。风险差按比例返回，换算百分点时点估计和区间同乘 100。配对符号检验不要求差值对称；全平局时改善概率不可估。
- `leave_one_out({id:整簇数据}, analyze, threshold=阈值)` 每次删除一个独立单位并重算。回调若不能估计则返回 None。阈值按 estimate≥threshold 比较，无法评价的标志为 None。不得据此删掉高影响样本。
- audit 对常规双侧 t、Pearson 的统计量和概率作一致性检查。单侧、置换、加权结果标明 alternative、p_method 或 weighted。可用 mean_a/mean_b、events_a/n_a/events_b/n_b 或 a/b/c/d 记录未校正效应的依据。提供整族 p_values、p_adj_values、correction_method，或明确 multiple_comparison.method、family_size 与 hypothesis_tests，才可核对完整校正。只按契约输出这些信息。

## 二、双层多重比较校正规范

1. **第一层：组内两两事后比较（Within-Endpoint Pairwise）**
   - 当 ≥3 组 Omnibus 检验显著（或研究方案预先指定组间两两比较）时，对同一指标内的 $\binom{k}{2}$ 组配对统一实施校正：
     - 方差齐 + 正态（One-way ANOVA）→ 优先 `Tukey HSD`；若缺少 `studentized_range`（含纯标准库回退）则退回合并方差两两 $t$ + `Holm-Bonferroni`，并在 `method`/`fallback_note` 诚实标注实际回退方法，严禁伪称 Tukey 精确值。
     - 方差不齐 + 正态（Welch ANOVA）→ 优先 `Games-Howell`；回退为 Welch 两两 $t$ + `Holm-Bonferroni` 并诚实标注。
     - 非正态（Kruskal-Wallis）→ `Dunn` 检验 + `Holm` / `BH-FDR`（回退 Mann-Whitney U + `Holm` 并诚实标注）。
2. **第二层：跨指标/跨结局族间校正（Cross-Endpoint Family-Wise）**
   - 当同一数据集同时检验多个结局变量、多对相关性或多项主假设时，对跨指标主检验 $p$ 值族统一施加 **Benjamini-Hochberg FDR (`BH-FDR`)** 或 **Holm-Bonferroni** 校正，严格保持单调性与 $0 \le p \le p_{\text{adj}} \le 1$；禁止仅凭未校正的原始 $p < 0.05$ 报喜。

---

## 三、SQLite 多表、存储亲和性与主键去重规范

1. **存储亲和性错位（Type Affinity Mismatch）**：SQLite 允许 `TEXT` 列存放数值或带单位字符串（如 `"12.5 mg/L"`），也允许 `REAL`/`INTEGER` 列混入文本缺失符（如 `"ND"`、`"-999"`）。探底与解析时应忽略 `VIEW` 与无声明类型列，对基础表逐列核查真实值分布；可唯一换算的文本数值须做可逆提取并在 `change_records` 留痕，不可换算的混合单位禁止猜测倍率。
2. **多表 `JOIN` 与单表卫生对齐**：面对含字典/元数据辅表（表名含 `dict`、`dictionary`、`metadata`、`glossary`、`lookup`）的 SQLite 库，须识别业务主分析表并精确填入 `data_hygiene.table_name`；若采用跨表 `JOIN` 或条件筛选，必须在 `reproducibility.sql_queries` 写出实际 SQL 并填写 `data_hygiene.filter_rule`，确保 `n_raw` 与查询口径可审计。
3. **主键/ID 列排除去重（PK Exclusion）**：去重分析必须排除 SQLite `pk=True` 主键列以及 `id`、`*_id` 代理键列（若排除后剩余 0 个非 ID 业务列则跳过并记 `None`），单独报告 `non_id_duplicate_rows`，标出候选重复。受试者不同或独立实验的同值记录不能仅据此删除。

---

## 四、9 类边界退化触发条件与处置（严禁输出 `NaN` / `Inf`）

1. **样本量不足（某组 `n < 3`）**：禁止执行正态性与参数检验；仅输出描述统计（`n`、中位数、极值）并置 `status="partial"`，在 `limits` 中说明统计效能不足。
2. **组内或全列方差为零（`min == max` / `sd == 0`）**：禁止对零方差列做 t 检验、ANOVA、相关性或归入 OLS 设计矩阵；跳过该列推断并在 `limits` 中显式记录。
3. **缺失比例过高（`missing_rate >= 0.5`）**：不删库也不插补（严禁 `fill_zero`）；保留可用样本计算并在 `uncertainty` 中警告高缺失可能引入选择偏倚。
4. **字段单位未定义或混合单位无法唯一换算**：如混杂 `"12 mg"` 与 `"1500"` 且无字典说明时，禁止猜倍率，保留原始值并在 `uncertainty` 中列出待人工确认字段。
5. **SQLite 损坏或必需表缺失**：立即置 `status="needs_review"`，记录具体 `sqlite3.Error` 或缺失表名，禁止调用内置数据集或编造数字替代。
6. **多重共线性或回归秩亏（`VIF >= 10` / $n \le p+1$ / 秩亏）**：当 `VIF >= 10` 时在 `uncertainty` 与报告中警示系数估计不稳定；当 $n \le p+1$ 或 $R_j^2 \ge 1 - 10^{-12}$ 时禁止强行求逆，标记 `collinear: true` 并降级处理。
7. **列联表小期望频数或零边际总和**：频数必须为非负整数。非整数频数直接返回限制，不能四舍五入后执行 Fisher。`2×2` 任一格期望 `< 5` 切换 Fisher 精确检验，含 `0` 单元格计算 OR 时启用 Haldane-Anscombe `+0.5` 校正并标注；$R \times C$ 存在期望 `< 5` 时在 `note` 显式警示；遇零边际总和直接拦截返回安全限制，避免除零。
8. **相关系数数值边界（$n \le 3$ 或 $|r| \to 1$）**：对 $|r|$ 执行钳位后计算 Fisher-z 置信区间，样本不足时跳过 CI 并记录限制，绝不返回 `NaN`/`Inf`。
9. **多重比较与敏感性分歧**：当原始 `p < 0.05` 但校正后 `p_adj >= 0.05`，或去异常值前后结论反转时，必须在 `analysis_report.md` 明确提示结论对校正/异常值敏感，不得单报未校正显著结果。
