"""Auditable, conservative cleaning for statistical analysis.

Principles enforced here:
* missing-code replacement happens only for codes declared in the plan (plus
  conservative standard NA spellings);
* numeric coercion failures become missing with an explicit reason;
* duplicates are detected separately for raw and canonical rows, and removal
  happens only when the plan explicitly chooses a deduplication rule;
* outliers are flagged for sensitivity analysis, never silently removed.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from . import numeric as nm
from .sources import compact_json, json_default, sanitize_json, sha256_bytes, write_jsonl

DEFAULT_MISSING_TOKENS = ("", "NA", "N/A", "NAN", "NULL", "NONE", "MISSING", "#N/A")


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _norm_token(v: Any) -> str:
    return str(v).strip().casefold()


def parse_numeric(v: Any, decimal_comma: bool | None = None) -> tuple[float | None, str | None]:
    """Return (finite float or None, reason if not parseable).

    Conservative lexical parsing: full width forms through NFKC, Unicode minus,
    structured thousands separators, scientific notation, and declared decimal
    commas. No arbitrary unit is stripped.
    """
    if v is None:
        return None, "missing"
    if isinstance(v, bool):
        return None, "boolean_not_numeric"
    if isinstance(v, (int, float)):
        f = float(v)
        return (f, None) if math.isfinite(f) else (None, "nonfinite_number")
    if isinstance(v, bytes):
        try:
            v = v.decode("utf-8")
        except UnicodeDecodeError:
            return None, "non_utf8_bytes"
    if not isinstance(v, str):
        return None, f"unsupported_type_{type(v).__name__}"
    s = unicodedata.normalize("NFKC", v).strip().replace("\u00a0", "").replace("\u2009", "").replace("\u202f", "")
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    # Remove only spaces used as digit grouping (not arbitrary letters/units).
    s2 = re.sub(r"(?<=\d)[ \u202f](?=\d{3}(?:\D|$))", "", s)
    if not s2:
        return None, "blank"
    comma = "," in s2
    dot = "." in s2
    if comma and dot:
        if s2.rfind(",") > s2.rfind("."):
            # 1.234,56 -> 1234.56
            s2 = s2.replace(".", "").replace(",", ".")
        else:
            s2 = s2.replace(",", "")
    elif comma:
        after = len(s2) - s2.rfind(",") - 1
        if decimal_comma is True:
            s2 = s2.replace(",", ".")
        elif decimal_comma is False:
            s2 = s2.replace(",", "")
        elif re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+", s2):
            s2 = s2.replace(",", "")
        elif after != 3 or s2.count(",") == 1:
            s2 = s2.replace(",", ".")
        else:
            s2 = s2.replace(",", "")
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", s2):
        return None, "not_numeric"
    try:
        f = float(s2)
    except ValueError:
        return None, "not_numeric"
    return (f, None) if math.isfinite(f) else (None, "nonfinite_number")


def _missing_set(cfg: Any, default_tokens: bool = True) -> tuple[set[str], set[float], list[Any]]:
    tokens: set[str] = {_norm_token(x) for x in DEFAULT_MISSING_TOKENS} if default_tokens else set()
    nums: set[float] = set()
    original: list[Any] = list(DEFAULT_MISSING_TOKENS) if default_tokens else []
    for x in cfg or []:
        original.append(x)
        if _is_number(x) and not isinstance(x, bool):
            fx = float(x)
            if math.isfinite(fx):
                nums.add(fx)
            tokens.add(_norm_token(x))
        elif isinstance(x, str):
            tokens.add(_norm_token(x))
            # A code written as text can still describe a numeric sentinel.
            try:
                if re.fullmatch(r"\s*[+-]?\d+(?:\.\d+)?\s*", x):
                    nums.add(float(x))
            except Exception:
                pass
        elif x is not None:
            tokens.add(_norm_token(x))
    return tokens, nums, original


def _is_missing_value(v: Any, tokens: set[str], nums: set[float]) -> tuple[bool, str | None]:
    if v is None:
        return True, "null"
    if isinstance(v, str):
        t = _norm_token(v)
        if t in tokens:
            return True, "declared_or_standard_missing_token"
        return False, None
    if _is_number(v) and float(v) in nums:
        return True, "declared_sentinel_code"
    return False, None


def _canonical_key(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool:" + str(value)
    if _is_number(value):
        f = float(value)
        if math.isnan(f):
            return "nan"
        if f == 0.0:
            f = 0.0
        return "num:" + format(f, ".17g")
    if isinstance(value, str):
        return "str:" + value
    return "json:" + compact_json(value)


def _dedupe_groups(rows: list[dict[str, Any]], columns: list[str], key: list[str] | None = None) -> list[dict[str, Any]]:
    cols = key if key else columns
    groups: dict[tuple[str, ...], list[int]] = {}
    for r in rows:
        k = tuple(_canonical_key(r.get(c)) for c in cols)
        groups.setdefault(k, []).append(int(r["_row_id"]))
    out = []
    for k, ids in groups.items():
        if len(ids) > 1:
            out.append({"row_ids": ids, "count": len(ids), "key": list(cols[:20]),
                        "key_values": list(k[:20])})
    return out


def _find_col(columns: list[str], name: str) -> str:
    if name in columns:
        return name
    raise KeyError(f"column {name!r} not found; available columns: {columns}")


def clean_table(loaded: dict[str, Any], plan: dict[str, Any], work_dir: str | Path, out_dir: str | Path) -> dict[str, Any]:
    work = Path(work_dir)
    out = Path(out_dir)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    columns = list(loaded["columns"])
    raw_rows = [dict(r) for r in loaded["rows"]]
    variables = plan.get("variables") or {}
    for v in variables:
        if v not in columns:
            raise KeyError(f"variable {v!r} in plan is not in loaded columns: {columns}")
    cleaning = plan.get("cleaning") or {}
    numeric_cols = list(cleaning.get("numeric_columns") or [])
    for name, meta in variables.items():
        typ = str((meta or {}).get("type", "numeric")).lower()
        if typ in {"numeric", "continuous", "integer", "float"} and name not in numeric_cols:
            numeric_cols.append(name)
    cat_cols = [n for n, m in variables.items() if str((m or {}).get("type", "")).lower() in {"categorical", "category", "nominal", "ordinal", "binary", "string"}]
    for c in numeric_cols:
        if c not in columns:
            raise KeyError(f"numeric column {c!r} not in loaded columns")

    default_missing = bool(cleaning.get("use_default_missing_tokens", True))
    missing_cfg = cleaning.get("missing_codes") or {}
    global_codes: list[Any] = []
    per_col: dict[str, list[Any]] = {}
    if isinstance(missing_cfg, list):
        global_codes = missing_cfg
    elif isinstance(missing_cfg, dict):
        for k, v in missing_cfg.items():
            if k in {"*", "all", "default", "global"}:
                global_codes = v if isinstance(v, list) else [v]
            else:
                per_col[k] = v if isinstance(v, list) else [v]
    else:
        raise ValueError("cleaning.missing_codes must be a list or a mapping column -> codes")
    # Per-variable metadata may also declare codes (equivalent to cleaning.missing_codes[column]).
    for c, m in variables.items():
        if isinstance(m, dict) and m.get("missing_codes") is not None:
            extra_codes = m["missing_codes"] if isinstance(m["missing_codes"], list) else [m["missing_codes"]]
            per_col.setdefault(c, []).extend(extra_codes)
    g_tokens, g_nums, g_original = _missing_set(global_codes, default_missing)
    decimal_override = cleaning.get("decimal_comma") or {}
    trim_strings = bool(cleaning.get("trim_strings", True))
    casefold_strings = bool(cleaning.get("casefold_categories", False))

    # A row is a plain dict during cleaning and gets a non-column _row_id marker.
    cleaned: list[dict[str, Any]] = []
    change_log: list[dict[str, Any]] = []
    per_column: dict[str, dict[str, int]] = {
        c: {"raw_null": 0, "missing_token": 0, "sentinel_code": 0, "invalid_numeric": 0,
            "numeric_coerced": 0, "trimmed": 0, "unit_converted": 0}
        for c in columns
    }
    for i, raw in enumerate(raw_rows, start=1):
        row = dict(raw)
        row["_row_id"] = i
        for c in columns:
            v = raw.get(c)
            tokens, nums = g_tokens, g_nums
            if c in per_col:
                ct, cn, _ = _missing_set(per_col[c], False)
                tokens, nums = set(tokens) | ct, set(nums) | cn
            ismiss, why = _is_missing_value(v, tokens, nums)
            if ismiss:
                if why == "null":
                    per_column[c]["raw_null"] += 1
                elif why == "declared_sentinel_code":
                    per_column[c]["sentinel_code"] += 1
                else:
                    per_column[c]["missing_token"] += 1
                if v is not None:
                    change_log.append({"row_id": i, "column": c, "from": v, "to": None,
                                       "rule": "missing_code_declared_in_plan", "detail": why})
                row[c] = None
                continue
            if c in numeric_cols:
                f, err = parse_numeric(v, (decimal_override or {}).get(c))
                if f is None:
                    per_column[c]["invalid_numeric"] += 1
                    change_log.append({"row_id": i, "column": c, "from": v, "to": None,
                                       "rule": "numeric_parse_failed", "detail": err})
                    row[c] = None
                else:
                    if isinstance(v, str):
                        per_column[c]["numeric_coerced"] += 1
                        change_log.append({"row_id": i, "column": c, "from": v, "to": f,
                                           "rule": "numeric_string_to_float", "detail": "parsed without imputation"})
                    row[c] = f
            elif c in cat_cols and isinstance(v, str):
                nv = v.strip() if trim_strings else v
                if casefold_strings:
                    nv = nv.casefold()
                if nv != v:
                    per_column[c]["trimmed"] += 1
                    change_log.append({"row_id": i, "column": c, "from": v, "to": nv,
                                       "rule": "category_string_normalization",
                                       "detail": "trim whitespace" + (" + casefold" if casefold_strings else "")})
                row[c] = nv
        cleaned.append(row)

    # Unit conversion is opt-in, logged per changed cell, and stores original values.
    unit_conversions: list[dict[str, Any]] = []
    for spec in cleaning.get("unit_conversions") or []:
        c = _find_col(columns, spec["column"])
        factor = float(spec.get("factor", 1.0))
        offset = float(spec.get("offset", 0.0))
        if not (math.isfinite(factor) and math.isfinite(offset)):
            raise ValueError("unit conversion factor/offset must be finite")
        for row in cleaned:
            v = row.get(c)
            if v is None or not _is_number(v):
                continue
            nv = float(v) * factor + offset
            if nv != v:
                change_log.append({"row_id": int(row["_row_id"]), "column": c, "from": v, "to": nv,
                                   "rule": "unit_conversion", "detail": f"{spec.get('from_unit','original')} -> {spec.get('to_unit','target')}"})
                per_column[c]["unit_converted"] += 1
            row[c] = nv
        unit_conversions.append({"column": c, "from_unit": spec.get("from_unit"),
                                 "to_unit": spec.get("to_unit"), "factor": factor, "offset": offset,
                                 "formula": "converted = parsed * factor + offset"})

    # Raw and canonical duplicate screens are both reported.
    raw_dup_groups = _dedupe_groups([{"_row_id": i, **r} for i, r in enumerate(raw_rows, start=1)], columns)
    exact_groups = _dedupe_groups(cleaned, columns)
    dup_cfg = cleaning.get("duplicates") or {}
    action = str(dup_cfg.get("mode", dup_cfg.get("action", "flag"))).lower()
    keep = str(dup_cfg.get("keep", "first")).lower()
    key_cols = dup_cfg.get("key") or dup_cfg.get("columns")
    if key_cols is not None:
        if isinstance(key_cols, str):
            key_cols = [key_cols]
        for c in key_cols:
            _find_col(columns, c)
        key_groups = _dedupe_groups(cleaned, columns, key_cols)
    else:
        key_groups = []
    removed: list[dict[str, Any]] = []
    dropped_ids: set[int] = set()
    if action in {"drop", "drop_key", "drop_duplicates"} and key_cols:
        target_groups = key_groups
        reason = "duplicate_on_declared_key"
    elif action in {"drop", "drop_exact", "drop_duplicates"}:
        target_groups = exact_groups
        reason = "exact_duplicate_after_canonicalization"
    elif action in {"flag", "none", "report_only", "keep"}:
        target_groups = []
        reason = None
    else:
        raise ValueError(f"unsupported duplicates.mode {action!r}")
    for g in target_groups:
        ids = g["row_ids"]
        keep_id = ids[0] if keep == "first" else ids[-1]
        for rid in ids:
            if rid != keep_id:
                dropped_ids.add(rid)
                removed.append({"row_id": rid, "reason": reason, "kept_row_id": keep_id,
                                "duplicate_group_size": len(ids)})
    analytic = [r for r in cleaned if int(r["_row_id"]) not in dropped_ids]

    # Persist artifacts. Full logs stay in runtime outputs; result.json gets counts/examples.
    snapshot_path = work / "raw_snapshot.jsonl"
    write_jsonl(snapshot_path, raw_rows)
    changes_path = out / "change_log.jsonl"
    write_jsonl(changes_path, change_log)
    removed_path = work / "removed_rows.json"
    removed_path.write_text(json.dumps(sanitize_json(removed), ensure_ascii=False, indent=2), encoding="utf-8")
    csv_path = out / "cleaned_data.csv"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source_row_id"] + columns)
        for r in analytic:
            w.writerow([r["_row_id"]] + ["" if r.get(c) is None else r.get(c) for c in columns])

    raw_table_sha = sha256_bytes(compact_json({"columns": columns, "rows": raw_rows}).encode("utf-8"))
    analytic_sha = sha256_bytes(compact_json({"columns": columns, "rows": [{c: r.get(c) for c in columns} for r in analytic]}).encode("utf-8"))
    missing_summary: dict[str, Any] = {}
    for c in columns:
        n = len(analytic)
        nmiss = sum(1 for r in analytic if r.get(c) is None)
        missing_summary[c] = {"n": n, "missing": nmiss, "missing_percent": (100.0 * nmiss / n if n else None),
                              "raw_rows": len(raw_rows)}
    cleaning_summary = {
        "rows_raw": len(raw_rows), "rows_after_deduplication": len(analytic),
        "rows_removed_as_duplicates": len(removed),
        "rows_removed_as_duplicates_percent": (100.0 * len(removed) / len(raw_rows) if raw_rows else 0.0),
        "columns": columns,
        "numeric_columns": numeric_cols, "categorical_columns": cat_cols,
        "missing_policy": {"default_tokens_enabled": default_missing,
                           "default_tokens": list(DEFAULT_MISSING_TOKENS),
                           "global_codes": g_original, "per_column_codes": per_col,
                           "no_imputation": True},
        "duplicates": {"raw_exact_groups": raw_dup_groups, "canonical_exact_groups": exact_groups,
                       "declared_key": key_cols, "declared_key_groups": key_groups,
                       "action": action, "keep": keep, "removed_rows": removed},
        "unit_conversions": unit_conversions,
        "change_log": {"path": "change_log.jsonl", "total_changes": len(change_log),
                       "counts_by_rule": dict(Counter(x["rule"] for x in change_log)),
                       "counts_by_column": dict(Counter(x["column"] for x in change_log)),
                       "examples": change_log[:12]},
        "per_column_cleaning": per_column,
        "missing_summary_after_cleaning": missing_summary,
        "hashes": {"raw_rows_sha256": raw_table_sha, "analytic_table_sha256": analytic_sha},
        "artifacts": {"raw_snapshot": str(snapshot_path), "change_log": str(changes_path),
                      "cleaned_csv": str(csv_path)},
        "notes": ["Missing values were never imputed.",
                  "Outliers were not removed by cleaning.",
                  "Rows: row_id is the 1-based original data-row ordinal as loaded from the source."]
    }
    return {"columns": columns, "rows": analytic, "cleaned_all_rows": cleaned,
            "dropped_row_ids": sorted(dropped_ids), "summary": cleaning_summary,
            "change_log": change_log, "raw_rows": raw_rows, "variables": variables}


def outlier_screen(rows: list[dict[str, Any]], columns: list[str], variables: dict[str, Any],
                   cleaning: dict[str, Any] | None = None) -> dict[str, Any]:
    """Flag candidate outliers for each numeric variable; retain all rows.

    IQR/Tukey fences (Q1-1.5*IQR, Q3+1.5*IQR) and modified z via MAD > 3.5
    are both reported. Flagging a point is not a claim that it is erroneous.
    """
    cleaning = cleaning or {}
    cfg = cleaning.get("outliers") or {}
    method = str(cfg.get("method", "iqr")).lower()
    action = str(cfg.get("action", "flag")).lower()
    if action not in {"flag", "flag_only", "retain", "report_only", "keep"}:
        raise ValueError("StatLab v1 only flags or retains outliers; automatic removal/winsorization is deliberately unsupported. Use action='flag' and interpret the supplied sensitivity analysis, or obtain analyst approval before transforming data separately.")
    multiplier = float(cfg.get("multiplier", 1.5))
    z_thresh = float(cfg.get("modified_z_threshold", 3.5))
    num_cols = [c for c in columns if c in variables and str((variables[c] or {}).get("type", "")).lower() in {"numeric", "continuous", "integer", "float"}]
    # Add numeric columns from cleaning config even if not in variables.
    for c in cleaning.get("numeric_columns") or []:
        if c not in num_cols:
            num_cols.append(c)
    out: dict[str, Any] = {"method": method, "iqr_multiplier": multiplier,
                           "modified_z_threshold": z_thresh,
                           "policy": "flag_only_retained_in_primary_analysis", "variables": {}}
    for c in num_cols:
        vals = [(int(r["_row_id"]), float(r[c])) for r in rows if _is_number(r.get(c))]
        if not vals:
            continue
        xs = [v for _, v in vals]
        q1, q3 = nm.quantile(xs, 0.25), nm.quantile(xs, 0.75)
        iqr = q3 - q1
        lo, hi = q1 - multiplier * iqr, q3 + multiplier * iqr
        iqr_rows = [{"row_id": rid, "value": v, "side": "low" if v < lo else "high"} for rid, v in vals if v < lo or v > hi]
        med = nm.quantile(xs, 0.5)
        ad = [abs(v - med) for v in xs]
        mad = nm.quantile(ad, 0.5)
        modz_rows = []
        if mad > 0:
            for rid, v in vals:
                mz = 0.6745 * (v - med) / mad
                if abs(mz) > z_thresh:
                    modz_rows.append({"row_id": rid, "value": v, "modified_z": mz, "side": "low" if mz < 0 else "high"})
        out["variables"][c] = {"n": len(xs), "q1": q1, "q3": q3, "iqr": iqr,
                               "lower_fence": lo, "upper_fence": hi,
                               "iqr_flag_count": len(iqr_rows), "iqr_flag_percent": 100.0 * len(iqr_rows) / len(xs),
                               "iqr_flagged_rows": iqr_rows,
                               "median": med, "mad": mad, "modified_z_flag_count": len(modz_rows),
                               "modified_z_flagged_rows": modz_rows,
                               "note": "candidate outlier flags only; not evidence of data entry error"}
    return out
