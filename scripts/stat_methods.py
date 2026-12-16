#!/usr/bin/env python3
"""Pure-stdlib statistical primitives with optional scipy/numpy acceleration (seed=42 deterministic)."""
from __future__ import annotations

from itertools import permutations, combinations
from collections import Counter
import math
import random
from typing import Any, Sequence

try:
    from scipy import stats as sp_stats  # type: ignore
    HAS_SCIPY = True
except Exception:
    sp_stats, HAS_SCIPY = False, False

def _sf(x: Any) -> float | None:
    if x is None or isinstance(x, bool):
        return None
    try:
        return fx if math.isfinite(fx := float(x)) else None
    except (TypeError, ValueError):
        return None
def _clean(vals: Sequence[Any]) -> list[float]:
    return [fx for v in vals if (fx := _sf(v)) is not None]
def _clamp_p(p: float) -> float:
    return 1.0 if not math.isfinite(p) else max(0.0, min(1.0, float(p)))
def _quantile(s: Sequence[float], q: float) -> float:
    pos, lo = q * (len(s) - 1), int(q * (len(s) - 1))
    return s[lo] + (pos - lo) * (s[min(len(s) - 1, lo + 1)] - s[lo])
def _centered_ss(values):
    mean = math.fsum(values) / len(values)
    return math.fsum((x - mean)**2 for x in values)

def _mean_sd(xs: Sequence[float]) -> tuple[float, float]:
    n, m = len(xs), math.fsum(xs) / len(xs)
    return (m, 0.0) if n < 2 else (m, math.sqrt(max(0.0, math.fsum((x - m) ** 2 for x in xs) / (n - 1))))
def _betacf(a: float, b: float, x: float) -> float:
    fp, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 / (v if abs(v := 1.0 - qab * x / qap) >= fp else fp)
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1.0 / (v if abs(v := 1.0 + aa * d) >= fp else fp)
            c = v if abs(v := 1.0 + aa / (c if abs(c) >= fp else fp)) >= fp else fp
            h *= d * c
        if abs(d * c - 1.0) < 3e-12:
            break
    return h
def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0 or x >= 1.0:
        return 0.0 if x <= 0.0 else 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    return _clamp_p(bt * _betacf(a, b, x) / a if x < (a + 1.0) / (a + b + 2.0) else 1.0 - bt * _betacf(b, a, 1.0 - x) / b)
def _gammaincc(a: float, x: float) -> float:
    if x <= 0.0:
        return 1.0
    if x < a + 1.0:
        ap, summ, delv = a, 1.0 / a, 1.0 / a
        for _ in range(200):
            ap += 1.0
            delv *= x / ap
            summ += delv
            if abs(delv) < abs(summ) * 3e-12:
                break
        return _clamp_p(1.0 - summ * math.exp(-x + a * math.log(x) - math.lgamma(a)))
    b, c, d, fp = x + 1.0 - a, 1e300, 1.0 / max(1e-300, x + 1.0 - a), 1e-300
    h = d
    for i in range(1, 201):
        an, b = -i * (i - a), b + 2.0
        d = 1.0 / (v if abs(v := an * d + b) >= fp else fp)
        c = v if abs(v := b + an / c) >= fp else fp
        h *= d * c
        if abs(d * c - 1.0) < 3e-12:
            break
    return _clamp_p(math.exp(-x + a * math.log(x) - math.lgamma(a)) * h)
def _t_p_two(t_abs: float, df: float) -> float:
    return 1.0 if df <= 0.0 or not math.isfinite(t_abs) else _betainc(df * 0.5, 0.5, df / (df + t_abs * t_abs))
def _f_p(f_stat: float, df1: float, df2: float) -> float:
    return 1.0 if f_stat <= 0.0 or df1 <= 0.0 or df2 <= 0.0 else _betainc(df2 * 0.5, df1 * 0.5, df2 / (df2 + df1 * f_stat))
def _chi2_p(x: float, df: float) -> float:
    return 1.0 if x <= 0.0 or df <= 0.0 else _gammaincc(df * 0.5, x * 0.5)
def _norm_p_two(z_abs: float) -> float:
    return _clamp_p(math.erfc(abs(z_abs) / math.sqrt(2.0)))
def _t_crit(df: float, level: float = 0.95) -> float:
    target, lo, hi = 1.0 - level, 0.0, 1000.0
    for _ in range(64):
        lo, hi = (mid, hi) if _t_p_two((mid := 0.5 * (lo + hi)), df) > target else (lo, mid)
    return 0.5 * (lo + hi)
def _ranks_with_ties(vals: Sequence[float]) -> tuple[list[float], float]:
    n, order = len(vals), sorted(range(len(vals)), key=lambda i: vals[i])
    ranks, tie_sum, i = [0.0] * n, 0.0, 0
    while i < n:
        j = i + 1
        while j < n and vals[order[j]] == vals[order[i]]:
            j += 1
        avg, t = 0.5 * (i + 1 + j), j - i
        tie_sum += (t ** 3 - t) if t > 1 else 0.0
        for k in range(i, j):
            ranks[order[k]] = avg
        i = j
    return ranks, tie_sum
