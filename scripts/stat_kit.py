#!/usr/bin/env python3
"""Pure-stdlib pre-inspection (inspect) and read-only audit (audit) CLI for statistical analysis."""
from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from data_probe import (  # noqa: E402
    URL_RE, classify_role, collect_case_files, detect_scientific_env, find_schema_pollution,
    is_finite_number, key_words, load_json_sig, case_contract, probe_any_table, probe_encoding,
)

EXCLUDED_KEYS = {"case_id", "status", "limits", "uncertainty", "warnings", "errors", "notes", "logs", "sources", "analysis_summary", "change_records", "change_log", "data_hygiene", "reproducibility", "table_name", "reproducible_command", "sql_queries"}
EXCLUDED_PREFIXES = ("missing", "source", "input", "reference")
AUX_TABLE_HINTS = ("dict", "dictionary", "metadata", "glossary", "lookup", "codebook")
ARTIFACT_EXTS = {".csv", ".tsv", ".json", ".jsonl", ".md", ".txt", ".py", ".png", ".pdf", ".svg"}
VALID_STATUSES = {"success", "partial", "needs_review"}
STATS_KEYS = ("statistical_results", "stats_results", "analysis_results", "results_file", "stats_file", "stats_json")
STAT_FIELDS = {"hypothesis_tests", "descriptive_stats", "data_hygiene", "regression_models", "p_value", "p_adj", "estimate_metric", "p_values", "raw_p_values", "odds_ratio"}
SECRET_RES = (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"), re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"), re.compile(r"\bAKIA[0-9A-Z]{16}\b"))
YAML_SECRET_RE = re.compile(r"(?im)^([ \t]*[A-Za-z0-9_.-]*?(?:api[_-]?key|secret[_-]?key|access[_-]?key|private[_-]?key|secret|token|password|passwd)\s*[:=]\s*)(?!(?:true|false|null|none|\d+)\s*$)(['\"]?)[^'\"\r\n#{}[\]]{6,}\2")
OVERCLAIM_RE = re.compile(r"(证明有效|证明存在因果|充分证明|proves?\s+causality|proves?\s+that\s+.*\s+causes|95%\s+of\s+(?:individuals|data|samples)\s+fall\s+within|95%的个体落在该区间)", re.IGNORECASE)

def _non_empty(v: Any) -> bool:
    return v is not None and (True if isinstance(v, (bool, int, float)) else (bool(v.strip()) if isinstance(v, str) else bool(v)))

