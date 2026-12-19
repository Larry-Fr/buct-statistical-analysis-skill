#!/usr/bin/env python3
"""Pure-stdlib data, SQLite, encoding, and output_contract probe for statistical analysis."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import math
import os
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

SCHEMA_META_KEYS = frozenset({
    "$schema", "$id", "$defs", "definitions", "properties", "required",
    "allOf", "anyOf", "oneOf", "items", "additionalProperties",
})
MISSING_SENTINELS = frozenset({
    "", "na", "n/a", "nan", "nan.", "null", "none", "nil", "missing",
    "nd", "n.d.", "bdl", "#n/a", "#na", "#value!", "-", "--", "<lod", "<loq",
    "-999", "-9999", "9999", ".", "?",
})
UNIT_VAL_RE = re.compile(
    r"^\s*[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*[a-zA-Z\u03bc\u00b5\u2103\u00b0/%][a-zA-Z0-9\u03bc\u00b5\u2103\u00b0/^*-]*\s*$"
)
URL_RE = re.compile(r"^(?:https?|ftp|s3)://", re.IGNORECASE)
TABLE_EXTS = {".csv", ".tsv", ".json", ".jsonl", ".db", ".sqlite", ".sqlite3"}
SQLITE_EXTS = {".db", ".sqlite", ".sqlite3"}
DOC_EXTS = {".md", ".txt", ".yaml", ".yml"}
DICT_HINTS = ("dict", "schema", "glossary", "metadata", "units", "codebook")
CONSTRAINT_HINTS = ("constraint", "rule", "workorder", "design", "protocol")
IGNORED_DIRS = {"output", "out", "work", ".tmp", "__pycache__"}
EXCLUDED_FILES = {"case.json", "result.json", "statistical_results.json", "output_contract.json"}

def is_finite_number(val: Any) -> bool:
    """Return True for finite int/float (excluding bool)."""
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))

def try_float(val: Any) -> float | None:
    """Parse scalar to finite float if possible."""
    if is_missing_sentinel(val) or isinstance(val, bool):
        return None
    if isinstance(val, str):
        val = val.strip()
        if "," in val:
            if not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", val):
                return None
            val = val.replace(",", "")
    try:
        f = float(val)
        return f if math.isfinite(f) and f not in (-999, -9999) else None
    except (ValueError, TypeError, OverflowError):
        return None

def is_missing_sentinel(val: Any) -> bool:
    """Probe defaults only. An explicit data dictionary takes priority."""
    if val is None or (isinstance(val, str) and val.strip().lower() in MISSING_SENTINELS):
        return True
    try:
        f = float(val)
        return not math.isfinite(f) or f in (-999, -9999)
    except (ValueError, TypeError, OverflowError):
        return False

def probe_encoding(raw: bytes) -> tuple[str, str, bool, bool]:
    """Decode bytes with BOM/UTF-16/UTF-8/GB18030 fallback."""
    if raw.startswith(b"\xef\xbb\xbf"):
        t = raw.decode("utf-8-sig", errors="replace")
        return t, "utf-8-sig", True, "\ufffd" in t
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        enc = "utf-16-le" if raw.startswith(b"\xff\xfe") else "utf-16-be"
        t = raw.decode("utf-16", errors="replace")
        return t, enc, True, "\ufffd" in t
    encs = ("utf-16-le", "utf-16-be") if b"\x00" in raw else ("utf-8", "gb18030")
    for enc in encs:
        try:
            t = raw.decode(enc)
            return t, enc, False, "\ufffd" in t
        except UnicodeDecodeError:
            continue
    t = raw.decode("utf-8", errors="replace")
    return t, "utf-8-replace", False, True

def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def load_json_sig(path: Path) -> Any:
    """Load JSON handling UTF-8 BOM."""
    return json.loads(probe_encoding(path.read_bytes())[0].lstrip("\ufeff"))

def find_schema_pollution(obj: Any, schema: Any = None) -> list[str]:
    """Return any JSON Schema meta-keywords leaked as keys in result.json."""
    hits: list[str] = []
    schema = schema if isinstance(schema, dict) else {}
    if isinstance(obj, dict):
        props = {k:v for part in [schema, *schema.get("allOf", [])] if isinstance(part, dict)
                 and isinstance(part.get("properties"), dict) for k,v in part["properties"].items()}
        for k, v in obj.items():
            if str(k) in SCHEMA_META_KEYS and k not in props:
                hits.append(str(k))
            hits.extend(find_schema_pollution(v, props.get(k)))
    elif isinstance(obj, list):
        for item in obj:
            hits.extend(find_schema_pollution(item, schema.get("items")))
    return sorted(set(hits))

def key_words(key: str) -> list[str]:
    return re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", key).lower())

def _is_strict_art_key(key: str) -> bool:
    kl = key.lower()
    strict_exact = {"statistical_results", "stats_results", "analysis_results", "analysis_report", "interpretation_report", "reproducible_analysis", "reports", "report_md", "stats_json"}
    return kl in strict_exact or key_words(key)[-1] in {"file","files","path","paths","script","scripts","plot","plots","chart","charts","figure","figures"}

def _contract_path(case, folder):
    ref = case.get("output_contract")
    if ref is None:
        ref = case.get("output_contract_file") or case.get("output_contract_path")
        if not ref and (folder / "output_contract.json").is_file():
            ref = "output_contract.json"
    return (folder / ref).resolve() if isinstance(ref, str) and ref.endswith(".json") and not URL_RE.match(ref) else None

def case_contract(case, folder):
    path = _contract_path(case, folder)
    if not path:
        return parse_output_contract(case.get("output_contract"))
    try:
        raw = load_json_sig(path)
        if isinstance(raw, dict) and "output_contract" in raw:
            raw = raw["output_contract"]
        if not isinstance(raw, (list, dict)):
            raise ValueError("expected a field list or object")
        return dict(parse_output_contract(raw), source=str(path))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Invalid output_contract {path.name}: {exc}") from exc

def _field_schema(raw):
    """Normalize field containers before both inspection and validation."""
    aliases = ("required_fields", "requiredFields", "required_keys", "optional_fields", "optionalFields", "optional_keys")
    if not any(isinstance(raw.get(k), (dict, list)) for k in aliases + ("field_types","allowed_statuses")):
        return raw
    props, required = dict(raw.get("properties", {})), list(raw.get("required", []))
    for key in (*aliases, "field_types"):
        fields = raw.get(key, [])
        if not isinstance(fields, (dict, list)):
            continue
        for item in fields:
            name = item.get("name", item.get("key")) if isinstance(item, dict) else item
            if not isinstance(name, str) or not name:
                continue
            spec = fields[name] if isinstance(fields, dict) else item if isinstance(item, dict) else {}
            if isinstance(spec, (str, list)):
                spec = {"type":spec}
            props[name] = {**props.get(name, {}), **spec} if isinstance(spec, dict) else {}
            if key.startswith("required") and name not in required:
                required.append(name)
    if isinstance(raw.get("allowed_statuses"), list):
        props.setdefault("status", {})["enum"] = raw["allowed_statuses"]
    return dict(raw, properties=props, required=required)

def parse_output_contract(raw: Any) -> dict[str, Any]:
    """Parse heterogeneous output_contract (json_schema, list, dict, none)."""
    if isinstance(raw, list):
        keys = [str(k).strip() for k in raw if str(k).strip() and str(k).strip() not in SCHEMA_META_KEYS]
        return {"kind": "list", "required_keys": keys or ["case_id", "status"], "field_types": {}, "explicit_artifact_keys": [k for k in keys if _is_strict_art_key(k)]}
    if isinstance(raw, dict):
        raw = _field_schema(raw)
        is_schema = any(k in raw for k in ("$schema", "properties", "required", "allOf", "oneOf", "anyOf", "$ref", "$defs", "additionalProperties")) or raw.get("type") == "object"
        if is_schema:
            props: dict[str, Any] = {}
            req: list[str] = []
            for blk in [raw] + (raw.get("allOf") if isinstance(raw.get("allOf"), list) else []):
                if isinstance(blk, dict):
                    if isinstance(blk.get("properties"), dict):
                        props.update(blk["properties"])
                    if isinstance(blk.get("required"), list):
                        req.extend(str(x) for x in blk["required"])
            ftypes, minima = {}, {}
            for k, spec in props.items():
                if not isinstance(spec, dict):
                    continue
                t = spec.get("type", "")
                ftypes[k] = "|".join(map(str, t)) if isinstance(t, list) else str(t)
                minima[k] = {key: spec[key] for key in ("minItems", "minLength", "minProperties") if isinstance(spec.get(key), int)}
            return {"kind": "json_schema", "required_keys": list(dict.fromkeys(req)),
                    "field_types": ftypes, "minima": minima, "schema":raw,
                    "optional_keys":[k for k in props if k not in req],
                    "explicit_artifact_keys": [k for k,t in ftypes.items() if "string" in t.split("|") and _is_strict_art_key(k)]}
        keys = [str(k) for k in raw if str(k) not in SCHEMA_META_KEYS]
        types = {"string","str","integer","int","number","float","boolean","bool","object","dict","array","list","null"}
        values = {k:raw[k].strip() for k in keys if isinstance(raw[k], str)}
        ftypes = {k:v for k,v in values.items() if all(t.strip().lower() in types for t in v.split("|"))}
        paths = {k:v for k,v in values.items() if k not in ftypes and not URL_RE.match(v)
                 and Path(v).suffix.lower() in TABLE_EXTS | DOC_EXTS | {".py",".png",".svg",".pdf"}}
        return {"kind":"dict", "required_keys":keys or ["case_id","status"], "field_types":ftypes,
                "paths":paths, "explicit_artifact_keys":[k for k in keys if k in paths or _is_strict_art_key(k)]}
    default = ["case_id","status","statistical_results","analysis_report","reproducible_analysis","sources","change_records"]
    return {"kind":"none", "required_keys":default, "field_types":{
                "statistical_results":"string|object", "analysis_report":"string", "reproducible_analysis":"string"},
            "explicit_artifact_keys":[k for k in default if _is_strict_art_key(k)]}

def _resolve_in(raw: str, case_dir: Path, workdir: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    for base in (case_dir, workdir, case_dir.parent):
        cand = (base / p).resolve()
        if cand.exists():
            return cand
    return (case_dir / p).resolve()

def _scan_dir_files(root_dir: Path, exts: set[str], case_res: Path | None, seen: set[Path], found: list[tuple[str, Path]]) -> None:
    for r, dirs, files in os.walk(root_dir):
        dirs[:] = sorted(d for d in dirs if d.lower() not in IGNORED_DIRS and not d.startswith("."))
        for fname in sorted(files):
            fp = (Path(r) / fname).resolve()
            low_n = fp.name.lower()
            if low_n in EXCLUDED_FILES or low_n == "task.md" or (case_res and fp == case_res):
                continue
            if fp.suffix.lower() in exts and fp not in seen:
                seen.add(fp)
                found.append((fp.name, fp))

def collect_case_files(case_data: dict[str, Any], case_dir: Path, workdir: Path, case_path: Path | None = None) -> list[tuple[str, Path]]:
    """Recursively discover input file references in case.json and case_dir."""
    found: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    skip = {"case_id", "output_contract", "status", "expected_output", "output_dir", "limits", "uncertainty"}
    case_res = case_path.resolve() if case_path else (case_dir / "case.json").resolve()
    known_exts = TABLE_EXTS | DOC_EXTS

    def _add_path(hint: str, p: Path) -> None:
        rp = p.resolve()
        if rp.is_dir():
            _scan_dir_files(rp, known_exts, case_res, seen, found)
        elif rp not in seen:
            seen.add(rp)
            found.append((hint, rp))

    def _walk(node: Any, hint: str) -> None:
        if hint.lower() in skip:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                _walk(v, f"{hint}.{k}" if hint else str(k))
        elif isinstance(node, list):
            for item in node:
                _walk(item, hint)
        elif isinstance(node, str) and node.strip():
            s = node.strip()
            if len(s) >= 260 or URL_RE.match(s):
                return
            if Path(s).suffix.lower() in known_exts:
                _add_path(hint, _resolve_in(s, case_dir, workdir))
            elif "/" in s or "\\" in s:
                p = _resolve_in(s, case_dir, workdir)
                if p.exists():
                    _add_path(hint, p)

    _walk(case_data, "")
    if case_dir.is_dir():
        _scan_dir_files(case_dir, TABLE_EXTS, case_res, seen, found)
    contract_path = _contract_path(case_data, case_dir)
    return [(hint, p) for hint, p in found if p != contract_path]

def classify_role(hint: str, path: Path) -> str:
    """Classify an input file as tables, dictionaries, constraints, or docs."""
    low_h, suf = hint.lower(), path.suffix.lower()
    if suf in SQLITE_EXTS:
        return "tables"
    if any(w in low_h for w in DICT_HINTS) or any(w in path.stem.lower() for w in DICT_HINTS):
        return "dictionaries"
    if any(w in low_h for w in CONSTRAINT_HINTS) or any(w in path.stem.lower() for w in CONSTRAINT_HINTS):
        return "constraints"
    return "tables" if suf in TABLE_EXTS else "docs"

def _iqr_outliers(nums: list[float]) -> int:
    if len(nums) < 4:
        return 0
    s = sorted(nums)
    q1, q3 = s[len(s) // 4], s[(3 * len(s)) // 4]
    iqr = q3 - q1
    if iqr == 0.0:
        return sum(1 for x in s if x != q1)
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return sum(1 for x in s if x < lo or x > hi)

def _empty_prof(row_count: int = 0) -> dict[str, Any]:
    return {"row_count": row_count, "col_count": 0, "exact_duplicate_rows": 0, "non_id_duplicate_rows": None, "duplicate_column_names": [], "columns": [], "candidate_grouping_columns": []}

def profile_table(headers: list[str], rows: list[list[Any]], pk_cols: set[str] | None = None) -> dict[str, Any]:
    """Compute pure-stdlib statistical health profile for a table."""
    n_rows, n_cols = len(rows), len(headers)
    exact_dups = n_rows - len({tuple(str(c) for c in r) for r in rows})
    dup_cols = [name for name, cnt in Counter(headers).items() if cnt > 1]
    pk_low = {c.lower() for c in (pk_cols or set())}
    non_id_idx = [i for i, h in enumerate(headers) if h.lower() not in pk_low and h.lower() != "id" and not h.lower().endswith("_id")]
    non_id_dups = None if not non_id_idx else (n_rows - len({tuple(str(r[i]) if i < len(r) else "" for i in non_id_idx) for r in rows}))

    columns, grouping = [], []
    for idx, name in enumerate(headers):
        col_vals = [r[idx] if idx < len(r) else "" for r in rows]
        missing, nums, unit_mixed = 0, [], 0
        for v in col_vals:
            if is_missing_sentinel(v):
                missing += 1
            else:
                fv = try_float(v)
                if fv is not None:
                    nums.append(fv)
                elif UNIT_VAL_RE.match(str(v).strip()):
                    unit_mixed += 1
        valid_n = len(nums)
        ctype = "empty" if missing == n_rows else ("numeric_with_units" if unit_mixed > 0 else ("numeric" if valid_n >= max(1, (n_rows - missing) // 2) and valid_n > 0 else "categorical"))
        ci: dict[str, Any] = {
            "name": name, "inferred_type": ctype, "missing_count": missing,
            "missing_rate": round(missing / n_rows, 4) if n_rows else 0.0,
            "valid_numeric_count": valid_n, "unit_mixed_count": unit_mixed,
            "is_zero_variance": valid_n >= 2 and min(nums) == max(nums), "iqr_outlier_count": _iqr_outliers(nums),
        }
        if nums:
            ci["min"], ci["max"] = min(nums), max(nums)
        columns.append(ci)
        if ctype == "categorical" or (ctype == "numeric" and len(set(nums)) <= 12):
            counts = Counter(str(v).strip() for v in col_vals if not is_missing_sentinel(v))
            if 2 <= len(counts) <= 12 and len(counts) < n_rows:
                grouping.append({"column": name, "group_counts": dict(counts), "min_group_n": min(counts.values())})

    return {"row_count": n_rows, "col_count": n_cols, "exact_duplicate_rows": exact_dups, "non_id_duplicate_rows": non_id_dups, "duplicate_column_names": dup_cols, "columns": columns, "candidate_grouping_columns": grouping}

def _detect_delimiter(body: list[str], default: str) -> str:
    sample_lines = [ln for ln in body[:10] if ln.strip()]
    if not sample_lines:
        return default
    best: tuple[tuple[float, int, float], str] | None = None
    for cand in (",", ";", "\t", "|"):
        counts = [len(next(csv.reader([ln], delimiter=cand))) for ln in sample_lines]
        if max(counts) <= 1:
            continue
        mean_c = sum(counts) / len(counts)
        var_c = sum((c - mean_c) ** 2 for c in counts) / len(counts)
        score = (var_c, -min(counts), -mean_c)
        if best is None or score < best[0]:
            best = (score, cand)
    if best is not None:
        return best[1]
    try:
        return csv.Sniffer().sniff("\n".join(sample_lines), delimiters=",;\t|").delimiter
    except csv.Error:
        sample = "\n".join(sample_lines)
        return max((",", ";", "\t", "|"), key=lambda d: sample.count(d))

def probe_delimited_table(path: Path) -> dict[str, Any]:
    """Probe CSV/TSV encoding, preamble lines, delimiter, ragged rows, and health profile."""
    text, enc, has_bom, has_rep = probe_encoding(path.read_bytes())
    lines = text.splitlines()
    preamble = 0
    while preamble < len(lines) and (not lines[preamble].strip() or lines[preamble].lstrip().startswith("#")):
        preamble += 1
    body = lines[preamble:]
    delim = "\t" if path.suffix.lower() == ".tsv" else (_detect_delimiter(body, ",") if body else ",")
    parsed = list(csv.reader(body, delimiter=delim)) if body else []
    headers = [h.strip() for h in parsed[0]] if parsed else []
    data_rows = parsed[1:] if len(parsed) > 1 else []
    ragged = [i + preamble + 2 for i, r in enumerate(data_rows) if len(r) != len(headers)]
    prof = profile_table(headers, data_rows) if headers else _empty_prof()
    return {
        "kind": "delimited", "sha256": sha256_file(path), "size_bytes": path.stat().st_size,
        "encoding": enc, "has_bom": has_bom, "has_replacement_char": has_rep, "delimiter": delim,
        "preamble_line_count": preamble, "ragged_row_count": len(ragged), "ragged_row_numbers": ragged[:10], **prof,
    }

def probe_json_table(path: Path, is_jsonl: bool) -> dict[str, Any]:
    """Probe JSON list-of-dicts or JSONL table."""
    text, enc, has_bom, has_rep = probe_encoding(path.read_bytes())
    if is_jsonl:
        records = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    else:
        obj = json.loads(text)
        records = obj if isinstance(obj, list) else (obj.get("records") or obj.get("data") or obj.get("rows") or [])
    dict_recs = [r for r in records if isinstance(r, dict)]
    headers = list(dict.fromkeys(str(k) for r in dict_recs for k in r))
    rows = [[r.get(h, "") for h in headers] for r in dict_recs]
    prof = profile_table(headers, rows) if headers else _empty_prof()
    return {"kind": "jsonl" if is_jsonl else "json", "sha256": sha256_file(path), "size_bytes": path.stat().st_size, "encoding": enc, "has_bom": has_bom, "has_replacement_char": has_rep, **prof}

def _sqlite_affinity_mismatches(schema: list[dict[str, Any]], rows: list[list[Any]]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for idx, col in enumerate(schema):
        decl = col["type"].strip().upper()
        if not decl:
            continue
        non_miss = [r[idx] for r in rows if idx < len(r) and not is_missing_sentinel(r[idx])]
        if not non_miss:
            continue
        if any(k in decl for k in ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC")):
            bad = sum(1 for v in non_miss if try_float(v) is None)
            if bad > 0:
                issues.append({"column": col["name"], "declared_type": col["type"], "issue": "text_in_numeric_column", "count": bad})
        elif any(k in decl for k in ("CHAR", "CLOB", "TEXT", "STR")):
            num_or_unit = sum(1 for v in non_miss if try_float(v) is not None or (isinstance(v, str) and bool(UNIT_VAL_RE.match(v.strip()))))
            if num_or_unit * 2 >= len(non_miss):
                issues.append({"column": col["name"], "declared_type": col["type"], "issue": "numeric_or_unit_in_text_column", "count": num_or_unit})
    return issues

def probe_sqlite_db(path: Path) -> dict[str, Any]:
    """Read-only probe of SQLite database tables, schemas, row counts, and health profile."""
    info: dict[str, Any] = {"kind": "sqlite", "sha256": sha256_file(path), "size_bytes": path.stat().st_size, "corrupted": False, "tables": []}
    conn: sqlite3.Connection | None = None
    try:
        try:
            conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        except sqlite3.Error:
            conn = sqlite3.connect(str(path))
        cur = conn.cursor()
        tbl_rows = cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        for tname, obj_type in tbl_rows:
            qname = '"' + tname.replace('"', '""') + '"'
            schema = [{"name": r[1], "type": r[2], "notnull": bool(r[3]), "pk": bool(r[5])} for r in cur.execute(f"PRAGMA table_info({qname})").fetchall()]
            total_rows = int(cur.execute(f"SELECT COUNT(*) FROM {qname}").fetchone()[0])
            headers = [c["name"] for c in schema]
            rows = [list(r) for r in cur.execute(f"SELECT * FROM {qname} LIMIT 5000").fetchall()]
            prof = profile_table(headers, rows, pk_cols={c["name"] for c in schema if c["pk"]}) if headers else _empty_prof(total_rows)
            prof["row_count"] = total_rows
            mismatches = _sqlite_affinity_mismatches(schema, rows) if obj_type == "table" else []
            info["tables"].append({"table_name": tname, "object_type": obj_type, "schema": schema, "profiled_rows": len(rows), "truncated_at_5000": total_rows > 5000, "type_affinity_mismatches": mismatches, **prof})
        info["row_count"] = sum(t["row_count"] for t in info["tables"])
    except sqlite3.Error as exc:
        info["corrupted"], info["error"] = True, str(exc)
    finally:
        if conn is not None:
            conn.close()
    return info

def probe_any_table(path: Path) -> dict[str, Any]:
    """Dispatch table probe by file extension."""
    suf = path.suffix.lower()
    if suf in SQLITE_EXTS:
        return probe_sqlite_db(path)
    return probe_json_table(path, is_jsonl=(suf == ".jsonl")) if suf in (".json", ".jsonl") else probe_delimited_table(path)

def detect_scientific_env() -> dict[str, bool]:
    """Check availability of scientific Python packages without importing heavy modules."""
    return {p: (importlib.util.find_spec(p) is not None) for p in ("numpy", "scipy", "pandas", "statsmodels", "matplotlib", "seaborn", "sqlite3")}