def _none_test(note: str, **extra: Any) -> dict[str, Any]:
    return {"method": "none", "statistic": None, "df": None, "p_value": None, "effect_size": None, "effect_metric": "none", "ci_low": None, "ci_high": None, "ci_level": 0.95, "engine": "stdlib", "note": note, **extra}

def describe_numeric(vals: Sequence[Any], unit: str = "") -> dict[str, Any]:
    """Compute descriptive statistics and IQR outlier count."""
    xs = _clean(vals)
    n = len(xs)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "median": None, "q1": None, "q3": None, "iqr": None, "min": None, "max": None, "skewness": None, "iqr_outliers": 0, "unit": unit, "note": "empty sample"}
    s = sorted(xs)
    m, sd = _mean_sd(s)
    med, q1, q3 = _quantile(s, 0.5), _quantile(s, 0.25), _quantile(s, 0.75)
    iqr = q3 - q1
    skew = (0.0 if (m2 := math.fsum((x - m) ** 2 for x in s) / n) == 0.0 else (math.fsum((x - m) ** 3 for x in s) / n) / (m2 ** 1.5)) if n >= 3 else None
    out = {"n": n, "mean": m, "sd": sd if n >= 2 else None, "median": med, "q1": q1, "q3": q3, "iqr": iqr, "min": s[0], "max": s[-1], "skewness": skew, "iqr_outliers": sum(1 for x in s if x < q1 - 1.5 * iqr or x > q3 + 1.5 * iqr) if n >= 4 else 0, "unit": unit}
    return {**out, "note": "n < 2: sd undefined"} if n < 2 else out
def check_normality(vals: Sequence[Any]) -> dict[str, Any]:
    """Check normality via Shapiro-Wilk (scipy) or Jarque-Bera (stdlib)."""
    xs = _clean(vals)
    n = len(xs)
    if n < 3 or max(xs) == min(xs):
        return {"method": "none", "statistic": 0.0 if n >= 3 else None, "p_value": None, "passed": None, "engine": "stdlib", "note": f"n={n} < 3: skipped" if n < 3 else "zero variance: skipped"}
    if HAS_SCIPY and n <= 5000:
        stat, p = sp_stats.shapiro(xs)
        return {"method": "shapiro_wilk", "statistic": float(stat), "p_value": (pv := _clamp_p(float(p))), "passed": pv >= 0.05, "engine": "scipy", "note": ""}
    m = math.fsum(xs) / n
    diffs = [x - m for x in xs]
    if (scale := max((abs(d) for d in diffs), default=0.0)) <= 0.0 or not math.isfinite(scale):
        return {"method": "none", "statistic": 0.0, "p_value": None, "passed": None, "engine": "stdlib", "note": "zero or non-finite variance: skipped"}
    m2, m3, m4 = (math.fsum((d / scale) ** k for d in diffs) / n for k in (2, 3, 4))
    if m2 <= 0.0 or not (math.isfinite(m2) and math.isfinite(m3) and math.isfinite(m4)):
        return {"method": "none", "statistic": 0.0, "p_value": None, "passed": None, "engine": "stdlib", "note": "non-finite moments: skipped"}
    jb = (n / 6.0) * ((m3 / (m2 ** 1.5)) ** 2 + 0.25 * ((m4 / (m2 ** 2)) - 3.0) ** 2)
    return {"method": "jarque_bera", "statistic": jb, "p_value": (pv := _chi2_p(jb, 2.0)), "passed": pv >= 0.05, "engine": "stdlib", "note": "Jarque-Bera has low power for n < 20" if n < 20 else ""}
def check_homogeneity(groups: Sequence[Sequence[Any]]) -> dict[str, Any]:
    """Brown-Forsythe median-centered Levene F test for variance homogeneity."""
    gs = [_clean(g) for g in groups]
    if len(gs) < 2 or any(len(g) < 2 for g in gs):
        return {"method": "brown_forsythe", "statistic": None, "df1": None, "df2": None, "p_value": None, "passed": None, "engine": "stdlib", "note": "requires >= 2 groups with n >= 2"}
    medians = [_quantile(sorted(g), 0.5) for g in gs]
    zs = [[abs(x - median) for x in g] for g, median in zip(gs, medians)]
    n_tot, grand = sum(len(z) for z in zs), math.fsum(x for z in zs for x in z) / sum(len(z) for z in zs)
    ss_b = math.fsum(len(z) * (math.fsum(z) / len(z) - grand) ** 2 for z in zs)
    ss_w = math.fsum(_centered_ss(z) for z in zs)
    df1, df2 = len(gs) - 1, n_tot - len(gs)
    if ss_w <= 1e-30:
        return {"method": "brown_forsythe", "statistic": None, "df1": df1, "df2": df2, "p_value": None, "passed": None, "engine": "stdlib", "note": "zero within-group dispersion"}
    f_stat = (ss_b / df1) / (ss_w / df2)
    return {"method": "brown_forsythe", "statistic": f_stat, "df1": df1, "df2": df2, "p_value": (pv := _f_p(f_stat, df1, df2)), "passed": pv >= 0.05, "engine": "stdlib", "note": ""}