def _resolve_out(raw: str, result_dir: Path, cwd: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    c1, c2 = (result_dir / p).resolve(), (cwd / p).resolve()
    return c1 if (c1.exists() or not c2.exists()) else c2

def _type_matches(val: Any, expected: str) -> bool:
    if not expected:
        return True
    tmap = {"null": type(None), "string": str, "str": str, "boolean": bool, "bool": bool, "array": list, "list": list, "object": dict, "dict": dict}
    for t in (p.strip().lower() for p in expected.split("|") if p.strip()):
        if (t in ("integer", "int") and isinstance(val, int) and not isinstance(val, bool)) or (t in ("number", "float") and is_finite_number(val)) or (t in tmap and isinstance(val, tmap[t]) and not (t in ("string", "str") and isinstance(val, bool))):
            return True
    return False

def _redact_secrets(text: str) -> str:
    for pat in SECRET_RES:
        text = pat.sub("[REDACTED]", text)
    return YAML_SECRET_RE.sub(r"\1[REDACTED]", text)

def _schema_check(value, spec, errors, warnings, path="result"):
    """Validate the common subset offline and expose unsupported constraints."""
    if spec is False:
        errors.append(f"[Check 1] Forbidden field at {path}")
    if not isinstance(spec, dict):
        return
    advanced = {"anyOf","oneOf","not","if","contains","pattern","patternProperties","uniqueItems",
                "$ref","$dynamicRef","prefixItems","dependentRequired","unevaluatedProperties"}
    encoded = json.dumps(spec) if path == "result" else ""
    if re.search(r'"(?:anyOf|oneOf|not|if)"\s*:', encoded) and not re.search(r'"\$\w*[Rr]ef"', encoded):
        try:
            from jsonschema.validators import validator_for
            validator = validator_for(spec)(spec)
            issues = list(validator.iter_errors(value))
        except Exception:
            pass  # no dependency required, use the subset below
        else:
            errors.extend(f"[Check 1] {list(e.path)} violates {e.validator}" for e in issues)
            return
    if advanced.intersection(spec):
        warnings.append(f"[Check 1] Complex schema at {path} requires review")
    for sub in spec.get("allOf", []):
        _schema_check(value, sub, errors, warnings, path)
    t = spec.get("type", "")
    expected = "|".join(map(str,t)) if isinstance(t, list) else str(t)
    if not _type_matches(value, expected):
        errors.append(f"[Check 1] Type mismatch for {path}, expected {expected}")
        return
    for allowed in (spec.get("enum"), [spec["const"]] if "const" in spec else None):
        if isinstance(allowed, list) and not any(value == v and isinstance(value,bool)==isinstance(v,bool) for v in allowed):
            errors.append(f"[Check 1] Disallowed value for {path}")
    unit = {list:"Items", str:"Length", dict:"Properties"}.get(type(value))
    if unit or is_finite_number(value):
        length = len(value) if unit else value
        low, high = ("min"+unit, "max"+unit) if unit else ("minimum","maximum")
        if length < spec.get(low, -math.inf) or length > spec.get(high, math.inf):
            errors.append(f"[Check 1] {path} violates {low} or {high}")
    if isinstance(value, list) and "items" in spec:
        for i, obj in enumerate(value):
            _schema_check(obj, spec["items"], errors, warnings, f"{path}[{i}]")
    if isinstance(value, dict):
        props = spec.get("properties", {})
        for key in spec.get("required", []):
            if key not in value:
                errors.append(f"[Check 1] Missing/empty required key '{key}' at {path}")
        extra = True if "patternProperties" in spec else spec.get("additionalProperties", True)
        for k, obj in value.items():
            _schema_check(obj, props.get(k, extra), errors, warnings, f"{path}.{k}")

def _collect_risks(tables: list[dict[str, Any]]) -> list[str]:
    alerts: list[str] = []
    for t in tables:
        name = t.get("id") or Path(t.get("path", "")).name
        if not t.get("exists", True) or t.get("corrupted"):
            alerts.append(f"{'MISSING_INPUT' if not t.get('exists', True) else 'CORRUPTED_SQLITE'}:{name}")
            continue
        for st in (t.get("tables") if t.get("kind") == "sqlite" else [t]):
            tl = f"{name}.{st['table_name']}" if st.get("table_name") else str(name)
            for key, tag in (("exact_duplicate_rows", "DUPLICATE_ROWS"), ("non_id_duplicate_rows", "NON_ID_DUPLICATES"), ("ragged_row_count", "RAGGED_ROWS")):
                if (val := st.get(key)) is not None and val > 0:
                    alerts.append(f"{tag}:{tl}:{val}")
            if st.get("duplicate_column_names"):
                alerts.append(f"DUPLICATE_COLUMNS:{tl}:{','.join(st['duplicate_column_names'])}")
            for mm in st.get("type_affinity_mismatches", []):
                alerts.append(f"TYPE_AFFINITY_MISMATCH:{tl}.{mm['column']}:{mm['issue']}")
            for col in st.get("columns", []):
                if col.get("missing_rate", 0.0) >= 0.3:
                    alerts.append(f"HIGH_MISSING:{tl}.{col['name']}:{col['missing_rate']}")
                if col.get("is_zero_variance"):
                    alerts.append(f"ZERO_VARIANCE:{tl}.{col['name']}")
                if col.get("unit_mixed_count", 0) > 0:
                    alerts.append(f"UNIT_MIXED_STR:{tl}.{col['name']}:{col['unit_mixed_count']}")
            for grp in st.get("candidate_grouping_columns", []):
                if grp.get("min_group_n", 999) < 3:
                    alerts.append(f"SMALL_GROUP_N<3:{tl}.{grp['column']}:min={grp['min_group_n']}")
    return alerts

def _fail_msg(msg: str, is_audit: bool = False) -> int:
    obj = {"exit_code": 1, "errors": [msg], "warnings": [], "passes": []} if is_audit else {"error": msg}
    print(json.dumps(obj, ensure_ascii=False))
    return 1

def cmd_inspect(args: argparse.Namespace) -> int:
    """Inspect case.json, input tables/SQLite, constraints, and environment."""
    case_path = Path(args.input).resolve()
    try:
        case_data = load_json_sig(case_path) if case_path.is_file() else None
    except Exception as exc:
        return _fail_msg(f"invalid case.json: {exc}")
    if not isinstance(case_data, dict):
        return _fail_msg(f"missing or non-object case.json: {case_path}")
    case_dir, workdir, warnings = case_path.parent, Path(args.workdir).resolve() if args.workdir else case_path.parent, []
    try:
        contract = case_contract(case_data, case_dir)
    except ValueError as exc:
        return _fail_msg(str(exc))
    task_file = next((p for p in ([Path(args.task).resolve()] if args.task else []) + [case_dir / "task.md", case_dir.parent / "task.md", workdir / "task.md"] if p.is_file()), None)
    task_excerpt = probe_encoding(task_file.read_bytes())[0][:600].strip() if task_file else ""
    res_cands = (case_dir / "environment" / "resources.yaml", case_dir.parent / "environment" / "resources.yaml", workdir / "environment" / "resources.yaml", workdir.parent / "environment" / "resources.yaml", Path("/app/environment/resources.yaml"), Path("/environment/resources.yaml"))
    res_file = next((p for p in res_cands if p.is_file()), None)
    res_excerpt = _redact_secrets(probe_encoding(res_file.read_bytes())[0][:600].strip()) if res_file else ""
    tables, dictionaries, constraints, docs = [], [], [], []
    for hint, fpath in collect_case_files(case_data, case_dir, workdir, case_path=case_path):
        role = classify_role(hint, fpath)
        if role == "tables":
            entry: dict[str, Any] = {"id": fpath.stem, "path": str(fpath), "exists": fpath.exists()}
            if fpath.is_file():
                try:
                    entry.update(probe_any_table(fpath))
                except Exception as exc:
                    warnings.append(f"Failed probing {fpath.name}: {exc}")
                    entry["corrupted"] = True
            else:
                warnings.append(f"Declared input table missing: {fpath}")
            tables.append(entry)
        else:
            snippet = probe_encoding(fpath.read_bytes())[0][:300].strip() if fpath.is_file() else ""
            {"dictionaries": dictionaries, "constraints": constraints, "docs": docs}[role].append({"path": str(fpath), "exists": fpath.exists(), "excerpt": snippet})
    payload = {"case_id": str(case_data.get("case_id") or ""), "output_contract": contract, "tables": tables, "dictionaries": dictionaries, "constraints_files": constraints, "docs": docs, "risk_alerts": _collect_risks(tables), "task_md_excerpt": task_excerpt, "env": {"python_version": sys.version.split()[0], "resources_yaml_found": res_file is not None, "resources_yaml_path": str(res_file) if res_file else None, "resources_yaml_excerpt": res_excerpt, "packages": detect_scientific_env()}, "warnings": warnings}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0

def _collect_declared_artifacts(result_data: dict[str, Any], explicit_keys: list[str], result_dir: Path, cwd: Path) -> list[tuple[str, Path]]:
    items: list[tuple[str, Path]] = []
    def _walk(node: Any, key_name: str) -> None:
        low = key_name.lower()
        if low in EXCLUDED_KEYS or any(low.startswith(p) for p in EXCLUDED_PREFIXES):
            return
        if isinstance(node, dict):
            for k, v in node.items():
                _walk(v, str(k))
        elif isinstance(node, list):
            for x in node:
                _walk(x, key_name)
        elif isinstance(node, str) and node.strip():
            s = node.strip()
            if len(s) >= 260 or URL_RE.match(s) or (" " in s and ("--" in s or s.lower().startswith(("python ", "python3 ", "bash ", "sh ", "rscript ")))):
                return
            if key_name not in explicit_keys and (" " in s or "\n" in s) and not _stat_key(key_name):
                return
            if Path(s).suffix.lower() in ARTIFACT_EXTS or key_name in explicit_keys:
                items.append((key_name, _resolve_out(s, result_dir, cwd)))
    _walk(result_data, "")
    return items

def _recheck(d, path, errors, warnings):
    """Check explicit identities only. Allow rounding and skip ambiguous test families."""
    def compare(key, value, expected, tol=.0015):
        if is_finite_number(value) and not math.isclose(value, expected, rel_tol=.01, abs_tol=tol):
            errors.append(f"[Check 5] {path} {key}={value:g}, expected {expected:.8g}")
    def numbers(*keys):
        return all(is_finite_number(d.get(k)) for k in keys)
    method = str(d.get("method",d.get("test",""))).lower().replace("-", "_")
    raw = d.get("p_value",d.get("p"))
    alt = str(d.get("alternative",d.get("sidedness","two-sided"))).lower().replace("_","-")
    if (is_finite_number(raw) and alt in {"two-sided","two sided","two.sided","both"}
            and not d.get("one_sided") and d.get("tails",2)==2 and not d.get("adjusted")
            and str(d.get("p_method","")).lower() in {"","t","parametric","student_t"}):
        stat, df = None, d.get("df")
        if method in {"paired_t","student_t","welch_t","two_sample_t","one_sample_t","ttest_ind","ttest_rel"}:
            stat = d.get("statistic",d.get("t_stat"))
        elif method in {"pearson","pearson_r"} and numbers("n") and d["n"]>2:
            r = d.get("r",d.get("pearson_r",d.get("statistic")))
            if is_finite_number(r) and abs(r)<1 and df in (None,d["n"]-2):
                df = d["n"]-2
                stat = r*math.sqrt(df/(1-r*r))
        if is_finite_number(stat) and is_finite_number(df) and df>0:
            from stat_methods import _t_p_two
            compare("p",raw,_t_p_two(abs(stat),df),.003)
    metric = str(d.get("estimate_metric","")).lower()
    direction = str(d.get("direction","a-b")).lower().replace(" ","").replace("−","-")
    if direction in {"a-b","b-a"} and not (d.get("adjusted") or d.get("weighted")):
        sign = 1 if direction=="a-b" else -1
        if metric in {"mean_diff","mean_difference"} and numbers("mean_a","mean_b"):
            compare("mean_diff",d.get("estimate"),sign*(d["mean_a"]-d["mean_b"]))
        if metric=="risk_difference" and numbers("events_a","n_a","events_b","n_b") and min(d["n_a"],d["n_b"])>0:
            compare(metric,d.get("estimate"),sign*(d["events_a"]/d["n_a"]-d["events_b"]/d["n_b"]))
        if numbers("a","b","c","d","odds_ratio") and min(d[k] for k in "abcd")>0 and not d.get("correction"):
            odds = (d["a"]/d["b"])*(d["d"]/d["c"])
            if odds>0:
                compare("odds_ratio",d["odds_ratio"],odds if sign==1 else 1/odds)
    mc = d.get("multiple_comparison",{})
    mc = mc if isinstance(mc,dict) else {"method":mc}
    size = mc.get("family_size",d.get("family_size"))
    rule = str(mc.get("method") or d.get("correction_method","")).lower().replace("-","_")
    ps, qa = d.get("p_values",d.get("raw_p_values")), d.get("p_adj_values",d.get("adjusted_p_values"))
    if ps is None:
        rows = d.get("hypothesis_tests")
        if not isinstance(rows,list) or not all(isinstance(t,dict) for t in rows):
            return
        if size is None and not mc.get("complete",d.get("family_complete",False)):
            return
        if len({str(t.get("family_id",t.get("family"))) for t in rows})>1:
            return
        methods = {str(t.get("correction_method",rule)).lower().replace("-","_") for t in rows}
        if len(methods)!=1 or (rule and rule not in methods):
            return
        rule = methods.pop()
        ps,qa = [t.get("p_value",t.get("p")) for t in rows], [t.get("p_adj",t.get("adjusted_p")) for t in rows]
    if (not isinstance(ps,list) or not isinstance(qa,list) or len(ps)!=len(qa) or size not in (None,len(ps))
            or mc.get("complete") is False or d.get("family_complete") is False
            or not all(is_finite_number(x) and 0<=x<=1 for x in ps+qa)):
        return
    order = sorted(range(len(ps)),key=ps.__getitem__)
    if rule not in {"holm","bh","fdr_bh","benjamini_hochberg"}:
        return
    holm = rule=="holm"
    bound = 0. if holm else 1.
    for rank in (range(len(ps)) if holm else reversed(range(len(ps)))):
        i = order[rank]
        bound = max(bound,(len(ps)-rank)*ps[i]) if holm else min(bound,len(ps)*ps[i]/(rank+1))
        compare(f"{rule} p_adj[{i}]",qa[i],min(1.,bound),.0005*(len(ps)+1))

def _audit_math_node(node: Any, path_str: str, is_success: bool, errors: list[str], warnings: list[str]) -> None:
    if is_success and isinstance(node, float) and not math.isfinite(node):
        errors.append(f"[Check 5] Non-finite float at {path_str}")
    if isinstance(node, list):
        for i, item in enumerate(node):
            _audit_math_node(item, f"{path_str}[{i}]", is_success, errors, warnings)
        return
    if not isinstance(node, dict):
        return
    for k, v in node.items():
        if isinstance(v, str) and v.strip().lower() in ("nan", "inf", "-inf", "infinity") and is_success:
            errors.append(f"[Check 5] NaN/Inf string at {path_str}.{k}")
        if is_finite_number(v):
            fv, kl = float(v), k.lower()
            if kl in ("p_value", "p", "p_adj", "adjusted_p", "p_corrected") and not (0.0 <= fv <= 1.0):
                errors.append(f"[Check 5] Out-of-range p-value {fv} at {path_str}.{k}")
            if kl in ("df", "df1", "df2", "degrees_of_freedom") and fv <= 0.0:
                errors.append(f"[Check 5] Non-positive df {fv} at {path_str}.{k}")
            if kl in ("sd", "std", "se", "iqr", "mad", "variance") and fv < 0.0:
                errors.append(f"[Check 5] Negative dispersion {fv} at {path_str}.{k}")
            if kl in ("r", "pearson_r", "spearman_rho", "rho", "rank_biserial_r") and abs(fv) > 1.0 + 1e-9:
                errors.append(f"[Check 5] Correlation out of [-1,1]: {fv} at {path_str}.{k}")
            if kl in ("eta_squared", "omega_squared", "epsilon_squared", "r_squared", "cramers_v") and not (-0.1 <= fv <= 1.0 + 1e-9):
                errors.append(f"[Check 5] Effect/R2 out of bounds: {fv} at {path_str}.{k}")
        _audit_math_node(v, f"{path_str}.{k}", is_success, errors, warnings)

    _recheck(node, path_str, errors, warnings)
    p_raw = node.get("p_value") if "p_value" in node else node.get("p")
    p_adj = node.get("p_adj") if "p_adj" in node else (node.get("adjusted_p") if "adjusted_p" in node else node.get("p_corrected"))
    if is_finite_number(p_raw) and is_finite_number(p_adj) and float(p_adj) + 1e-9 < float(p_raw):
        errors.append(f"[Check 5] Adjusted p ({p_adj}) < raw p ({p_raw}) at {path_str}")
    ci_lo = node.get("ci_low") if "ci_low" in node else node.get("ci_lower")
    ci_hi = node.get("ci_high") if "ci_high" in node else node.get("ci_upper")
    if is_finite_number(ci_lo) and is_finite_number(ci_hi):
        lo, hi = float(ci_lo), float(ci_hi)
        if lo > hi:
            errors.append(f"[Check 5] Inverted CI [{lo}, {hi}] at {path_str}")
        else:
            for ek in ("estimate", "mean_diff", "effect_size", "r", "rho", "beta", "value"):
                if is_finite_number(node.get(ek)):
                    ev = float(node[ek])
                    if not (lo - 1e-6 <= ev <= hi + 1e-6):
                        (warnings if ek == "effect_size" else errors).append(f"[Check 5] Estimate {ek}={ev} outside CI [{lo}, {hi}] at {path_str}")
                    break

Source = tuple[Path, str, int]  # resolved file, literal SQLite table (empty for flat files), rows

def _match_source_rows(hygiene: dict, tables: list[Source], case_dir: Path, warnings: list[str]) -> int | None:
    name = str(hygiene.get("table_name") or "").strip().casefold()
    src = str(hygiene.get("source_file") or "").strip().replace("\\", "/")
    if src:
        if "/" in src:
            path = (case_dir / src).resolve()
            tables = [t for t in tables if t[0] == path]
        else:
            tables = [t for t in tables if t[0].name.casefold() == src.casefold()]
    if name:
        exact = [t for t in tables if (t[1] or t[0].name).casefold() == name]
        matches = exact or [t for t in tables if name in (
            {f"{t[0].name}.{t[1]}".casefold(), f"{t[0].stem}.{t[1]}".casefold()} if t[1]
            else {t[0].stem.casefold(), t[0].as_posix().casefold()})]
    else:
        matches = [t for t in tables if not any(h in (t[1] or t[0].name).lower() for h in AUX_TABLE_HINTS)] or tables
    if len(matches) == 1:
        return matches[0][2]
    if matches or name or src:
        warnings.append(f"[Check 3] Cannot identify a unique source for {src!r}/{name!r} ({len(matches)} matches). Verify source_file, table_name and n_raw.")
    return None

def _audit_stats_payload(stats_obj: Any, status: str, input_tables: list[Source], errors: list[str], warnings: list[str], case_dir: Path = Path(".")) -> None:
    is_success = status == "success"
    if not isinstance(stats_obj, dict):
        errors.append("[Check 5] Statistical results JSON must be an object.")
        return
    _audit_math_node(stats_obj, "stats", is_success, errors, warnings)

    hygiene = stats_obj.get("data_hygiene")
    if isinstance(hygiene, dict):
        imp = str(hygiene.get("imputation_method") or hygiene.get("missing_handling") or "").lower()
        if any(w in imp for w in ("fill_zero", "zero_fill", "impute_zero", "replace_with_0")):
            errors.append(f"[Check 4] Prohibited zero-imputation declared: {imp}")
        n_raw, n_rem, n_dedup, n_miss, n_val = hygiene.get("n_raw"), hygiene.get("n_removed"), hygiene.get("n_after_dedup"), hygiene.get("n_missing"), hygiene.get("n_valid")
        repro = stats_obj.get("reproducibility") if isinstance(stats_obj.get("reproducibility"), dict) else {}
        raw_sql = repro.get("sql_queries") if repro.get("sql_queries") is not None else hygiene.get("sql_queries")
        sql_q = " ".join(str(x) for x in raw_sql) if isinstance(raw_sql, list) else str(raw_sql or "")
        src_rows = _match_source_rows(hygiene, input_tables, case_dir, warnings) if is_finite_number(n_raw) else None
        has_join = bool(re.search(r"\bJOIN\b", sql_q, re.IGNORECASE))
        if is_finite_number(n_raw) and src_rows is not None:
            nr = int(n_raw)
            if nr > src_rows and not has_join:
                errors.append(f"[Check 3] n_raw={n_raw} mismatches probed input rows={src_rows}")
            elif nr < src_rows:
                (warnings if (sql_q.strip() or str(hygiene.get("filter_rule") or "").strip()) else errors).append(f"[Check 3] n_raw={n_raw} < source_rows={src_rows}" if sql_q.strip() or str(hygiene.get("filter_rule") or "").strip() else f"[Check 3] n_raw={n_raw} mismatches probed input rows={src_rows}")
        if all(is_finite_number(x) for x in (n_raw, n_rem, n_dedup)) and int(n_raw) - int(n_rem) != int(n_dedup):
            errors.append(f"[Check 4] Sample conservation mismatch: {n_raw} - {n_rem} != {n_dedup}")
        if is_finite_number(n_raw) and is_finite_number(n_val) and int(n_val) > int(n_raw):
            errors.append(f"[Check 4] n_valid={n_val} exceeds n_raw={n_raw}")
        if all(is_finite_number(x) for x in (n_dedup, n_miss, n_val)) and int(n_val) + int(n_miss) != int(n_dedup):
            errors.append(f"[Check 4] Valid+missing mismatch: {n_val} + {n_miss} != {n_dedup}")

    tests = stats_obj.get("hypothesis_tests")
    if isinstance(tests, list) and tests:
        has_assump, eff_top, ci_top, has_mc = bool(stats_obj.get("assumption_checks")), stats_obj.get("effect_sizes"), stats_obj.get("confidence_intervals"), bool(stats_obj.get("multiple_comparison"))
        has_eff = (isinstance(eff_top, list) and len(eff_top) >= len(tests)) or (isinstance(eff_top, dict) and bool(eff_top))
        has_ci = (isinstance(ci_top, list) and len(ci_top) >= len(tests)) or (isinstance(ci_top, dict) and bool(ci_top))
        t_kw = ("two_sample_t", "two-sample t", "student_t", "welch_t", "t_test", "ttest_ind", "independent_t", "unpaired_t")
        for i, t in enumerate(tests):
            if not isinstance(t, dict):
                continue
            mname = str(t.get("method") or t.get("test") or "").lower()
            gcnt = t.get("group_count") if "group_count" in t else (len(t["groups"]) if isinstance(t.get("groups"), list) else 0)
            is_two_t = any(w in mname for w in t_kw) and not any(ex in mname for ex in ("paired", "one_sample", "one-sample", "posthoc"))
            uncorr = t.get("p_adj") is None and t.get("adjusted_p") is None and not t.get("correction_method")
            if isinstance(gcnt, int) and not isinstance(gcnt, bool) and gcnt >= 3 and is_two_t and uncorr:
                errors.append(f"[Check 6] Uncorrected two-sample t-test used for {gcnt} groups at hypothesis_tests[{i}]")
            if (mname == "none" and t.get("estimate_metric") in {"median_diff","median_paired_diff"}
                    and is_finite_number(t.get("estimate")) and t.get("p_value") is None and _non_empty(t.get("note"))):
                warnings.append(f"[Check 6] Descriptive median without inference at hypothesis_tests[{i}]")
                continue
            if not (has_assump or t.get("assumption_checks")):
                (errors if is_success else warnings).append(f"[Check 6] Missing assumption_checks for hypothesis_tests[{i}]")
            direct = is_finite_number(t.get("estimate")) and _non_empty(t.get("estimate_metric"))
            if not (has_eff or t.get("effect_size") is not None or direct):
                (errors if is_success else warnings).append(f"[Check 6] Missing effect_size for hypothesis_tests[{i}]")
            if not (has_ci or t.get("ci_low") is not None or t.get("ci") is not None):
                allowed = ({"exact_permutation","exact_inversions","scipy_kendalltau","normal_tie_corrected"}
                           if mname == "kendall" else {"exact_permutation_abs","exact_sign_flip","exact_label_permutation","normal_approx"})
                explained = mname in {"kendall","spearman","wilcoxon_signed_rank","mann_whitney_u"} and t.get("p_method") in allowed and _non_empty(t.get("note"))
                (errors if is_success and not explained else warnings).append(f"[Check 6] Missing confidence interval for hypothesis_tests[{i}]")
        tests = [t for t in tests if not (isinstance(t,dict) and t.get("method") in {"newcombe_wilson","none"} and t.get("p_value") is None)]
        if len(tests) > 1 and not (has_mc or all(isinstance(t, dict) and (t.get("p_adj") is not None or t.get("adjusted_p") is not None or t.get("correction_method")) for t in tests)):
            (errors if is_success else warnings).append(f"[Check 6] Multiple tests (m={len(tests)}) without multiple_comparison correction")

def _stat_key(key: str) -> bool:
    return key in STATS_KEYS or not {"stats","statistics","statistical"}.isdisjoint(key_words(key))

def _stat_fields(obj):
    return STAT_FIELDS.intersection(obj) or ("p" in obj and {"method","test","statistic","tau","rho","r"}.intersection(obj))

def _stat_records(key: str, value: Any, origin: str, errors: list[str]) -> list[tuple[str, dict]]:
    """Only statistical keys or recognizable contents establish a statistical role."""
    named = _stat_key(key)
    entries = value if isinstance(value, list) else [value]
    if named and origin and not any((isinstance(v, dict) and v) or
                                    (isinstance(value, list) and is_finite_number(v)) for v in entries):
        errors.append(f"[Check 5] Missing statistical records in {origin}")
    records = []
    def visit(obj, label):
        if isinstance(obj, list):
            for i, item in enumerate(obj):
                visit(item, f"{label}[{i}]")
        elif isinstance(obj, dict):
            if named or _stat_fields(obj):
                records.append((label, obj))
                return  # _audit_math_node will descend from here
            for k, v in obj.items():
                if k not in EXCLUDED_KEYS and not k.startswith(EXCLUDED_PREFIXES):
                    visit(v, f"{label}.{k}")
    visit(value, origin or key)
    return records

def cmd_audit(args: argparse.Namespace) -> int:
    """Run read-only Check 1-8 audit on result.json and declared statistical/report artifacts."""
    errors, warnings, passes = [], [], []
    case_path, res_path, cwd = Path(args.input).resolve(), Path(args.output).resolve(), Path.cwd().resolve()
    try:
        case_data = load_json_sig(case_path)
    except Exception as exc:
        return _fail_msg(f"[Check 1] Invalid case.json: {exc}", True)
    try:
        res_data = load_json_sig(res_path)
    except Exception as exc:
        return _fail_msg(f"[Check 1] Invalid result.json: {exc}", True)
    if not isinstance(res_data, dict):
        return _fail_msg("[Check 1] result.json must be a JSON object.", True)
    if not isinstance(case_data, dict):
        return _fail_msg("[Check 1] case.json must be a JSON object.", True)
    try:
        contract = case_contract(case_data, case_path.parent)
    except ValueError as exc:
        return _fail_msg(f"[Check 1] {exc}", True)
    raw_contract = contract.get("schema", {})
    schema = contract["kind"] == "json_schema"
    default = contract["kind"] == "none"
    closed = raw_contract.get("additionalProperties") is False
    if schema:
        try:
            _schema_check(res_data, raw_contract, errors, warnings)
        except (TypeError, ValueError, AttributeError) as exc:
            return _fail_msg(f"[Check 1] Invalid output_contract: {exc}", True)
    exp_cid, got_cid = str(case_data.get("case_id") or ""), str(res_data.get("case_id") or "")
    if exp_cid and (default or "case_id" in res_data) and got_cid != exp_cid:
        errors.append(f"[Check 1] case_id mismatch: expected '{exp_cid}', got '{got_cid}'")
    status = str(res_data.get("status") or "").strip()
    status_specs = [part.get("properties", {}).get("status") for part in [raw_contract, *raw_contract.get("allOf", [])] if isinstance(part, dict)]
    custom = any(isinstance(s,dict) and ("enum" in s or "const" in s) for s in status_specs)
    if not custom and status not in VALID_STATUSES and ("status" in res_data or default):
        errors.append(f"[Check 1] Invalid status '{status}', must be one of {sorted(VALID_STATUSES)}")
    if status not in VALID_STATUSES:
        status = "success"  # custom and omitted labels retain full scientific checks
    if pollution := find_schema_pollution(res_data, raw_contract if schema else None):
        errors.append(f"[Check 1] JSON Schema meta-keywords leaked: {pollution}")
    fields = [] if schema else list(contract["required_keys"])
    if contract["kind"] == "none" and status != "success":
        fields = ["case_id", "status"]
    for rk in fields:
        val = res_data.get(rk)
        ok_chg = rk.lower() in ("change_records", "change_log") and isinstance(val, list)
        if rk not in res_data or (not schema and not ok_chg and not _non_empty(val)):
            errors.append(f"[Check 1] Missing/empty required key '{rk}'")
        elif rk in contract["field_types"] and not _type_matches(val, contract["field_types"][rk]):
            errors.append(f"[Check 1] Type mismatch for '{rk}': expected {contract['field_types'][rk]}")
        elif rk in contract.get("paths", {}):
            target = contract["paths"][rk]
            if not isinstance(val, str) or _resolve_out(val, res_path.parent, cwd) != _resolve_out(target, res_path.parent, cwd):
                errors.append(f"[Check 1] Wrong path for '{rk}': expected {target}")
    if not closed and "change_records" not in res_data and "change_log" not in res_data:
        warnings.append("[Check 1] Missing 'change_records' audit trail.")
    passes.append("[Check 1] Contract & schema check completed.")
    if status in ("partial", "needs_review") and (not closed or {"limits","uncertainty"}.intersection(contract["field_types"])) and not (_non_empty(res_data.get("limits")) or _non_empty(res_data.get("uncertainty"))):
        errors.append(f"[Check 7] Status '{status}' requires non-empty 'limits' or 'uncertainty'")
    input_blockers, input_tables = False, []
    for hint, fp in collect_case_files(case_data, case_path.parent, case_path.parent, case_path=case_path):
        if classify_role(hint, fp) == "tables":
            if not fp.is_file():
                input_blockers = True
            else:
                try:
                    pr = probe_any_table(fp)
                except Exception:
                    pr = {"corrupted": True}
                if pr.get("corrupted"):
                    input_blockers = True
                elif pr.get("kind") == "sqlite":
                    input_tables.extend((fp, st["table_name"], st["row_count"]) for st in pr.get("tables", []))
                else:
                    input_tables.append((fp, "", pr.get("row_count", 0)))
    if input_blockers and status == "success":
        errors.append("[Check 7] Missing or corrupted input table detected, cannot report status='success'")
    stats = []
    root = {}
    for key, obj in res_data.items():
        nested = [] if key in EXCLUDED_KEYS or key in STAT_FIELDS else _stat_records(key, obj, "", errors)
        if nested:
            stats.extend(nested)
        else:
            root[key] = obj
    if _stat_fields(root):
        stats.append(("result.json", root))
    artifacts = {}
    for key, ap in _collect_declared_artifacts(res_data, contract["explicit_artifact_keys"], res_path.parent, cwd):
        if ap not in artifacts or _stat_key(key):
            artifacts[ap] = key
    if args.report:
        artifacts.setdefault(Path(args.report).resolve(), "report")
    if args.stats:
        artifacts[Path(args.stats).resolve()] = "stats_file"
    for ap, key in artifacts.items():
        if not ap.is_file() or ap.stat().st_size == 0:
            errors.append(f"[Check 2] Declared artifact missing or empty ({key}): {ap}")
            continue
        suf, raw = ap.suffix.lower() or (".json" if _stat_key(key) else ""), ap.read_bytes()
        if suf == ".png":
            w, h = (int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")) if len(raw) >= 24 else (0, 0)
            if not (raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 256 and raw[12:16] == b"IHDR" and w > 0 and h > 0):
                errors.append(f"[Check 2] Invalid or blank PNG ({key}): {ap.name}")
        elif suf == ".pdf" and not raw.startswith(b"%PDF"):
            errors.append(f"[Check 2] Invalid PDF header ({key}): {ap.name}")
        elif suf in (".json", ".jsonl", ".md", ".txt", ".py", ".csv", ".tsv", ".svg"):
            txt, _, _, rep = probe_encoding(raw)
            if suf in (".json", ".jsonl"):
                try:
                    obj = json.loads(txt) if suf == ".json" else [json.loads(line) for line in txt.splitlines() if line.strip()]
                    stats.extend(_stat_records(key, obj, ap.name, errors))
                except ValueError as exc:
                    role = "statistical results JSON" if _stat_key(key) else "JSON artifact"
                    errors.append(f"[Check 5] Invalid {role} ({ap.name}): {exc}")
            if rep:
                errors.append(f"[Check 8] Replacement char U+FFFD in {ap.name}")
            if suf == ".svg" and "<svg" not in txt.lower():
                errors.append(f"[Check 2] Invalid SVG content ({key}): {ap.name}")
            if any(pat.search(txt) for pat in SECRET_RES):
                errors.append(f"[Check 8] Potential secret leaked in {ap.name}")
            if suf == ".py":
                try:
                    ast.parse(txt, filename=ap.name)
                except SyntaxError as exc:
                    errors.append(f"[Check 8] Python syntax error in {ap.name}: {exc.msg} (line {exc.lineno})")
            if suf == ".md" and OVERCLAIM_RE.search(txt):
                warnings.append(f"[Check 7] Potential causal/CI overclaim wording in {ap.name}")
    passes.append(f"[Check 2/8] Checked {len(artifacts)} declared artifact(s).")
    for origin, obj in stats:
        issues, notes = [], []
        _audit_stats_payload(obj, status, input_tables, issues, notes, case_path.parent)
        errors.extend(f"{msg} ({origin})" for msg in issues)
        warnings.extend(f"{msg} ({origin})" for msg in notes)
    if stats:
        passes.append(f"[Check 3-6] Audited {len(stats)} statistical record(s).")
    elif not closed and status == "success" and not (_non_empty(res_data.get("sources")) or _non_empty(res_data.get("reproducibility"))):
        (errors if default else warnings).append("[Check 3] Missing 'sources' or 'reproducibility' provenance.")
    code = 1 if errors else 0
    print(json.dumps({"exit_code": code, "errors": errors, "warnings": warnings, "passes": passes}, ensure_ascii=False, indent=2))
    return code

def main() -> int:
    parser = argparse.ArgumentParser(description="Statistical analysis inspect & audit CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_ins = sub.add_parser("inspect")
    for a, kw in (("--input", {"required": True}), ("--workdir", {"default": ""}), ("--task", {"default": ""})):
        p_ins.add_argument(a, **kw)
    p_aud = sub.add_parser("audit")
    for a, kw in (("--input", {"required": True}), ("--output", {"required": True}), ("--stats", {"default": ""}), ("--report", {"default": ""})):
        p_aud.add_argument(a, **kw)
    ns = parser.parse_args()
    return cmd_inspect(ns) if ns.cmd == "inspect" else cmd_audit(ns)

if __name__ == "__main__":
    sys.exit(main())
