#!/usr/bin/env python3
"""Pure-stdlib pre-inspection (inspect) and read-only audit (audit) CLI for statistical analysis."""

from __future__ import annotations

import argparse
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
    classify_role,
    collect_case_files,
    detect_scientific_env,
    find_schema_pollution,
    is_finite_number,
    load_json_sig,
    parse_output_contract,
    probe_any_table,
    probe_encoding,
)

EXCLUDED_KEYS = {"case_id", "status", "limits", "uncertainty", "warnings", "errors", "notes", "logs", "sources", "analysis_summary"}
EXCLUDED_PREFIXES = ("missing", "source", "input", "reference")
ARTIFACT_EXTS = {".csv", ".tsv", ".json", ".jsonl", ".md", ".txt", ".py", ".png", ".pdf", ".svg"}
VALID_STATUSES = {"success", "partial", "needs_review"}
STATS_KEYS = ("statistical_results", "stats_results", "analysis_results", "results_file", "stats_file", "stats_json")
REPORT_KEYS = ("analysis_report", "report", "interpretation_report", "report_file", "report_md")
SECRET_RES = (
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)
OVERCLAIM_RE = re.compile(
    r"(证明有效|证明存在因果|充分证明|proves?\s+causality|proves?\s+that\s+.*\s+causes|95%\s+of\s+(?:individuals|data|samples)\s+fall\s+within|95%的个体落在该区间)",
    re.IGNORECASE,
)


def _non_empty(v: Any) -> bool:
    if v is None:
        return False
    if isinstance(v, (bool, int, float)):
        return True
    if isinstance(v, str):
        return bool(v.strip())
    return bool(v)