def _pair_order(x, y, tail, walsh=False):
    """Select actual order statistics of a sorted sum matrix in linear space.

    For Walsh averages x and y are the same half-scaled vector, i <= j.
    For independent shifts the columns are sorted negated observations.
    """
    n = len(y)
    total = n*(n+1)//2 if walsh else len(x)*n
    def select(k):
        low, high = x[0]+y[0], x[-1]+y[-1]
        if not math.isfinite(low) or not math.isfinite(high):
            raise ValueError("Rescale measurements before computing pair differences")
        while low < high:
            mid = low / 2 + high / 2
            if not low <= mid < high:
                mid = low
            j, count, below, above = n-1, 0, low, high
            for i, value in enumerate(x):
                first = i if walsh else 0
                while j >= first and value + y[j] > mid:
                    j -= 1
                if j >= first:
                    count += j-first+1
                    below = max(below, value+y[j])
                if j+1 < n:
                    above = min(above, value+y[j+1])
                if j < first:
                    break
            if count > k:
                high = below
            else:
                low = above
        return low
    left = select((total-1)//2)
    est = left if total%2 else left/2 + select(total//2)/2
    return est, select(tail), select(total-1-tail)

def _hl_ci(x1: Sequence[float], x2: Sequence[float], seed: int) -> tuple[float, float, float]:
    """Exact sample shift and approximate U-based confidence limits."""
    n1, n2 = len(x1), len(x2)
    se = math.sqrt(n1*n2*(n1+n2+1)/12)
    tail = max(0, int(n1*n2/2 - 1.959964*se))
    return _pair_order(sorted(x1),sorted(-v for v in x2),tail)

def _mwu(x1: Sequence[float], x2: Sequence[float], seed: int) -> dict[str, Any]:
    n1, n2 = len(x1), len(x2)
    ranks, tie_sum = _ranks_with_ties(list(x1) + list(x2))
    u1, n = math.fsum(ranks[:n1]) - n1 * (n1 + 1) / 2.0, n1 + n2
    sd_u = math.sqrt(max(0.0, (n1 * n2 / 12.0) * ((n + 1.0) - tie_sum / (n * (n - 1)))))
    du, (est, lo, hi) = abs(u1 - 0.5 * n1 * n2), _hl_ci(x1, x2, seed)
    p = 1.0 if sd_u == 0.0 else _norm_p_two(max(0, du - 0.5) / sd_u)
    method = "normal_approx"
    if n <= 24 and (count := math.comb(n, n1)) <= 50000:
        center = n1*(n+1)
        extreme = sum(abs(2*sum(sub)-center) >= 2*du for sub in combinations(ranks,n1))
        p, method = extreme/count, "exact_label_permutation"
    out = {"method": "mann_whitney_u", "p_method": method, "statistic": u1, "df": None, "p_value": p, "estimate": est, "estimate_metric": "hodges_lehmann_shift", "effect_size": max(-1.0, min(1.0, 2.0 * u1 / (n1 * n2) - 1.0)), "effect_metric": "rank_biserial_r", "ci_low": lo, "ci_high": hi, "ci_level": 0.95}
    if lo == hi or (n <= 20 and (tie_sum or math.comb(n,n1) < 40)):
        out.update(ci_low=None, ci_high=None, ci_level=None, note="Approximate shift CI unreliable for discrete or tied sample")
    return out
def _wilcoxon(diffs: Sequence[float], seed: int) -> dict[str, Any]:
    nz = [d for d in diffs if d != 0.0]
    m = len(nz)
    if m == 0:
        return {"method": "wilcoxon_signed_rank", "statistic": 0.0, "df": None, "p_value": 1.0, "estimate": 0.0, "estimate_metric": "hodges_lehmann_pseudomedian", "effect_size": 0.0, "effect_metric": "rank_biserial_r", "ci_low": None, "ci_high": None, "ci_level": None, "note": "No nonzero differences for signed-rank inference", "p_method": "degenerate"}
    ranks, tie_sum = _ranks_with_ties([abs(d) for d in nz])
    w_pos, w_tot = math.fsum(r for d, r in zip(nz, ranks) if d > 0.0), m * (m + 1) / 2.0
    sd_w, dw = math.sqrt(max(0.0, (m * (m + 1) * (2 * m + 1) - 0.5 * tie_sum) / 24.0)), abs(w_pos - 0.5 * w_tot)
    p = 1.0 if sd_w == 0.0 else _norm_p_two((dw - 0.5) / sd_w if dw > 0.5 else 0.0)
    method = "normal_approx"
    if m <= 50:
        # Doubled midranks keep tied absolute differences integral.
        counts = Counter({0:1})
        for r in ranks:
            counts.update({v+int(2*r): c for v,c in counts.items()})
        p = sum(c for v,c in counts.items() if abs(v-w_tot) >= 2*dw) / 2**m
        method = "exact_sign_flip"
    halves = sorted(x/2 for x in diffs)
    n = len(halves)
    total = n*(n+1)//2
    tail = max(0, int(total/2 - 1.959964*math.sqrt(total*(2*n+1)/12)))
    est, lo, hi = _pair_order(halves, halves, tail, walsh=True)
    out = {"method": "wilcoxon_signed_rank", "p_method": method, "statistic": min(w_pos, w_tot - w_pos), "df": None, "p_value": p, "estimate": est, "estimate_metric": "hodges_lehmann_pseudomedian", "effect_size": max(-1.0, min(1.0, (2.0 * w_pos - w_tot) / w_tot)), "effect_metric": "rank_biserial_r", "ci_low": lo, "ci_high": hi, "ci_level": 0.95}
    if m <= 20 and (tie_sum or m < 6 or m < n):
        out.update(ci_low=None, ci_high=None, ci_level=None, note="Approximate shift CI unreliable for discrete or tied sample")
    return out

def two_group_test(g1: Sequence[Any], g2: Sequence[Any], paired: bool = False, seed: int = 42) -> dict[str, Any]:
    """Automatic assumption-aware two-group comparison with effect size and 95% CI."""
    if paired:
        diffs = [float(a) - float(b) for a, b in zip(g1, g2, strict=True) if _sf(a) is not None and _sf(b) is not None]
        if len(diffs) < 3:
            return _none_test("n < 3: paired test skipped", assumption_checks={})
        norm, (md, sd_d) = check_normality(diffs), _mean_sd(diffs)
        if sd_d > 0.0 and norm["passed"] is True:
            df, se = len(diffs) - 1, sd_d / math.sqrt(len(diffs))
            t_s, tc = md / se, _t_crit(df, 0.95)
            return {"method": "paired_t", "statistic": t_s, "df": df, "p_value": _t_p_two(abs(t_s), df), "estimate": md, "estimate_metric": "mean_diff", "effect_size": md / sd_d, "effect_metric": "cohens_dz", "ci_low": md - tc * se, "ci_high": md + tc * se, "ci_level": 0.95, "assumption_checks": {"diff_normality": norm}, "engine": "stdlib"}
        return {**_wilcoxon(diffs, seed), "assumption_checks": {"diff_normality": norm}, "engine": "stdlib"}
    x1, x2 = _clean(g1), _clean(g2)
    if len(x1) < 3 or len(x2) < 3:
        return _none_test("group n < 3: test skipped", assumption_checks={})
    n1, n2, homo = check_normality(x1), check_normality(x2), check_homogeneity([x1, x2])
    (m1, s1), (m2, s2) = _mean_sd(x1), _mean_sd(x2)
    if (s1 > 0.0 or s2 > 0.0) and n1["passed"] is True and n2["passed"] is True:
        k1, k2 = len(x1), len(x2)
        j_c, md, v1, v2 = 1.0 - 3.0 / (4.0 * (k1 + k2) - 9.0), m1 - m2, s1 * s1 / k1, s2 * s2 / k2
        if homo["passed"] is True:
            df = float(k1 + k2 - 2)
            sp = math.sqrt(((k1 - 1) * s1 * s1 + (k2 - 1) * s2 * s2) / df)
            se, gv, meth = sp * math.sqrt(1.0 / k1 + 1.0 / k2), (md / sp) * j_c, "student_t"
        else:
            se, df = math.sqrt(v1 + v2), ((v1 + v2) ** 2) / (v1 * v1 / (k1 - 1) + v2 * v2 / (k2 - 1))
            gv, meth = (md / math.sqrt(0.5 * (s1 * s1 + s2 * s2))) * j_c, "welch_t"
        t_s, tc = md / se, _t_crit(df, 0.95)
        return {"method": meth, "statistic": t_s, "df": df, "p_value": _t_p_two(abs(t_s), df), "estimate": md, "estimate_metric": "mean_diff", "effect_size": gv, "effect_metric": "hedges_g", "ci_low": md - tc * se, "ci_high": md + tc * se, "ci_level": 0.95, "assumption_checks": {"normality_g1": n1, "normality_g2": n2, "homogeneity": homo}, "engine": "stdlib"}
    return {**_mwu(x1, x2, seed), "assumption_checks": {"normality_g1": n1, "normality_g2": n2, "homogeneity": homo}, "engine": "stdlib"}
def adjust_pvalues(p_values: Sequence[float], method: str = "bh") -> list[float]:
    """Adjust p-values for multiple testing ('bh'/'fdr_bh', 'bonferroni' or 'holm')."""
    method = method.lower()
    if method not in {"bonferroni", "bh", "fdr_bh", "holm"}:
        raise ValueError("Expected bonferroni, holm or bh/fdr_bh")
    ps = [float(p) for p in p_values]
    if any(not 0 <= p <= 1 for p in ps):
        raise ValueError("Expected finite p-values in [0,1]")
    if method == "bonferroni":
        return [min(1.0, len(ps)*p) for p in ps]
    if not (m := len(ps)):
        return []
    order, adj = sorted(range(m), key=lambda i: ps[i]), [0.0] * m
    if method.lower() == "holm":
        prev = 0.0
        for r, idx in enumerate(order):
            adj[idx] = max(ps[idx], prev := max(prev, min(1.0, (m - r) * ps[idx])))
        return adj
    nxt = 1.0
    for r in range(m - 1, -1, -1):
        adj[order[r]] = max(ps[order[r]], nxt := min(nxt, min(1.0, ps[order[r]] * m / (r + 1))))
    return adj
def _kw_stat(gs: Sequence[Sequence[float]]) -> tuple[float, int, float, float]:
    n_tot = sum(len(g) for g in gs)
    ranks, tie_sum = _ranks_with_ties([x for g in gs for x in g])
    pos, h_raw = 0, 0.0
    for g in gs:
        h_raw += (math.fsum(ranks[pos:pos + len(g)]) ** 2) / len(g)
        pos += len(g)
    h_raw = (12.0 / (n_tot * (n_tot + 1.0))) * h_raw - 3.0 * (n_tot + 1.0)
    denom = 1.0 - tie_sum / (n_tot ** 3 - n_tot) if n_tot > 1 else 1.0
    h, df = max(0.0, h_raw / denom if denom > 1e-12 else 0.0), len(gs) - 1
    return h, df, _chi2_p(h, df), min(1.0, max(0.0, (h - df + 1.0) / (n_tot - df)) if n_tot > df else 0.0)
def _om2(sub: Sequence[Sequence[float]]) -> tuple[float, float, float, float]:
    nt, gm = sum(len(g) for g in sub), math.fsum(x for g in sub for x in g) / sum(len(g) for g in sub)
    ssb = math.fsum(len(g) * (math.fsum(g) / len(g) - gm) ** 2 for g in sub)
    ssw = math.fsum(_centered_ss(g) for g in sub)
    msw = ssw / max(1, nt - len(sub))
    return ((ssb / (len(sub) - 1)) / msw if msw > 1e-30 else 0.0), float(len(sub) - 1), float(nt - len(sub)), max(0.0, min(1.0, (ssb - (len(sub) - 1) * msw) / max(1e-30, ssb + ssw + msw)))
def multigroup_test(groups: dict[str, Sequence[Any]] | Sequence[Sequence[Any]], posthoc_correction: str = "holm", seed: int = 42) -> dict[str, Any]:
    """Route One-way ANOVA / Welch ANOVA / Kruskal-Wallis with post-hoc & 95% CI."""
    cmap = [(str(k), _clean(v)) for k, v in (groups.items() if isinstance(groups, dict) else [(f"G{i}", g) for i, g in enumerate(groups)])]
    if len(cmap) < 2 or any(len(v) < 2 for _, v in cmap):
        return _none_test("requires >= 2 groups with n >= 2", df1=None, df2=None, pairwise_results=[], assumption_checks={})
    gs, names = [v for _, v in cmap], [nm for nm, _ in cmap]
    norms, homo = {k: check_normality(v) for k, v in cmap}, check_homogeneity(gs)
    all_norm, any_var = all(n["passed"] is True for n in norms.values()), any(_mean_sd(v)[1] > 0.0 for v in gs)
    rng, n_tot, k, has_q = random.Random(seed), sum(len(v) for v in gs), len(gs), HAS_SCIPY and hasattr(sp_stats, "studentized_range")
    pairs, pw = [(i, j) for i in range(k) for j in range(i + 1, k)], []
    if all_norm and any_var:
        f_stat, df1, df2, eff = _om2(gs)
        is_homo = homo["passed"] is True
        if not is_homo:
            ws = [len(g) / max(1e-30, _mean_sd(g)[1] ** 2) for g in gs]
            w_sum = math.fsum(ws)
            m_w = math.fsum(w * _mean_sd(g)[0] for w, g in zip(ws, gs)) / w_sum
            lam = math.fsum(((1.0 - w / w_sum) ** 2) / (len(g) - 1) for w, g in zip(ws, gs))
            f_stat, df2 = (math.fsum(w * (_mean_sd(g)[0] - m_w) ** 2 for w, g in zip(ws, gs)) / (k - 1)) / (1.0 + 2.0 * (k - 2) * lam / (k * k - 1)), max(1.0, (k * k - 1) / max(1e-12, 3.0 * lam))
        pv, meth, eff_m = _f_p(f_stat, df1, df2), "oneway_anova" if is_homo else "welch_anova", "omega_squared"
        boots = sorted(_om2([[rng.choice(g) for _ in range(len(g))] for g in gs])[3] for _ in range(300))
        sp_w = math.sqrt(max(1e-30, math.fsum(_centered_ss(g) for g in gs) / max(1.0, n_tot - k)))
        q_name, fb_name = ("tukey_hsd", "pooled_pairwise_t_holm") if is_homo else ("games_howell", "welch_pairwise_t_holm")
        raw_ps = []
        for i, j in pairs:
            (m1, s1), (m2, s2) = _mean_sd(gs[i]), _mean_sd(gs[j])
            v1, v2 = s1 * s1 / len(gs[i]), s2 * s2 / len(gs[j])
            t_v, df_ij = ((m1 - m2) / (sp_w * math.sqrt(1.0 / len(gs[i]) + 1.0 / len(gs[j]))), df2) if is_homo else ((m1 - m2) / math.sqrt(max(1e-30, v1 + v2)), ((v1 + v2) ** 2) / max(1e-30, v1 * v1 / (len(gs[i]) - 1) + v2 * v2 / (len(gs[j]) - 1)))
            raw_ps.append(pr := _t_p_two(abs(t_v), df_ij))
            pw.append({"comparison": f"{names[i]} vs {names[j]}", "method": q_name if has_q else fb_name, "statistic": t_v, "df": df_ij, "p_value": pr, **({"p_adj": _clamp_p(float(sp_stats.studentized_range.sf(abs(t_v) * math.sqrt(2.0), k, df_ij))), "correction_method": q_name} if has_q else {"fallback_note": f"studentized_range unavailable; used {fb_name}"})})
        if not has_q:
            for row, pa in zip(pw, adjust_pvalues(raw_ps, "holm")):
                row["p_adj"], row["correction_method"] = pa, "holm"
    else:
        f_stat, df_kw, pv, eff = _kw_stat(gs)
        df1, df2, meth, eff_m = float(df_kw), None, "kruskal_wallis", "epsilon_squared"
        boots = sorted(_kw_stat([[rng.choice(g) for _ in range(len(g))] for g in gs])[3] for _ in range(300))
        ranks, tie_sum = _ranks_with_ties([x for g in gs for x in g])
        offs = [sum(len(g) for g in gs[:idx]) for idx in range(k + 1)]
        r_means = [math.fsum(ranks[offs[idx]:offs[idx + 1]]) / len(gs[idx]) for idx in range(k)]
        c_tie = (n_tot * (n_tot + 1.0) / 12.0) - tie_sum / (12.0 * max(1, n_tot - 1))
        zs = [(r_means[i] - r_means[j]) / math.sqrt(max(1e-30, c_tie * (1.0 / len(gs[i]) + 1.0 / len(gs[j])))) for i, j in pairs]
        raw_ps = [_norm_p_two(abs(z)) for z in zs]
        pw = [{"comparison": f"{names[i]} vs {names[j]}", "method": f"dunn_{posthoc_correction}", "statistic": z, "df": None, "p_value": pr, "p_adj": pa, "correction_method": posthoc_correction} for (i, j), z, pr, pa in zip(pairs, zs, raw_ps, adjust_pvalues(raw_ps, posthoc_correction))]
    return {"method": meth, "statistic": f_stat, "df1": df1, "df2": df2, "p_value": pv, "estimate": eff, "effect_size": eff, "effect_metric": eff_m, "ci_low": min(eff, _quantile(boots, 0.025)), "ci_high": max(eff, _quantile(boots, 0.975)), "ci_level": 0.95, "pairwise_results": pw, "assumption_checks": {"normality": norms, "homogeneity": homo}, "engine": "scipy+stdlib" if has_q else "stdlib"}
def _hypergeom_p(a: int, r1: int, c1: int, n: int) -> float:
    return math.exp(math.lgamma(r1 + 1) + math.lgamma(n - r1 + 1) + math.lgamma(c1 + 1) + math.lgamma(n - c1 + 1) - math.lgamma(n + 1) - math.lgamma(a + 1) - math.lgamma(r1 - a + 1) - math.lgamma(c1 - a + 1) - math.lgamma(n - r1 - c1 + a + 1))
def categorical_test(table: Sequence[Sequence[Any]]) -> dict[str, Any]:
    """Chi-square or Fisher exact test with Cramer's V, Odds Ratio (2x2), and safety guards."""
    mat = [[float(x) for x in row] for row in table]
    r, c = len(mat), len(mat[0]) if mat else 0
    if r < 2 or c < 2 or any(len(row) != c or any(not math.isfinite(v) or v < 0.0 for v in row) for row in mat):
        return _none_test("invalid contingency table")
    r_sums, c_sums = [sum(row) for row in mat], [sum(mat[i][j] for i in range(r)) for j in range(c)]
    if (n_tot := sum(r_sums)) <= 0.0 or any(s <= 0.0 for s in r_sums + c_sums):
        return _none_test("zero marginal sum detected; test skipped")
    exp = [[r_sums[i] * c_sums[j] / n_tot for j in range(c)] for i in range(r)]
    chi2 = math.fsum(((mat[i][j] - exp[i][j]) ** 2) / exp[i][j] for i in range(r) for j in range(c))
    lt5, min_exp = sum(1 for row in exp for e in row if e < 5.0), min(e for row in exp for e in row)
    df, v_est, se_v, notes = (r - 1) * (c - 1), max(0.0, min(1.0, math.sqrt(chi2 / (n_tot * min(r - 1, c - 1))))), 1.0 / math.sqrt(max(1.0, n_tot)), []
    if r == 2 and c == 2 and min_exp < 5.0:
        a, r1, c1, nt = int(round(mat[0][0])), int(round(r_sums[0])), int(round(c_sums[0])), int(round(n_tot))
        p_obs = _hypergeom_p(a, r1, c1, nt)
        pv, meth = _clamp_p(sum(_hypergeom_p(k, r1, c1, nt) for k in range(max(0, r1 + c1 - nt), min(r1, c1) + 1) if _hypergeom_p(k, r1, c1, nt) <= p_obs * (1.0 + 1e-12))), "fisher_exact"
    else:
        pv, meth = _chi2_p(chi2, df), "pearson_chi2"
        if lt5 > 0:
            notes.append(f"{lt5}/{r * c} cells have expected count < 5 (min={min_exp:.2f})")
    out: dict[str, Any] = {"method": meth, "statistic": chi2 if meth == "pearson_chi2" else None, "df": df if meth == "pearson_chi2" else None, "p_value": pv, "estimate": v_est, "effect_size": v_est, "effect_metric": "cramers_v", "ci_low": max(0.0, v_est - 1.959964 * se_v), "ci_high": min(1.0, v_est + 1.959964 * se_v), "ci_level": 0.95, "engine": "stdlib"}
    if r == 2 and c == 2:
        a, b, c0, d = (v + 0.5 for v in (mat[0][0], mat[0][1], mat[1][0], mat[1][1])) if min(mat[0][0], mat[0][1], mat[1][0], mat[1][1]) == 0.0 else (mat[0][0], mat[0][1], mat[1][0], mat[1][1])
        if min(mat[0][0], mat[0][1], mat[1][0], mat[1][1]) == 0.0:
            notes.append("Haldane-Anscombe +0.5 correction applied for zero cell")
        or_v, se_or = (a * d) / (b * c0), math.sqrt(1.0 / a + 1.0 / b + 1.0 / c0 + 1.0 / d)
        out["odds_ratio"], out["odds_ratio_ci"] = or_v, [math.exp(math.log(or_v) - 1.959964 * se_or), math.exp(math.log(or_v) + 1.959964 * se_or)]
    return {**out, "note": "; ".join(notes)} if notes else out
def correlation_test(xs: Sequence[Any], ys: Sequence[Any], method: str = "auto") -> dict[str, Any]:
    """Two-sided correlation. Exact small-sample Spearman tails assume exchangeability."""
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys, strict=True) if _sf(x) is not None and _sf(y) is not None]
    n = len(pairs)
    if n < 3 or max(p[0] for p in pairs) == min(p[0] for p in pairs) or max(p[1] for p in pairs) == min(p[1] for p in pairs):
        return _none_test("n < 3 or zero variance: correlation skipped", r=None, r_squared=None)
    px, py = [p[0] for p in pairs], [p[1] for p in pairs]
    use_m = ("pearson" if (check_normality(px)["passed"] is True and check_normality(py)["passed"] is True) else "spearman") if method == "auto" else method.lower()
    ux, uy = (_ranks_with_ties(px)[0], _ranks_with_ties(py)[0]) if use_m == "spearman" else (px, py)
    mx, my = math.fsum(ux) / n, math.fsum(uy) / n
    if (den := math.sqrt(math.fsum((a - mx) ** 2 for a in ux) * math.fsum((b - my) ** 2 for b in uy))) <= 1e-30:
        return _none_test("zero rank/value variance", r=None, r_squared=None)
    r, df = max(-1.0, min(1.0, math.fsum((a - mx) * (b - my) for a, b in zip(ux, uy)) / den)), n - 2
    pv = 0.0 if abs(r) >= 1.0 - 1e-12 else _t_p_two(abs(r * math.sqrt(df / max(1e-15, 1.0 - r * r))), df)
    if use_m == "spearman" and (n <= 9 or abs(r) == 1):
        # Doubled centered midranks give integer comparisons even with ties.
        x, y = ([round(2*v-n-1) for v in u] for u in (ux, uy))
        if n <= 9:
            def score(order):
                return abs(sum(a*b for a,b in zip(x,order)))
            obs = score(y)
            pv = sum(score(z) >= obs for z in permutations(y)) / math.factorial(n)
        else:
            # Only attainable perfect alignments contribute to the absolute tail.
            counts = Counter(y)
            signs = 1 + (counts == Counter(-v for v in y))
            pv = signs * math.prod(math.factorial(c) for c in counts.values()) / math.factorial(n)
        return {"method": use_m, "r": r, "estimate": r, "effect_size": r, "r_squared": r*r,
                "df": None, "p_value": pv, "p_method": "exact_permutation_abs", "n": n,
                "ci_low": None, "ci_high": None, "ci_level": None, "engine": "stdlib",
                "note": "Requires exchangeable pairs under independence. Fisher interval withheld for small or perfect rank samples."}
    rc, se = max(-1.0 + 1e-12, min(1.0 - 1e-12, r)), 1.0 / math.sqrt(max(1, n - 3))
    lo, hi = (-1.0, 1.0) if n <= 3 else (min(r, math.tanh(math.atanh(rc) - 1.959964 * se)), max(r, math.tanh(math.atanh(rc) + 1.959964 * se)))
    return {"method": use_m, "r": r, "estimate": r, "effect_size": r, "r_squared": r * r, "df": df, "p_value": pv, "ci_low": lo, "ci_high": hi, "ci_level": 0.95, "engine": "stdlib"}
