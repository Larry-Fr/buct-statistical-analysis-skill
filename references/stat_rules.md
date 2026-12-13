# 统计方法路由、效应量、图表选择与异常降级速查

## 一、研究设计与假设检验路由表

| 研究设计 | 假设检查结果 | 推荐推断方法 | 匹配效应量 | 95% CI 方法 | 多重比较校正 | 推荐图表与误差棒口径 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **两组独立连续** | 正态 + 方差齐性 | Student t 检验 | Hedges' g（小样本修正） | 非中心 t / Bootstrap CI | 多指标时 BH-FDR 或 Holm | 散点+箱线图（中位数/IQR）或均值±95% CI |
| **两组独立连续** | 正态 + 方差不齐 | Welch t 检验 | Hedges' g（不合并方差） | Welch-t / Bootstrap CI | 多指标时 BH-FDR 或 Holm | 散点+箱线图或均值±95% CI（标明 Welch） |
| **两组独立连续** | 非正态或含强异常值 | Mann-Whitney U 检验 | Rank-biserial $r$ | Hodges-Lehmann 中位数差 95% CI | 多指标时 Holm / BH-FDR | 箱线图+散点（中位数与 IQR，禁单独柱状图） |
| **两组配对连续** | 差值正态 | 配对 t 检验 | Cohen's $d_z$ | 差值均数 95% CI | 多指标时 Holm / BH-FDR | 配对连线图 / 差值分布图 |
| **两组配对连续** | 差值非正态 | Wilcoxon 符号秩检验 | Matched-pairs rank-biserial $r$ | 伪中位数 95% CI | 多指标时 Holm / BH-FDR | 配对连线图 + 差值箱线图 |
| **≥3 组独立连续** | 正态 + 方差齐性 | 单因素 ANOVA | $\omega^2$（偏 $\eta^2$ 辅助） | $\omega^2$ / 两两均值差 95% CI | Tukey HSD（全两两）或 Holm | 分组箱线图+散点（标明组间校正 p） |
| **≥3 组独立连续** | 正态 + 方差不齐 | Welch ANOVA | $\omega^2$ / 调节后解释率 | Games-Howell 95% CI | Games-Howell | 分组箱线图+散点 |
| **≥3 组独立连续** | 非正态 | Kruskal-Wallis H 检验 | $\epsilon^2$（或 $\eta_H^2$） | Bootstrap 95% CI | Dunn 检验 + Holm / BH-FDR | 分组箱线图+散点（标明中位数/IQR） |
| **分类变量关联** | 期望频数 ≥5（≥80% 格） | Pearson $\chi^2$ 检验 | Cramér's $V$（2×2 报 OR） | OR / $V$ 95% CI | 逐对卡方 + Holm / BH-FDR | 堆叠百分比柱状图（标明各格 n） |
| **分类变量关联** | 期望频数 <5 | Fisher 精确检验 | Odds Ratio / Cramér's $V$ | 精确 / Bootstrap 95% CI | Holm / BH-FDR | 堆叠百分比柱状图（标明 n） |
| **两连续变量相关** | 双变量正态无极端异常 | Pearson $r$ | $r$ / $r^2$ | Fisher z 变换 95% CI | 多对相关时 BH-FDR / Holm | 散点图 + 线性拟合带（95% CI 带） |
| **两连续/有序变量** | 非正态或单调非线性 | Spearman $\rho$ / Kendall $\tau$ | $\rho$ / $\tau$ | Fisher z / Bootstrap 95% CI | 多对相关时 BH-FDR / Holm | 散点图 + 平滑趋势线（注明单调关系） |

---

## 二、6 类边界退化触发条件与处置

1. **样本量不足（某组 `n < 3`）**：禁止执行正态性与参数检验；仅输出描述统计（`n`、中位数、极值）并置 `status="partial"`，在 `limits` 中说明统计效能不足。
2. **组内或全列方差为零（`min == max`）**：禁止对零方差列做 t 检验/ANOVA/相关性（分母为 0 会产生 `NaN`）；跳过该列推断并在 `limits` 中显式记录。
3. **缺失比例过高（`missing_rate >= 0.5`）**：不删库也不插补；保留完整样本计算的同时在 `uncertainty` 中警告高缺失可能引入选择偏倚。
4. **字段单位未定义或混合单位无法唯一换算**：如 SQLite 字段混杂 `"12 mg"` 与 `"1500"` 且无字典说明时，禁止猜倍率，保留原始值并在 `uncertainty` 中列出待人工确认字段。
5. **SQLite 损坏或必需表缺失**：立即置 `status="needs_review"`，记录具体 `sqlite3.Error` 或缺失表名，禁止调用内置数据集或编造数字替代。
6. **多重比较与敏感性分歧**：当原始 p < 0.05 但校正后 `p_adj >= 0.05`，或去异常值前后结论反转时，必须在 `analysis_report.md` 明确提示结论对校正/异常值敏感，不得单报未校正显著结果。