def _resolve_out(raw: str, result_dir: Path, cwd: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    c1, c2 = (result_dir / p).resolve(), (cwd / p).resolve()
    return c1 if (c1.exists() or not c2.exists()) else c2


def _type_matches(val: Any, expected: str) -> bool:
    if not expected:
        return True
    tmap = {"string": str, "str": str, "boolean": bool, "bool": bool, "array": list, "list": list, "object": dict, "dict": dict}
    for t in (p.strip().lower() for p in expected.split("|") if p.strip()):
        if (t in ("integer", "int") and isinstance(val, int) and not isinstance(val, bool)) or (
            t in ("number", "float") and is_finite_number(val)
        ) or (t in tmap and isinstance(val, tmap[t]) and not (t in ("string", "str") and isinstance(val, bool))):
            return True
    return False


def _collect_risks(tables: list[dict[str, Any]]) -> list[str]:
    alerts: list[str] = []
    for t in tables:
        name = t.get("id") or Path(t.get("path", "")).name
        if not t.get("exists", True):
            alerts.append(f"MISSING_INPUT:{name}")
            continue
        if t.get("corrupted"):
            alerts.append(f"CORRUPTED_SQLITE:{name}")
            continue
        sub_tables = t.get("tables") if t.get("kind") == "sqlite" else [t]
        for st in sub_tables:
            tlabel = f"{name}.{st['table_name']}" if st.get("table_name") else str(name)
            if st.get("exact_duplicate_rows", 0) > 0:
                alerts.append(f"DUPLICATE_ROWS:{tlabel}:{st['exact_duplicate_rows']}")
            for col in st.get("columns", []):
                if col.get("missing_rate", 0.0) >= 0.3:
                    alerts.append(f"HIGH_MISSING:{tlabel}.{col['name']}:{col['missing_rate']}")
                if col.get("is_zero_variance"):
                    alerts.append(f"ZERO_VARIANCE:{tlabel}.{col['name']}")
                if col.get("unit_mixed_count", 0) > 0:
                    alerts.append(f"UNIT_MIXED_STR:{tlabel}.{col['name']}:{col['unit_mixed_count']}")
            for grp in st.get("candidate_grouping_columns", []):
                if grp.get("min_group_n", 999) < 3:
                    alerts.append(f"SMALL_GROUP_N<3:{tlabel}.{grp['column']}:min={grp['min_group_n']}")
    return alerts


def cmd_inspect(args: argparse.Namespace) -> int:
    """Inspect case.json, input tables/SQLite, constraints, and environment."""
    case_path = Path(args.input).resolve()
    try:
        case_data = load_json_sig(case_path) if case_path.is_file() else None
    except Exception as exc:
        print(json.dumps({"error": f"invalid case.json: {exc}"}, ensure_ascii=False))
        return 1
    if not isinstance(case_data, dict):
        print(json.dumps({"error": f"missing or non-object case.json: {case_path}"}, ensure_ascii=False))
        return 1
    case_dir = case_path.parent
    workdir = Path(args.workdir).resolve() if args.workdir else case_dir
    warnings: list[str] = []
    task_file = next((p for p in ([Path(args.task).resolve()] if args.task else []) + [case_dir / "task.md", case_dir.parent / "task.md", workdir / "task.md"] if p.is_file()), None)
    task_excerpt = probe_encoding(task_file.read_bytes())[0][:600].strip() if task_file else ""
    res_file = next((p for p in (case_dir / "environment" / "resources.yaml", case_dir.parent / "environment" / "resources.yaml", workdir / "environment" / "resources.yaml") if p.is_file()), None)

    tables, dictionaries, constraints, docs = [], [], [], []
    for hint, fpath in collect_case_files(case_data, case_dir, workdir):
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
            item = {"path": str(fpath), "exists": fpath.exists(), "excerpt": snippet}
            {"dictionaries": dictionaries, "constraints": constraints, "docs": docs}[role].append(item)

    payload = {
        "case_id": str(case_data.get("case_id") or ""),
        "output_contract": parse_output_contract(case_data.get("output_contract")),
        "tables": tables,
        "dictionaries": dictionaries,
        "constraints_files": constraints,
        "docs": docs,
        "risk_alerts": _collect_risks(tables),
        "task_md_excerpt": task_excerpt,
        "env": {"python_version": sys.version.split()[0], "resources_yaml_found": res_file is not None, "packages": detect_scientific_env()},
        "warnings": warnings,
    }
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
            if len(s) < 260 and (Path(s).suffix.lower() in ARTIFACT_EXTS or key_name in explicit_keys):
                items.append((key_name, _resolve_out(s, result_dir, cwd)))

    _walk(result_data, "")
    return items


def _audit_math_node(node: Any, path_str: str, is_success: bool, errors: list[str], warnings: list[str]) -> None:
    if isinstance(node, list):
        for i, item in enumerate(node):
            _audit_math_node(item, f"{path_str}[{i}]", is_success, errors, warnings)
        return
    if not isinstance(node, dict):
        return
    for k, v in node.items():
        if isinstance(v, float) and not math.isfinite(v) and is_success:
            errors.append(f"[Check 5] Non-finite float at {path_str}.{k}")
        if isinstance(v, str) and v.strip().lower() in ("nan", "inf", "-inf", "infinity") and is_success:
            errors.append(f"[Check 5] NaN/Inf string at {path_str}.{k}")
        if is_finite_number(v):
            fv = float(v)
            kl = k.lower()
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

    p_raw = node.get("p_value") if "p_value" in node else node.get("p")
    p_adj = node.get("p_adj") if "p_adj" in node else (node.get("adjusted_p") if "adjusted_p" in node else node.get("p_corrected"))
    if is_finite_number(p_raw) and is_finite_number(p_adj) and float(p_adj) + 1e-9 < float(p_raw):
        errors.append(f"[Check 5] Adjusted p ({p_adj}) < raw p ({p_raw}) at {path_str}")

    ci_lo = node.get("ci_low") if "ci_low" in node else (node.get("ci_lower") if "ci_lower" in node else None)
    ci_hi = node.get("ci_high") if "ci_high" in node else (node.get("ci_upper") if "ci_upper" in node else None)
    if is_finite_number(ci_lo) and is_finite_number(ci_hi):
        lo, hi = float(ci_lo), float(ci_hi)
        if lo > hi:
            errors.append(f"[Check 5] Inverted CI [{lo}, {hi}] at {path_str}")
        else:
            for ek in ("estimate", "mean_diff", "effect_size", "r", "rho", "beta", "value"):
                if is_finite_number(node.get(ek)):
                    ev = float(node[ek])
                    if not (lo - 1e-6 <= ev <= hi + 1e-6):
                        errors.append(f"[Check 5] Estimate {ek}={ev} outside CI [{lo}, {hi}] at {path_str}")
                    break


def _audit_stats_payload(stats_obj: Any, status: str, probed_rows: list[int], errors: list[str], warnings: list[str]) -> None:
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
        n_raw, n_rem, n_dedup = hygiene.get("n_raw"), hygiene.get("n_removed"), hygiene.get("n_after_dedup")
        n_miss, n_val = hygiene.get("n_missing"), hygiene.get("n_valid")
        if is_finite_number(n_raw) and len(probed_rows) == 1 and int(n_raw) != probed_rows[0]:
            errors.append(f"[Check 3] n_raw={n_raw} mismatches probed input rows={probed_rows[0]}")
        if all(is_finite_number(x) for x in (n_raw, n_rem, n_dedup)) and int(n_raw) - int(n_rem) != int(n_dedup):
            errors.append(f"[Check 4] Sample conservation mismatch: {n_raw} - {n_rem} != {n_dedup}")
        if is_finite_number(n_raw) and is_finite_number(n_val) and int(n_val) > int(n_raw):
            errors.append(f"[Check 4] n_valid={n_val} exceeds n_raw={n_raw}")
        if all(is_finite_number(x) for x in (n_dedup, n_miss, n_val)) and int(n_val) + int(n_miss) != int(n_dedup):
            errors.append(f"[Check 4] Valid+missing mismatch: {n_val} + {n_miss} != {n_dedup}")

    tests = stats_obj.get("hypothesis_tests")
    if isinstance(tests, list) and tests:
        has_assumptions = bool(stats_obj.get("assumption_checks"))
        has_effects = bool(stats_obj.get("effect_sizes"))
        has_cis = bool(stats_obj.get("confidence_intervals"))
        has_mc = bool(stats_obj.get("multiple_comparison"))
        for i, t in enumerate(tests):
            if not isinstance(t, dict):
                continue
            mname = str(t.get("method") or t.get("test") or "").lower()
            gcnt = t.get("group_count") or (len(t["groups"]) if isinstance(t.get("groups"), list) else 0)
            if isinstance(gcnt, int) and gcnt >= 3 and any(w in mname for w in ("two_sample_t", "two-sample t", "student_t", "welch_t")) and "posthoc" not in mname and not (t.get("p_adj") or t.get("adjusted_p")):
                errors.append(f"[Check 6] Uncorrected two-sample t-test used for {gcnt} groups at hypothesis_tests[{i}]")
            if not (has_assumptions or t.get("assumption_checks")):
                (errors if is_success else warnings).append(f"[Check 6] Missing assumption_checks for hypothesis_tests[{i}]")
            if not (has_effects or t.get("effect_size") is not None):
                (errors if is_success else warnings).append(f"[Check 6] Missing effect_size for hypothesis_tests[{i}]")
            if not (has_cis or t.get("ci_low") is not None or t.get("ci") is not None):
                (errors if is_success else warnings).append(f"[Check 6] Missing confidence interval for hypothesis_tests[{i}]")
        if len(tests) > 1 and not (has_mc or all(isinstance(t, dict) and (t.get("p_adj") is not None or t.get("adjusted_p") is not None or t.get("correction_method")) for t in tests)):
            (errors if is_success else warnings).append(f"[Check 6] Multiple tests (m={len(tests)}) without multiple_comparison correction")


def cmd_audit(args: argparse.Namespace) -> int:
    """Run read-only Check 1-8 audit on result.json and declared statistical/report artifacts."""
    errors, warnings, passes = [], [], []
    case_path, res_path = Path(args.input).resolve(), Path(args.output).resolve()
    cwd = Path.cwd().resolve()
    try:
        case_data = load_json_sig(case_path)
    except Exception as exc:
        print(json.dumps({"exit_code": 1, "errors": [f"[Check 1] Invalid case.json: {exc}"], "warnings": [], "passes": []}, ensure_ascii=False))
        return 1
    try:
        res_data = load_json_sig(res_path)
    except Exception as exc:
        print(json.dumps({"exit_code": 1, "errors": [f"[Check 1] Invalid result.json: {exc}"], "warnings": [], "passes": []}, ensure_ascii=False))
        return 1
    if not isinstance(res_data, dict):
        print(json.dumps({"exit_code": 1, "errors": ["[Check 1] result.json must be a JSON object."], "warnings": [], "passes": []}, ensure_ascii=False))
        return 1

    contract = parse_output_contract(case_data.get("output_contract"))
    exp_cid, got_cid = str(case_data.get("case_id") or ""), str(res_data.get("case_id") or "")
    if exp_cid and got_cid != exp_cid:
        errors.append(f"[Check 1] case_id mismatch: expected '{exp_cid}', got '{got_cid}'")
    status = str(res_data.get("status") or "").strip()
    if status not in VALID_STATUSES:
        errors.append(f"[Check 1] Invalid status '{status}', must be one of {sorted(VALID_STATUSES)}")
    pollution = find_schema_pollution(res_data)
    if pollution:
        errors.append(f"[Check 1] JSON Schema meta-keywords leaked: {pollution}")
    for rk in contract["required_keys"]:
        if rk not in res_data or not _non_empty(res_data[rk]):
            errors.append(f"[Check 1] Missing/empty required key '{rk}'")
        elif rk in contract["field_types"] and not _type_matches(res_data[rk], contract["field_types"][rk]):
            errors.append(f"[Check 1] Type mismatch for '{rk}': expected {contract['field_types'][rk]}")
    passes.append("[Check 1] Contract & schema check completed.")

    if status in ("partial", "needs_review") and not (_non_empty(res_data.get("limits")) or _non_empty(res_data.get("uncertainty"))):
        errors.append(f"[Check 7] Status '{status}' requires non-empty 'limits' or 'uncertainty'")

    input_blockers = False
    probed_rows: list[int] = []
    for hint, fp in collect_case_files(case_data, case_path.parent, case_path.parent):
        if classify_role(hint, fp) == "tables":
            if not fp.is_file():
                input_blockers = True
            else:
                pr = probe_any_table(fp)
                if pr.get("corrupted"):
                    input_blockers = True
                elif pr.get("kind") == "sqlite" and len(pr.get("tables", [])) == 1:
                    probed_rows.append(pr["tables"][0]["row_count"])
                elif pr.get("kind") != "sqlite":
                    probed_rows.append(pr.get("row_count", 0))
    if input_blockers and status == "success":
        errors.append("[Check 7] Missing or corrupted input table detected, cannot report status='success'")

    artifacts = _collect_declared_artifacts(res_data, contract["explicit_artifact_keys"], res_path.parent, cwd)
    for key, ap in artifacts:
        if not ap.is_file() or ap.stat().st_size == 0:
            errors.append(f"[Check 2] Declared artifact missing or empty ({key}): {ap}")
            continue
        suf = ap.suffix.lower()
        raw = ap.read_bytes()
        if suf == ".png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            errors.append(f"[Check 2] Invalid PNG header ({key}): {ap.name}")
        elif suf == ".pdf" and not raw.startswith(b"%PDF"):
            errors.append(f"[Check 2] Invalid PDF header ({key}): {ap.name}")
        elif suf in (".json", ".jsonl", ".md", ".txt", ".py", ".csv", ".tsv"):
            txt, _, _, rep = probe_encoding(raw)
            if rep:
                errors.append(f"[Check 8] Replacement char U+FFFD in {ap.name}")
            for pat in SECRET_RES:
                if pat.search(txt):
                    errors.append(f"[Check 8] Potential secret leaked in {ap.name}")
            if suf == ".md" and OVERCLAIM_RE.search(txt):
                warnings.append(f"[Check 7] Potential causal/CI overclaim wording in {ap.name}")
    passes.append(f"[Check 2/8] Checked {len(artifacts)} declared artifact(s).")

    stats_path = Path(args.stats).resolve() if args.stats else next((_resolve_out(str(res_data[k]), res_path.parent, cwd) for k in STATS_KEYS if isinstance(res_data.get(k), str)), None)
    stats_obj = load_json_sig(stats_path) if (stats_path and stats_path.is_file()) else (res_data if any(k in res_data for k in ("hypothesis_tests", "descriptive_stats", "data_hygiene")) else None)
    if stats_obj is not None:
        _audit_stats_payload(stats_obj, status, probed_rows, errors, warnings)
        passes.append("[Check 3-6] Statistical arithmetic, assumptions & effect-size audit completed.")
    elif status == "success" and not (_non_empty(res_data.get("sources")) or _non_empty(res_data.get("reproducibility"))):
        errors.append("[Check 3] Missing 'sources' or 'reproducibility' provenance.")

    code = 1 if errors else 0
    print(json.dumps({"exit_code": code, "errors": errors, "warnings": warnings, "passes": passes}, ensure_ascii=False, indent=2))
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description="Statistical analysis inspect & audit CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_ins = sub.add_parser("inspect")
    p_ins.add_argument("--input", required=True)
    p_ins.add_argument("--workdir", default="")
    p_ins.add_argument("--task", default="")
    p_aud = sub.add_parser("audit")
    p_aud.add_argument("--input", required=True)
    p_aud.add_argument("--output", required=True)
    p_aud.add_argument("--stats", default="")
    p_aud.add_argument("--report", default="")
    ns = parser.parse_args()
    return cmd_inspect(ns) if ns.cmd == "inspect" else cmd_audit(ns)


if __name__ == "__main__":
    sys.exit(main())