def _solve_ls(A: list[list[float]], b: list[float]) -> tuple[list[float], list[list[float]] | None, int]:
    m, p = len(A), len(A[0])
    sc = [(cm * math.sqrt(math.fsum((A[i][j] / cm) ** 2 for i in range(m))) if (cm := max(abs(A[i][j]) for i in range(m))) > 0.0 else 0.0) for j in range(p)]
    if any(s <= 0.0 or not math.isfinite(s) for s in sc):
        return [0.0] * p, None, 0
    an = [[A[i][j] / sc[j] for j in range(p)] for i in range(m)]
    xtx = [[math.fsum(an[i][j] * an[i][k] for i in range(m)) for k in range(p)] for j in range(p)]
    aug = [xtx[j][:] + [1.0 if j == k else 0.0 for k in range(p)] + [math.fsum(an[i][j] * b[i] for i in range(m))] for j in range(p)]
    rank = 0
    for col in range(p):
        piv = max(range(col, p), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) <= 1e-12 * max(1.0, max(abs(aug[r][col]) for r in range(col, p))):
            continue
        aug[col], aug[piv] = aug[piv], aug[col]
        aug[col] = [v / aug[col][col] for v in aug[col]]
        for r in range(p):
            if r != col and aug[r][col] != 0.0:
                aug[r] = [aug[r][k] - aug[r][col] * aug[col][k] for k in range(2 * p + 1)]
        rank += 1
    if rank < p:
        return [0.0] * p, None, rank
    beta, inv = [aug[j][2 * p] / sc[j] for j in range(p)], [[aug[j][p + k] / (sc[j] * sc[k]) for k in range(p)] for j in range(p)]
    return ([0.0] * p, None, rank - 1) if not (all(math.isfinite(v) for v in beta) and all(math.isfinite(v) for r in inv for v in r)) else (beta, inv, rank)
