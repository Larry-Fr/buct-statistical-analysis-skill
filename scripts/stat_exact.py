"""Optional, standard-library contrasts for independent arms, pairs and whole units."""
import math
from collections.abc import Mapping
from statistics import NormalDist


def risk_difference(events_a, n_a, events_b, n_b):
    """Independent binomial risks A minus B, Newcombe method 10 without continuity correction."""
    z = NormalDist().inv_cdf(.975)

    def wilson(k, n):
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or
               not math.isfinite(v) or v != int(v) for v in (k, n)) or not 0 <= k <= n or n == 0:
            raise ValueError("Expected integer events and positive totals with 0 <= events <= total")
        p = k / n
        mid = (k + z*z/2) / (n + z*z)
        half = z * math.sqrt(k * (1-p) + z*z/4) / (n + z*z)
        return p, 0. if k == 0 else mid-half, 1. if k == n else mid+half

    a, la, ua = wilson(events_a, n_a)
    b, lb, ub = wilson(events_b, n_b)
    delta = a - b
    return dict(method="newcombe_wilson", estimate=delta, estimate_metric="risk_difference",
                events_a=events_a, n_a=n_a, events_b=events_b, n_b=n_b, risk_a=a, risk_b=b,
                ci_low=max(-1., delta - math.hypot(a-la, ub-b)),
                ci_high=min(1., delta + math.hypot(ua-a, b-lb)), ci_level=.95, p_value=None,
                note="Independent groups. Risk A minus risk B on the proportion scale.")


def _finite(x):
    return isinstance(x, (float, int)) and not isinstance(x, bool) and math.isfinite(x)


def paired_sign(a, b):
    """Two-sided exact sign test of P(A > B | A != B) = 1/2 in independent pairs."""
    if __package__:
        from .stat_methods import _betainc
    else:
        from stat_methods import _betainc
    pos = neg = ties = excluded = 0
    for x, y in zip(a, b, strict=True):
        if not (_finite(x) and _finite(y)):
            excluded += 1
        elif x > y:
            pos += 1
        elif x < y:
            neg += 1
        else:
            ties += 1
    n = pos + neg
    result = dict(method="paired_sign", positive=pos, negative=neg, ties=ties, excluded=excluded,
                  n_nonzero=n, estimate_metric="positive_probability_given_nonzero",
                  ci_method="clopper_pearson", p_method="exact_binomial_two_sided")
    if not n:
        return dict(result, estimate=None, ci_low=None, ci_high=None, ci_level=None, p_value=None,
                    note="No nonzero finite pairs. The conditional probability is undefined.")

    def lower(k):
        if not k:
            return 0.
        lo, hi = 0., 1.
        for _ in range(60):
            p = (lo+hi)/2
            if _betainc(k, n-k+1, p) < .025:
                lo = p
            else:
                hi = p
        return (lo+hi)/2

    k = min(pos, neg)
    pv = 1. if 2*k >= n-1 else 2 * _betainc(n-k, k+1, .5)
    return dict(result, estimate=pos/n, ci_low=lower(pos), ci_high=1-lower(neg), ci_level=.95,
                p_value=pv, note="P(A > B) among non-tied finite pairs. Excludes incomplete pairs and ties.")


def leave_one_out(units, analyze, threshold=None, alpha=.05):
    """Each item is a whole independent unit. A mapping supplies IDs, a sequence uses indices.

    analyze(list_of_values) returns estimate and optionally p_value. Return None for an
    unestimable fit. Unexpected callback errors propagate. Compare estimate >= threshold.
    """
    if not _finite(alpha) or not 0 < alpha < 1 or (threshold is not None and not _finite(threshold)):
        raise ValueError("Expected 0 < alpha < 1 and a finite threshold")
    pairs = list(units.items() if isinstance(units, Mapping) else enumerate(units))
    values = [v for _, v in pairs]

    def fit(rows):
        result = (analyze(rows) if rows else None) or {}
        x, p = result.get("estimate"), result.get("p_value")
        return x if _finite(x) else None, p if _finite(p) and 0 <= p <= 1 else None

    base, p0 = fit(values[:])
    valid, missing = [], []
    for i, (key, _) in enumerate(pairs):
        x, p = fit(values[:i] + values[i+1:])
        if x is None:
            missing.append(key)
        else:
            valid.append((key, x, p))

    def changed(check):
        if base is None:
            return None
        flags = [check(x, p) for _, x, p in valid]
        return True if any(flags) else None if missing or None in flags else False

    effects = [x for _, x, _ in valid]
    def sign(x):
        return (x > 0) - (x < 0)

    return dict(method="leave_one_out", estimate=base, p_value=p0, n_units=len(pairs),
                estimate_min=min(effects, default=None), estimate_max=max(effects, default=None),
                most_influential=max(valid, key=lambda row: abs(row[1]-base))[0]
                if valid and base is not None else None,
                direction_changed=changed(lambda x,p: sign(x) != sign(base)),
                significance_changed=changed(lambda x,p: None if p0 is None or p is None
                                             else (p < alpha) != (p0 < alpha)),
                threshold_crossed=None if threshold is None else changed(
                    lambda x,p: (x >= threshold) != (base >= threshold)),
                threshold=threshold, alpha=alpha, unavailable_units=missing,
                note="Valid refits only. Null flags mean unknown or inapplicable. Keep all eligible units.")
