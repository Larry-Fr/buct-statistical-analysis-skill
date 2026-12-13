#!/usr/bin/env python3
"""Pure-stdlib data, SQLite, encoding, and output_contract probe for statistical analysis."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import math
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
    "", "na", "n/a", "nan", "null", "none", "nil", "missing",
    "nd", "<lod", "<loq", "-999", "-9999", "9999", ".", "?",
})
UNIT_VAL_RE = re.compile(
    r"^\s*[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*[a-zA-Z\u03bc\u00b5\u2103\u00b0/%][a-zA-Z0-9\u03bc\u00b5\u2103\u00b0/^*-]*\s*$"
)
TABLE_EXTS = {".csv", ".tsv", ".json", ".jsonl", ".db", ".sqlite", ".sqlite3"}
SQLITE_EXTS = {".db", ".sqlite", ".sqlite3"}
DICT_HINTS = ("dict", "schema", "glossary", "metadata", "units", "codebook")
CONSTRAINT_HINTS = ("constraint", "rule", "workorder", "design", "protocol")


def is_finite_number(val: Any) -> bool:
    """Return True for finite int/float (excluding bool)."""
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def try_float(val: Any) -> float | None:
    """Parse scalar to finite float if possible."""
    if is_finite_number(val):
        return float(val)
    if isinstance(val, str):
        s = val.strip().replace(",", "")
        if not s or s.lower() in MISSING_SENTINELS:
            return None
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def is_missing_sentinel(val: Any) -> bool:
    """Check whether a cell represents missing/ND/sentinel data."""
    if val is None:
        return True
    if isinstance(val, float):
        return not math.isfinite(val)
    if isinstance(val, int) and not isinstance(val, bool):
        return val in (-999, -9999)
    return isinstance(val, str) and val.strip().lower() in MISSING_SENTINELS


def probe_encoding(raw: bytes) -> tuple[str, str, bool, bool]:
    """Decode bytes with BOM/UTF-16/UTF-8/GB18030 fallback."""
    if raw.startswith(b"\xef\xbb\xbf"):
        t = raw.decode("utf-8-sig", errors="replace")
        return t, "utf-8-sig", True, "\ufffd" in t
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        enc = "utf-16-le" if raw.startswith(b"\xff\xfe") else "utf-16-be"
        t = raw.decode("utf-16", errors="replace")
        return t, enc, True, "\ufffd" in t
    for enc in ("utf-8", "gb18030"):
        if b"\x00" in raw:
            break
        try:
            t = raw.decode(enc)
            return t, enc, False, "\ufffd" in t
        except UnicodeDecodeError:
            continue
    if b"\x00" in raw:
        for enc in ("utf-16-le", "utf-16-be"):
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


def find_schema_pollution(obj: Any) -> list[str]:
    """Return any JSON Schema meta-keywords leaked as keys in result.json."""
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k) in SCHEMA_META_KEYS:
                hits.append(str(k))
            hits.extend(find_schema_pollution(v))
    elif isinstance(obj, list):
        for item in obj:
            hits.extend(find_schema_pollution(item))
    return sorted(set(hits))


def parse_output_contract(raw: Any) -> dict[str, Any]:
    """Parse heterogeneous output_contract (json_schema, list, dict, none)."""
    if raw is None:
        return {"kind": "none", "required_keys": ["case_id", "status"], "field_types": {}, "explicit_artifact_keys": []}
    if isinstance(raw, list):
        keys = [str(k).strip() for k in raw if str(k).strip() and str(k).strip() not in SCHEMA_META_KEYS]
        art = [k for k in keys if any(w in k.lower() for w in ("file", "path", "report", "script", "chart", "plot", "table", "results", "analysis"))]
        return {"kind": "list", "required_keys": keys or ["case_id", "status"], "field_types": {}, "explicit_artifact_keys": art}
    if isinstance(raw, dict):
        is_schema = any(k in raw for k in ("$schema", "properties", "required", "allOf")) or (raw.get("type") == "object" and isinstance(raw.get("properties"), dict))
        if is_schema:
            props: dict[str, Any] = {}
            req: list[str] = []
            for block in [raw] + (raw.get("allOf") if isinstance(raw.get("allOf"), list) else []):
                if isinstance(block, dict):
                    if isinstance(block.get("properties"), dict):
                        props.update(block["properties"])
                    if isinstance(block.get("required"), list):
                        req.extend(str(x) for x in block["required"] if str(x) not in SCHEMA_META_KEYS)
            if not req and props:
                req = [str(k) for k in props if str(k) not in SCHEMA_META_KEYS]
            ftypes = {str(k): str(v.get("type") or "") for k, v in props.items() if isinstance(v, dict) and str(k) not in SCHEMA_META_KEYS}
            return {"kind": "json_schema", "required_keys": list(dict.fromkeys(req)) or ["case_id", "status"], "field_types": ftypes, "explicit_artifact_keys": [k for k, t in ftypes.items() if t == "string" and any(w in k.lower() for w in ("file", "path", "report", "script", "chart", "plot", "table", "results"))]}
        keys = [str(k) for k in raw if str(k) not in SCHEMA_META_KEYS]
        ftypes = {str(k): (v if isinstance(v, str) else "") for k, v in raw.items() if str(k) not in SCHEMA_META_KEYS}
        art = [k for k in keys if any(w in k.lower() for w in ("file", "path", "report", "script", "chart", "plot", "table", "results", "analysis"))]
        return {"kind": "dict", "required_keys": keys or ["case_id", "status"], "field_types": ftypes, "explicit_artifact_keys": art}
    return {"kind": "none", "required_keys": ["case_id", "status"], "field_types": {}, "explicit_artifact_keys": []}


def _resolve_in(raw: str, case_dir: Path, workdir: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    for base in (case_dir, workdir, case_dir.parent):
        cand = (base / p).resolve()
        if cand.exists():
            return cand
    return (case_dir / p).resolve()


def collect_case_files(case_data: dict[str, Any], case_dir: Path, workdir: Path) -> list[tuple[str, Path]]:
    """Recursively discover input file references in case.json."""
    found: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    skip = {"case_id", "output_contract", "status", "expected_output", "output_dir"}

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
            if len(s) < 260 and ("/" in s or "\\" in s or Path(s).suffix.lower() in TABLE_EXTS | {".md", ".txt", ".yaml", ".yml"}):
                p = _resolve_in(s, case_dir, workdir)
                if p not in seen:
                    seen.add(p)
                    found.append((hint, p))

    _walk(case_data, "")
    return found


def classify_role(hint: str, path: Path) -> str:
    """Classify an input file as tables, dictionaries, constraints, or docs."""
    low_h, suf = hint.lower(), path.suffix.lower()
    if suf in SQLITE_EXTS:
        return "tables"
    if any(w in low_h for w in DICT_HINTS) or any(w in path.stem.lower() for w in DICT_HINTS):
        return "dictionaries"
    if any(w in low_h for w in CONSTRAINT_HINTS) or any(w in path.stem.lower() for w in CONSTRAINT_HINTS):
        return "constraints"
    if suf in TABLE_EXTS:
        return "tables"
    return "docs"


def _iqr_outliers(nums: list[float]) -> int:
    if len(nums) < 4:
        return 0
    s = sorted(nums)
    n = len(s)
    q1 = s[n // 4]
    q3 = s[(3 * n) // 4]
    iqr = q3 - q1
    if iqr == 0.0:
        return sum(1 for x in s if x != q1)
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return sum(1 for x in s if x < lo or x > hi)


def profile_table(headers: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    """Compute pure-stdlib statistical health profile for a table."""
    n_rows = len(rows)
    n_cols = len(headers)
    exact_dups = n_rows - len({tuple(str(c) for c in r) for r in rows})
    columns: list[dict[str, Any]] = []
    grouping: list[dict[str, Any]] = []

    for idx, name in enumerate(headers):
        col_vals = [r[idx] if idx < len(r) else "" for r in rows]
        missing = 0
        nums: list[float] = []
        unit_mixed = 0
        non_missing_strs: list[str] = []
        for v in col_vals:
            if is_missing_sentinel(v):
                missing += 1
                continue
            fv = try_float(v)
            if fv is not None:
                nums.append(fv)
            else:
                sv = str(v).strip()
                non_missing_strs.append(sv)
                if UNIT_VAL_RE.match(sv):
                    unit_mixed += 1
        valid_n = len(nums)
        zero_var = valid_n >= 2 and min(nums) == max(nums)
        outliers = _iqr_outliers(nums)
        ctype = "empty" if missing == n_rows else ("numeric_with_units" if unit_mixed > 0 else ("numeric" if valid_n >= max(1, (n_rows - missing) // 2) and valid_n > 0 else "categorical"))
        col_info: dict[str, Any] = {
            "name": name,
            "inferred_type": ctype,
            "missing_count": missing,
            "missing_rate": round(missing / n_rows, 4) if n_rows else 0.0,
            "valid_numeric_count": valid_n,
            "unit_mixed_count": unit_mixed,
            "is_zero_variance": zero_var,
            "iqr_outlier_count": outliers,
        }
        if nums:
            col_info["min"] = min(nums)
            col_info["max"] = max(nums)
        columns.append(col_info)
        if ctype == "categorical" or (ctype == "numeric" and len(set(nums)) <= 12):
            tokens = [str(v).strip() for v in col_vals if not is_missing_sentinel(v)]
            counts = Counter(tokens)
            if 2 <= len(counts) <= 12 and len(counts) < n_rows:
                grouping.append({"column": name, "group_counts": dict(counts), "min_group_n": min(counts.values())})

    return {
        "row_count": n_rows,
        "col_count": n_cols,
        "exact_duplicate_rows": exact_dups,
        "columns": columns,
        "candidate_grouping_columns": grouping,
    }


def probe_delimited_table(path: Path) -> dict[str, Any]:
    """Probe CSV/TSV encoding, preamble lines, delimiter, ragged rows, and health profile."""
    raw = path.read_bytes()
    text, enc, has_bom, has_rep = probe_encoding(raw)
    lines = text.splitlines()
    preamble = 0
    while preamble < len(lines) and (not lines[preamble].strip() or lines[preamble].lstrip().startswith("#")):
        preamble += 1
    body = lines[preamble:]
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    if body and path.suffix.lower() != ".tsv":
        sample = "\n".join(body[:5])
        delim = max((",", ";", "\t", "|"), key=lambda d: sample.count(d))
    parsed = list(csv.reader(body, delimiter=delim)) if body else []
    headers = [h.strip() for h in parsed[0]] if parsed else []
    data_rows = parsed[1:] if len(parsed) > 1 else []
    ragged = [i + preamble + 2 for i, r in enumerate(data_rows) if len(r) != len(headers)]
    prof = profile_table(headers, data_rows) if headers else {"row_count": 0, "col_count": 0, "exact_duplicate_rows": 0, "columns": [], "candidate_grouping_columns": []}
    return {
        "kind": "delimited",
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
        "encoding": enc,
        "has_bom": has_bom,
        "has_replacement_char": has_rep,
        "delimiter": delim,
        "preamble_line_count": preamble,
        "ragged_row_count": len(ragged),
        "ragged_row_numbers": ragged[:10],
        **prof,
    }


def probe_json_table(path: Path, is_jsonl: bool) -> dict[str, Any]:
    """Probe JSON list-of-dicts or JSONL table."""
    raw = path.read_bytes()
    text, enc, has_bom, has_rep = probe_encoding(raw)
    if is_jsonl:
        records = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    else:
        obj = json.loads(text)
        records = obj if isinstance(obj, list) else (obj.get("records") or obj.get("data") or obj.get("rows") or [])
    dict_recs = [r for r in records if isinstance(r, dict)]
    headers = list(dict.fromkeys(str(k) for r in dict_recs for k in r))
    rows = [[r.get(h, "") for h in headers] for r in dict_recs]
    prof = profile_table(headers, rows) if headers else {"row_count": 0, "col_count": 0, "exact_duplicate_rows": 0, "columns": [], "candidate_grouping_columns": []}
    return {"kind": "jsonl" if is_jsonl else "json", "sha256": sha256_file(path), "size_bytes": path.stat().st_size, "encoding": enc, "has_bom": has_bom, "has_replacement_char": has_rep, **prof}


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
        tbl_names = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
        for tname in tbl_names:
            qname = '"' + tname.replace('"', '""') + '"'
            schema = [{"name": r[1], "type": r[2], "notnull": bool(r[3]), "pk": bool(r[5])} for r in cur.execute(f"PRAGMA table_info({qname})").fetchall()]
            total_rows = int(cur.execute(f"SELECT COUNT(*) FROM {qname}").fetchone()[0])
            headers = [c["name"] for c in schema]
            rows = [list(r) for r in cur.execute(f"SELECT * FROM {qname} LIMIT 5000").fetchall()]
            prof = profile_table(headers, rows) if headers else {"row_count": total_rows, "col_count": 0, "exact_duplicate_rows": 0, "columns": [], "candidate_grouping_columns": []}
            prof["row_count"] = total_rows
            info["tables"].append({"table_name": tname, "schema": schema, "profiled_rows": len(rows), **prof})
        info["row_count"] = sum(t["row_count"] for t in info["tables"])
    except sqlite3.Error as exc:
        info["corrupted"] = True
        info["error"] = str(exc)
    finally:
        if conn is not None:
            conn.close()
    return info


def probe_any_table(path: Path) -> dict[str, Any]:
    """Dispatch table probe by file extension."""
    suf = path.suffix.lower()
    if suf in SQLITE_EXTS:
        return probe_sqlite_db(path)
    if suf in (".json", ".jsonl"):
        return probe_json_table(path, is_jsonl=(suf == ".jsonl"))
    return probe_delimited_table(path)


def detect_scientific_env() -> dict[str, bool]:
    """Check availability of scientific Python packages without importing heavy modules."""
    return {p: (importlib.util.find_spec(p) is not None) for p in ("numpy", "scipy", "pandas", "statsmodels", "matplotlib", "seaborn", "sqlite3")}