def _vif_item(xv: list[list[float]], j: int, p: int, n: int, name: str) -> dict[str, Any]:
    xj = [r[j] for r in xv]
    if max(xj) == min(xj) or p == 1:
        return {"feature": name, "vif": None if max(xj) == min(xj) else 1.0, "collinear": max(xj) == min(xj)}
    x_oth = [[1.0] + [r[k] for k in range(p) if k != j] for r in xv]
    bj, invj, rj_rank = _solve_ls(x_oth, xj)
    sst_j = _centered_ss(xj)
    r2_j = 1.0 if (invj is None or rj_rank < p or sst_j <= 0.0) else 1.0 - math.fsum((xj[i] - math.fsum(x_oth[i][k] * bj[k] for k in range(p))) ** 2 for i in range(n)) / sst_j
    return {"feature": name, "vif": None, "collinear": True} if r2_j >= 1.0 - 1e-12 else {"feature": name, "vif": 1.0 / (1.0 - r2_j), "collinear": False, "high_vif": r2_j >= 0.9}
def ols_regression(X: Sequence[Sequence[Any]], y: Sequence[Any], feature_names: Sequence[str] | None = None) -> dict[str, Any]:
    """Multiple OLS regression with VIF collinearity guard and residual normality check."""
    rows = [([float(v) for v in xr], float(yv)) for xr, yv in zip(X, y, strict=True) if _sf(yv) is not None and all(_sf(v) is not None for v in xr)]
    n, p = len(rows), len(rows[0][0]) if rows else 0
    names = list(feature_names) if feature_names else [f"x{j}" for j in range(p)]
    empty = {"r2": None, "adj_r2": None, "f_stat": None, "df1": p, "df2": max(0, n - p - 1), "p_value": None, "coefficients": [], "vif": [], "residual_normality": None, "engine": "stdlib"}
    if n <= p + 1 or p == 0 or (ss_tot := _centered_ss([r[1] for r in rows])) <= 0.0:
        return {**empty, "note": "insufficient observations (n <= p + 1)" if n <= p + 1 or p == 0 else "zero variance in target y"}
    xv, yv = [r[0] for r in rows], [r[1] for r in rows]
    beta, inv, rank = _solve_ls((design := [[1.0] + r for r in xv]), yv)
    vifs = [_vif_item(xv, j, p, n, names[j]) for j in range(p)]
    if inv is None or rank < p + 1:
        return {**empty, "vif": vifs, "note": "rank-deficient or collinear design matrix"}
    resids = [yv[i] - math.fsum(design[i][k] * beta[k] for k in range(p + 1)) for i in range(n)]
    r2, df1, df2 = max(0.0, min(1.0, 1.0 - (ss_res := math.fsum(r * r for r in resids)) / ss_tot)), p, n - p - 1
    s2, tc = ss_res / df2, _t_crit(df2, 0.95)
    coefs = [{"term": cn, "beta": beta[ki], "se": (se := math.sqrt(max(0.0, s2 * inv[ki][ki]))), "t_stat": (tv := beta[ki] / se if se > 0.0 else None), "p_value": _t_p_two(abs(tv), df2) if tv is not None else None, "ci_low": beta[ki] - tc * se, "ci_high": beta[ki] + tc * se} for ki, cn in enumerate(["intercept"] + names)]
    return {"r2": r2, "adj_r2": 1.0 - (1.0 - r2) * (n - 1) / df2, "f_stat": (f_stat := ((ss_tot - ss_res) / df1) / s2 if s2 > 0.0 else None), "df1": df1, "df2": df2, "p_value": _f_p(f_stat, df1, df2) if f_stat is not None else None, "coefficients": coefs, "vif": vifs, "residual_normality": check_normality(resids), "engine": "stdlib"}
