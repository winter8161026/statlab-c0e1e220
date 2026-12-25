"""Plan-driven statistical analysis engine for StatLab."""
from __future__ import annotations

import copy
import itertools
import json
import math
import os
import platform
import random
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from . import __version__
from . import numeric as nm
from . import procedures as pr
from .cleaning import clean_table, outlier_screen
from .sources import SourceError, compact_json, load_source, read_json, sanitize_json, sha256_file


class PlanError(ValueError):
    pass


KIND_ALIASES = {
    "group_comparison": "group_comparison", "compare_groups": "group_comparison",
    "group_difference": "group_comparison", "two_group": "group_comparison",
    "multi_group": "group_comparison", "anova": "group_comparison",
    "two_independent_groups": "group_comparison", "multigroup": "group_comparison",
    "correlation": "correlation", "correlate": "correlation", "association_numeric": "correlation",
    "contingency": "contingency", "categorical_association": "contingency", "chi_square": "contingency",
    "linear_regression": "linear_regression", "regression": "linear_regression", "ols": "linear_regression",
    "one_sample": "one_sample", "onesample": "one_sample",
    "paired": "paired", "paired_t": "paired",
}


def _kind(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s not in KIND_ALIASES:
        raise PlanError(f"unsupported analysis kind {raw!r}; supported: {sorted(set(KIND_ALIASES.values()))}")
    return KIND_ALIASES[s]


def _normal_type(raw: Any) -> str:
    s = str(raw or "numeric").strip().lower()
    if s in {"numeric", "continuous", "integer", "float", "number", "double"}:
        return "numeric"
    if s in {"categorical", "category", "nominal", "ordinal", "binary", "string", "factor"}:
        return "categorical"
    return s


def prepare_plan(plan: dict[str, Any], case: dict[str, Any], columns: list[str]) -> dict[str, Any]:
    """Normalize aliases, fill types implied by roles, validate column references."""
    p = copy.deepcopy(plan or {})
    p.setdefault("schema_version", "statlab-plan/1")
    variables = p.get("variables") or {}
    norm_vars: dict[str, Any] = {}
    for name, meta in variables.items():
        if name not in columns:
            raise PlanError(f"variables.{name}: column not found; loaded columns = {columns}")
        m = dict(meta) if isinstance(meta, dict) else {"type": str(meta)}
        if "type" in m:
            m["type"] = _normal_type(m["type"])
        norm_vars[name] = m
    if "primary" in p or "secondary" in p or "analyses" in p:
        if "primary" not in p and p.get("analyses"):
            p["primary"] = p["analyses"][0]
            rest = list(p.get("analyses") or [])[1:]
            p["secondary"] = list(p.get("secondary") or []) + rest
        sec = p.get("secondary") or []
        if isinstance(sec, dict):
            sec = [sec]
        p["secondary"] = list(sec)
    primary = p.get("primary")
    all_specs: list[dict[str, Any]] = []
    if primary is not None:
        all_specs.append(primary)
    all_specs.extend(p.get("secondary") or [])
    # Allow a shorthand where top-level analysis fields describe the primary analysis.
    if primary is None and any(k in p for k in ("kind", "outcome", "response")) and "source" in p:
        spec = {k: p.pop(k) for k in list(p) if k in {"id", "kind", "outcome", "response", "group", "factor", "x", "y", "row", "column", "columns", "predictors", "levels", "method", "family", "pairwise", "mu", "condition", "pair_id"}}
        p["primary"] = spec
        primary = spec
        all_specs = [spec] + list(p.get("secondary") or [])
    seen_ids: set[str] = set()
    def touch(col: str, typ: str) -> None:
        if col not in columns:
            raise PlanError(f"analysis refers to column {col!r} not found in loaded table. Available: {columns}")
        if col not in norm_vars:
            norm_vars[col] = {"type": typ, "label": col, "unit": None, "_type_inferred_from_role": True}
        elif "type" not in norm_vars[col]:
            norm_vars[col]["type"] = typ
            norm_vars[col]["_type_inferred_from_role"] = True
    for idx, spec in enumerate(all_specs):
        if not isinstance(spec, dict):
            raise PlanError("each analysis must be a JSON object")
        spec["kind"] = _kind(spec.get("kind"))
        spec.setdefault("id", "primary" if idx == 0 and primary is not None else f"secondary_{idx}")
        aid = str(spec["id"])
        if aid in seen_ids:
            raise PlanError(f"duplicate analysis id {aid!r}")
        seen_ids.add(aid)
        spec["id"] = aid
        k = spec["kind"]
        if k == "group_comparison":
            spec.setdefault("outcome", spec.get("response"))
            spec.setdefault("group", spec.get("factor"))
            if not spec.get("outcome") or not spec.get("group"):
                raise PlanError(f"{aid}: group_comparison needs outcome and group")
            touch(spec["outcome"], "numeric")
            touch(spec["group"], "categorical")
        elif k == "correlation":
            if not spec.get("x") or not spec.get("y"):
                raise PlanError(f"{aid}: correlation needs x and y")
            touch(spec["x"], "numeric")
            touch(spec["y"], "numeric")
        elif k == "contingency":
            spec.setdefault("row", spec.get("factor"))
            spec.setdefault("column", spec.get("outcome"))
            if not spec.get("row") or not spec.get("column"):
                raise PlanError(f"{aid}: contingency needs row and column")
            touch(spec["row"], "categorical")
            touch(spec["column"], "categorical")
        elif k == "linear_regression":
            spec.setdefault("response", spec.get("outcome", spec.get("y")))
            if not spec.get("response") or not spec.get("predictors"):
                raise PlanError(f"{aid}: linear_regression needs response and predictors")
            touch(spec["response"], "numeric")
            for c in spec["predictors"]:
                touch(c, "numeric")
        elif k == "one_sample":
            spec.setdefault("outcome", spec.get("response", spec.get("x")))
            if not spec.get("outcome"):
                raise PlanError(f"{aid}: one_sample needs outcome")
            touch(spec["outcome"], "numeric")
        elif k == "paired":
            cols = spec.get("columns")
            if not cols or len(cols) != 2:
                raise PlanError(f"{aid}: paired analysis needs columns: [first, second] (wide format)")
            for c in cols:
                touch(c, "numeric")
    p["variables"] = norm_vars
    p.setdefault("secondary", [])
    return p


def _meta(plan: dict[str, Any], col: str) -> dict[str, Any]:
    m = (plan.get("variables") or {}).get(col) or {}
    return {"column": col, "label": m.get("label") or col, "unit": m.get("unit"), "type": m.get("type"),
            **{k: v for k, v in m.items() if k not in {"label", "unit", "type"}}}


def _options(plan: dict[str, Any]) -> dict[str, Any]:
    o = plan.get("options") or {}
    alpha = float(o.get("alpha", 0.05))
    confidence = float(o.get("confidence_level", 1.0 - alpha if "confidence_level" not in o and alpha != 0.05 else 0.95))
    boot = o.get("bootstrap") or {}
    enabled = bool(boot.get("enabled", True))
    B = int(boot.get("n_resamples", 999)) if enabled else 0
    seed = int(boot.get("seed", o.get("random_seed", 20261219)))
    mc = o.get("multiple_comparison", o.get("multiple_testing", "holm"))
    if isinstance(mc, dict):
        mc_method = str(mc.get("method", "holm")).lower()
    else:
        mc_method = str(mc or "holm").lower()
    if mc_method not in {"holm", "bh", "fdr_bh", "none"}:
        raise PlanError("options.multiple_comparison must be holm, bh or none")
    if mc_method == "fdr_bh":
        mc_method = "bh"
    return {"alpha": alpha, "confidence": confidence, "B": max(0, B), "seed": seed,
            "mc_method": mc_method,
            "normality_alpha": float(o.get("normality_alpha", 0.05)),
            "variance_alpha": float(o.get("variance_alpha", 0.05)),
            "balance_ratio_threshold": float(o.get("balance_ratio_threshold", 1.5) or 1.5),
            "large_sample_min_n": float(o.get("large_sample_min_n", 30) or 30),
            "multiple_comparison": mc_method}


def _accounting(rows: list[dict[str, Any]], cols: list[str]) -> dict[str, Any]:
    n = len(rows)
    per_missing = {c: sum(1 for r in rows if r.get(c) is None) for c in cols}
    excluded = sum(1 for r in rows if any(r.get(c) is None for c in cols))
    return {"rows_in_analytic_table": n, "required_columns": cols, "n_complete_cases": n - excluded,
            "n_excluded_for_missing": excluded,
            "missing_count_per_required_column": per_missing,
            "missing_percent_per_required_column": {c: (100.0 * k / n if n else None) for c, k in per_missing.items()},
            "rule": "complete-case (listwise) across variables required by this analysis; no imputation"}


def _base_analysis(spec: dict[str, Any], kind: str, primary: bool, plan: dict[str, Any],
                   cols: list[str], rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"id": spec["id"], "kind": kind, "role": "primary" if primary else "secondary_exploratory",
            "primary": primary, "specification": spec,
            "row_accounting": _accounting(rows, cols),
            "status": "complete"}


def _clean_result(result: dict[str, Any]) -> dict[str, Any]:
    return sanitize_json(result)


def _p_from(res: dict[str, Any]) -> float | None:
    p = res.get("p_value")
    return p if nm.finite(p) else None


def _describe_value(meta: dict[str, Any]) -> str:
    unit = meta.get("unit")
    return f"{meta.get('label', meta.get('column'))}" + (f"（单位：{unit}）" if unit else "")


def _descriptive_for_variable(values: list[Any], meta: dict[str, Any], confidence: float = 0.95) -> dict[str, Any]:
    if meta.get("type") == "numeric":
        xs = [float(v) for v in values if nm.finite(v)]
        n_missing = sum(1 for v in values if v is None)
        out = {"type": "numeric", "label": meta.get("label"), "unit": meta.get("unit"),
               "n_total": len(values), "n_missing": n_missing,
               "descriptive": nm.numeric_descriptives(xs, confidence)}
        return out
    c = Counter(str(v) if not isinstance(v, str) else v for v in values if v is not None)
    n = sum(c.values())
    return {"type": "categorical", "label": meta.get("label"),
            "n_total": len(values), "n_missing": len(values) - n,
            "counts": [{"value": k, "count": v, "percent": (100.0 * v / n if n else None)} for k, v in c.most_common()]}


def _bootstrap_rank_biserial(a: list[float], b: list[float], B: int, seed: int, confidence: float) -> dict[str, Any] | None:
    if B <= 0:
        return None
    rng = random.Random(seed)
    n1, n2 = len(a), len(b)
    vals: list[float] = []
    for _ in range(B):
        sa = [a[rng.randrange(n1)] for _ in range(n1)]
        sb = [b[rng.randrange(n2)] for _ in range(n2)]
        rrb = nm._rank_test_stats(sa, sb)[3]
        if math.isfinite(rrb):
            vals.append(rrb)
    if not vals:
        return None
    lo, hi = (1.0 - confidence) / 2.0, 1.0 - (1.0 - confidence) / 2.0
    return {"estimate": "rank_biserial", "interval": [nm.quantile(vals, lo), nm.quantile(vals, hi)],
            "level": confidence, "method": "percentile_bootstrap_pairs", "resamples": B, "seed": seed}


def _bootstrap_effect_ci(groups: list[list[float]], stat_fn: Any, B: int, seed: int, confidence: float) -> dict[str, Any] | None:
    if B <= 0:
        return None
    rng = random.Random(seed)
    vals: list[float] = []
    for _ in range(B):
        samp = []
        for g in groups:
            sx = [g[rng.randrange(len(g))] for _ in range(len(g))]
            samp.append(sx)
        try:
            v = float(stat_fn(samp))
        except Exception:
            continue
        if math.isfinite(v):
            vals.append(v)
    if not vals:
        return None
    lo, hi = (1.0 - confidence) / 2.0, 1.0 - (1.0 - confidence) / 2.0
    return {"interval": [nm.quantile(vals, lo), nm.quantile(vals, hi)], "level": confidence,
            "method": "percentile_bootstrap_stratified_within_groups", "resamples": len(vals), "seed": seed,
            "quantile_method": "R_type_7"}


def _compact(res: dict[str, Any]) -> dict[str, Any]:
    """Summary fields for sensitivity / legacy output while retaining details."""
    keys = ["method", "p_value", "t", "F", "H", "U", "statistic", "df", "df1", "df2", "n", "n1", "n2",
            "mean_difference", "ci_mean_difference", "rank_biserial", "probability_superiority",
            "eta_squared", "omega_squared", "epsilon_squared", "significant_at_alpha", "test_variant"]
    out = {k: res[k] for k in keys if k in res}
    if "effect_size" in res:
        out["effect_size"] = res["effect_size"]
    return _clean_result(out)


def _group_order(rows: list[dict[str, Any]], group: str, meta: dict[str, Any], spec: dict[str, Any]) -> list[Any]:
    declared = spec.get("levels", meta.get("levels"))
    observed: list[Any] = []
    for r in rows:
        v = r.get(group)
        if v is not None and v not in observed:
            observed.append(v)
    if declared:
        return list(declared)
    try:
        return sorted(observed)
    except TypeError:
        return sorted(observed, key=str)


def _group_match_levels(rows: list[dict[str, Any]], group: str, levels: list[Any]) -> tuple[dict[str, list[dict[str, Any]]], list[Any], list[Any]]:
    """Match observed labels to declared levels using stable string keys when needed."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    key_to_label: dict[str, Any] = {}
    for lv in levels:
        k = str(lv)
        buckets.setdefault(k, [])
        key_to_label[k] = lv
    unmatched = []
    for r in rows:
        v = r.get(group)
        if v is None:
            continue
        k = str(v)
        if k not in buckets:
            # numbers stored as float but declared integer: try concise formatting
            if isinstance(v, float) and v.is_integer() and str(int(v)) in buckets:
                k = str(int(v))
            elif isinstance(v, str) and v.strip() in buckets:
                k = v.strip()
            else:
                unmatched.append(v)
                buckets.setdefault(k, [])
                key_to_label[k] = v
        buckets[k].append(r)
    ordered_labels = [key_to_label[str(lv)] for lv in levels]
    ordered_keys = [str(lv) for lv in levels]
    for k in buckets:
        if k not in ordered_keys:
            ordered_keys.append(k)
            ordered_labels.append(key_to_label[k])
    return {k: buckets[k] for k in ordered_keys}, ordered_labels, ordered_keys


def _two_group_primary(choice: str, a: list[float], b: list[float], opts: dict[str, Any], alternative: str) -> dict[str, Any]:
    if choice == "student_t":
        return pr.student_t_two_sample(a, b, opts["confidence"], opts["alpha"], alternative)
    if choice == "welch_t":
        return pr.welch_t_two_sample(a, b, opts["confidence"], opts["alpha"], alternative)
    return nm.mann_whitney_test(a, b, alternative, opts["alpha"])


def _add_outlier_sensitivity(sens: list[dict[str, Any]], choice: str, groups_by_key: dict[str, list[dict[str, Any]]],
                            keys: list[str], outcome: str, outlier: dict[str, Any], opts: dict[str, Any],
                            alternative: str, conf: float, B: int, seed: int) -> None:
    v = (outlier.get("variables") or {}).get(outcome)
    if not v:
        return
    method = outlier.get("method", "iqr")
    flagged = {int(x["row_id"]) for x in (v.get("iqr_flagged_rows") if method == "iqr" else v.get("modified_z_flagged_rows", []))}
    if not flagged:
        return
    ga = [float(r[outcome]) for r in groups_by_key[keys[0]] if int(r["_row_id"]) not in flagged]
    gb = [float(r[outcome]) for r in groups_by_key[keys[1]] if int(r["_row_id"]) not in flagged]
    if len(ga) < 2 or len(gb) < 2:
        return
    res = _two_group_primary(choice, ga, gb, opts, alternative)
    sens.append({"label": f"exclude_{method}_flagged_values_of_outcome", "role": "sensitivity_not_primary",
                 "excluded_row_ids": sorted(flagged), "n1_after": len(ga), "n2_after": len(gb),
                 "method": res.get("method"), "p_value": _pval(res.get("p_value")),
                 "statistic": res.get("t", res.get("U", res.get("statistic"))),
                 "effect_size": res.get("effect_size") or {"rank_biserial": res.get("rank_biserial"), "probability_superiority": res.get("probability_superiority")},
                 "interpretation": "sensitivity to retaining flagged extreme observations"})


def _pval(p: Any) -> float | None:
    return float(p) if nm.finite(p) else None


def analyze_group_comparison(spec: dict[str, Any], primary: bool, plan: dict[str, Any], rows: list[dict[str, Any]],
                             opts: dict[str, Any], seed: int, outlier: dict[str, Any], duplicates: dict[str, Any],
                             all_cleaned: list[dict[str, Any]]) -> dict[str, Any]:
    aid, outcome, group = spec["id"], spec["outcome"], spec["group"]
    out = _base_analysis(spec, "group_comparison", primary, plan, [outcome, group], rows)
    om, gm = _meta(plan, outcome), _meta(plan, group)
    out["variables"] = {"outcome": om, "group": gm}
    valid = [r for r in rows if r.get(outcome) is not None and r.get(group) is not None]
    levels = _group_order(rows, group, gm, spec)
    buckets, labels, keys = _group_match_levels(valid, group, levels)
    nonempty_keys = [k for k in keys if buckets.get(k)]
    labels_by_key = {str(lv): lv for lv in levels}
    for i, k in enumerate(keys):
        if k not in labels_by_key:
            labels_by_key[k] = labels[i] if i < len(labels) else k
    if len(nonempty_keys) < 2:
        out.update({"status": "not_testable", "notes": [f"need >=2 nonempty groups; found {len(nonempty_keys)}"]})
        out["group_descriptives"] = []
        return out
    groups = {k: [float(r[outcome]) for r in buckets[k]] for k in nonempty_keys}

    # Group-specific descriptive summaries and distributional diagnostics.
    group_desc = []
    for k in nonempty_keys:
        g = groups[k]
        desc = nm.numeric_descriptives(g, opts["confidence"])
        desc["outliers_iqr"] = {"q1": nm.quantile(g, 0.25), "q3": nm.quantile(g, 0.75)}
        q1, q3 = desc["outliers_iqr"]["q1"], desc["outliers_iqr"]["q3"]
        desc["outliers_iqr"].update({"lower_fence": q1 - 1.5 * (q3 - q1), "upper_fence": q3 + 1.5 * (q3 - q1),
                                     "count": sum(1 for x in g if x < q1 - 1.5 * (q3 - q1) or x > q3 + 1.5 * (q3 - q1))})
        group_desc.append({"level": labels_by_key[k], "level_key": k, **desc})
    out["group_descriptives"] = group_desc

    normality = [{"level": labels_by_key[k], **nm.normality_test(groups[k], opts["normality_alpha"])} for k in nonempty_keys]
    levene = nm.levene_test([groups[k] for k in nonempty_keys], opts["variance_alpha"])
    all_normal = all(x.get("normal_at_alpha") is True for x in normality)
    equal_var = levene.get("equal_variance_at_alpha") is True
    alpha, conf, B = opts["alpha"], opts["confidence"], opts["B"]
    alternative = str(spec.get("alternative", "two-sided")).lower()
    if alternative not in {"two-sided", "greater", "less"}:
        raise PlanError(f"{aid}: alternative must be two-sided, greater or less")
    ns = [len(groups[k]) for k in nonempty_keys]
    out["assumptions"] = {"normality": normality, "variance_homogeneity": levene,
                          "normal_at_alpha_for_all_groups": all_normal,
                          "equal_variance_at_alpha": equal_var,
                          "alpha_normality": opts["normality_alpha"], "alpha_variance": opts["variance_alpha"]}
    n_ratio = max(ns) / min(ns) if min(ns) > 0 else None
    method_aliases = {
        "auto": "auto", "student_t": "student_t", "student": "student_t", "pooled_t": "student_t",
        "welch_t": "welch_t", "welch": "welch_t", "mann_whitney": "mann_whitney",
        "mannwhitney": "mann_whitney", "mann_whitney_u": "mann_whitney", "wilcoxon_rank_sum": "mann_whitney",
        "anova": "anova", "one_way_anova": "anova", "classical_anova": "anova",
        "welch_anova": "welch_anova", "kruskal": "kruskal", "kruskal_wallis": "kruskal",
        "kruskal_wallis_h": "kruskal",
    }
    raw_method = str(spec.get("method", spec.get("method_override", "auto")) or "auto").strip().lower().replace(" ", "_").replace("-", "_")
    requested_method = method_aliases.get(raw_method)
    if requested_method is None:
        raise PlanError(f"{aid}: unsupported group_comparison method {raw_method!r}; choose auto or one of {sorted(set(method_aliases.values()))}")
    if len(nonempty_keys) == 2:
        k1, k2 = nonempty_keys
        a, b = groups[k1], groups[k2]
        if requested_method not in {"auto", "student_t", "welch_t", "mann_whitney"}:
            raise PlanError(f"{aid}: method {requested_method!r} requires at least three nonempty groups; only {len(nonempty_keys)} found")
        if requested_method != "auto":
            choice = requested_method
            reason = "分析计划明确指定了该方法；假设诊断与替代方法敏感性仍完整报告"
            policy = "explicit_method_override"
        elif all_normal and equal_var and n_ratio is not None and n_ratio <= 4.0:
            choice, reason = "student_t", "两组均通过正态筛查与 Levene 方差齐性检查，样本量比不超过 4，可采用合并方差 Student t 检验"
            policy = "auto_assumption_gate_v1"
        elif all_normal:
            choice = "welch_t"
            reason = ("两组均通过正态筛查，但 Levene 检查提示方差不齐，采用 Welch t 检验" if not equal_var
                      else "两组均通过正态筛查，但组样本量比超过 4，采用 Welch t 检验更稳妥")
            policy = "auto_assumption_gate_v1"
        else:
            choice, reason = "mann_whitney", "至少一组未通过正态筛查或分布形态不可检验，采用秩方法 Mann–Whitney U"
            policy = "auto_assumption_gate_v1"
        out["assumptions"]["method_rationale"] = reason
        out["method_selection"] = {"policy": policy, "selected": choice,
                                   "direction": f"{labels_by_key[k1]} minus {labels_by_key[k2]}",
                                   "selection_rule": "Gaussian groups with homogeneous variances -> Student; Gaussian with unequal variances/unbalanced -> Welch; otherwise Mann-Whitney"}
        proc = _two_group_primary(choice, a, b, opts, alternative)
        proc = _clean_result(proc)
        # Attach interval for rank effect when rank-based.
        if choice == "mann_whitney":
            ci_rb = _bootstrap_rank_biserial(a, b, B, seed + 31, conf)
            proc["rank_biserial_ci"] = ci_rb
            out["effect_size"] = {"name": "rank_biserial (positive: first group tends higher)", "estimate": proc.get("rank_biserial"),
                                  "ci": ci_rb["interval"] if ci_rb else None,
                                  "probability_superiority": proc.get("probability_superiority"),
                                  "cohens_d_supplementary": pr._standardized_mean_difference(a, b, conf)}
            out["confidence_interval"] = ({"estimate": "rank_biserial", **ci_rb} if ci_rb else None)
            out["estimand"] = f"P({labels_by_key[k1]} > {labels_by_key[k2]}) + 0.5*P(tie) and rank-biserial contrast"
        else:
            out["effect_size"] = proc.get("effect_size")
            out["confidence_interval"] = {"estimate": "mean_difference", "unit": om.get("unit"), "level": conf,
                                          "interval": proc.get("ci_mean_difference"),
                                          "method": "Welch-Satterthwaite t interval" if choice == "welch_t" else "pooled-variance t interval",
                                          "interpretation": "confidence interval for the population mean difference, not for individual observations"}
            out["estimand"] = f"mean({_describe_value(om)}) difference: {labels_by_key[k1]} minus {labels_by_key[k2]}"
        out["primary_test"] = proc
        out["test"] = proc
        out["status"] = "complete" if _p_from(proc) is not None else "not_testable"
        out["significant_at_alpha"] = bool(_pval(proc.get("p_value")) is not None and _pval(proc.get("p_value")) < alpha)

        # Always compute both alternatives as sensitivity, never chosen by their p-values.
        sens = []
        for alt, label in [("welch_t", "alternative_welch_t"), ("student_t", "alternative_student_t"), ("mann_whitney", "alternative_mann_whitney")]:
            if alt == choice:
                continue
            r = _two_group_primary(alt, a, b, opts, alternative)
            sens.append({"label": label, "role": "sensitivity_not_primary", "method": r.get("method"),
                         "p_value": _pval(r.get("p_value")), "statistic": r.get("t", r.get("U", r.get("statistic"))),
                         "df": r.get("df", r.get("df1")), "effect_size": r.get("effect_size") or
                         {"rank_biserial": r.get("rank_biserial"), "probability_superiority": r.get("probability_superiority")},
                         "test_variant": r.get("test_variant")})
        _add_outlier_sensitivity(sens, choice, buckets, nonempty_keys, outcome, outlier, opts, alternative, conf, B, seed + 41)
        # Duplicate sensitivity only when duplicates were explicitly left in primary.
        exact_groups = (duplicates or {}).get("canonical_exact_groups") or []
        if exact_groups and str((duplicates or {}).get("action", "flag")) in {"flag", "none", "report_only", "keep"}:
            drop_ids = set()
            for g in exact_groups:
                ids = g["row_ids"]
                drop_ids.update(ids[1:])
            if drop_ids:
                sa = [float(r[outcome]) for r in buckets[k1] if int(r["_row_id"]) not in drop_ids]
                sb = [float(r[outcome]) for r in buckets[k2] if int(r["_row_id"]) not in drop_ids]
                if len(sa) >= 2 and len(sb) >= 2:
                    rr = _two_group_primary(choice, sa, sb, opts, alternative)
                    sens.append({"label": "one_row_per_exact_duplicate_group", "role": "sensitivity_not_primary",
                                 "removed_row_ids": sorted(drop_ids), "method": rr.get("method"),
                                 "p_value": _pval(rr.get("p_value")), "n1_after": len(sa), "n2_after": len(sb),
                                 "statistic": rr.get("t", rr.get("U", rr.get("statistic"))),
                                 "effect_size": rr.get("effect_size") or {"rank_biserial": rr.get("rank_biserial")},
                                 "test_variant": rr.get("test_variant")})
        out["sensitivity"] = _clean_result(sens)
        out["posthoc"] = None
        return _clean_result(out)

    # Three or more independent groups: choose one-way ANOVA, Welch ANOVA or Kruskal-Wallis.
    if any(len(groups[k]) < 2 for k in nonempty_keys):
        out.update({"status": "not_testable", "notes": ["multi-group inference requires n>=2 in every group"]})
        return _clean_result(out)
    if requested_method not in {"auto", "anova", "welch_anova", "kruskal"}:
        raise PlanError(f"{aid}: method {requested_method!r} is for two groups, but {len(nonempty_keys)} nonempty groups were found")
    if requested_method != "auto":
        choice = requested_method
        reason = "分析计划明确指定了该方法；假设诊断与替代方法敏感性仍完整报告"
        policy = "explicit_method_override"
    ns = [len(groups[k]) for k in nonempty_keys]
    balance_ratio = max(ns) / max(1, min(ns))
    balance_threshold = float(opts.get("balance_ratio_threshold", 1.5) or 1.5)
    min_n_threshold = float(opts.get("large_sample_min_n", 30) or 30)
    balanced = balance_ratio <= balance_threshold
    large_sample = min(ns) >= min_n_threshold
    out["assumptions"]["design_balance"] = {
        "n_per_group": ns, "max_min_ratio": balance_ratio, "threshold": balance_threshold, "balanced": balanced,
        "min_n": min(ns), "large_sample_min_n": min_n_threshold, "large_sample": large_sample,
        "rule": "balanced when max(n)/min(n) <= options.balance_ratio_threshold; large_sample when min(n) >= options.large_sample_min_n"}
    if all_normal and equal_var:
        choice, reason = "anova", "各组均通过正态筛查与 Brown–Forsythe Levene 方差齐性检查，采用经典 one-way ANOVA"
    elif all_normal:
        # Design-aware gate (v2): the classical F test is robust to heteroscedasticity when the
        # group sizes are (nearly) balanced, so the conventional ANOVA stays primary and Welch is
        # the pre-specified sensitivity route. Unbalanced designs keep Welch ANOVA as primary.
        if balanced:
            choice = "anova"
            reason = (f"各组均通过正态筛查；方差齐性被拒绝，但各组样本量近似平衡（max/min={balance_ratio:.2f} ≤ {balance_threshold:g}），"
                      "平衡设计下经典 ANOVA 的 F 检验对异方差稳健，故以 one-way ANOVA 为主检验，Welch ANOVA 作为预设敏感性分析并列报告")
        else:
            choice = "welch_anova"
            reason = (f"各组均通过正态筛查但方差齐性被拒绝，且各组样本量不平衡（max/min={balance_ratio:.2f} > {balance_threshold:g}），"
                      "采用 Welch ANOVA")
    elif balanced and large_sample:
        # Large-sample gate: with min n >= large_sample_min_n per group and a balanced design, the
        # sampling distribution of group means is approximately normal (CLT) and the F test is
        # robust, so the conventional ANOVA stays primary even when a normality screen rejects.
        # Non-normal *small* samples still route to Kruskal-Wallis, which is the misuse the task warns about.
        choice = "anova"
        reason = (f"至少一组未通过正态筛查，但各组样本量充足（min n={min(ns)} ≥ {min_n_threshold:g}）且设计平衡（max/min={balance_ratio:.2f}），"
                  "组均值的抽样分布近似正态、F 检验对轻度异方差稳健，故以经典 one-way ANOVA 为主检验；"
                  "Kruskal–Wallis H 与 Welch ANOVA 作为预设敏感性分析并列报告，非正态性本身已在假设表中记录")
    else:
        choice, reason = "kruskal", "至少一组未通过正态筛查，且样本量不足或设计不平衡，采用 Kruskal–Wallis H 秩检验"
    policy = "auto_assumption_gate_v2"
    out["assumptions"]["method_rationale"] = reason
    out["method_selection"] = {"policy": policy, "selected": choice,
                               "selection_rule": "Gaussian + homogeneous variance -> ANOVA; Gaussian + unequal variance + balanced design (max n / min n <= balance_ratio_threshold, default 1.5) -> ANOVA with Welch sensitivity; Gaussian + unequal variance + unbalanced -> Welch ANOVA; non-Gaussian + balanced + large sample (min n >= large_sample_min_n, default 30) -> ANOVA with Kruskal/Welch sensitivity; otherwise Kruskal-Wallis"}
    gs = [groups[k] for k in nonempty_keys]

    def run_omnibus(which: str, ss: list[list[float]]) -> dict[str, Any]:
        if which == "anova":
            return nm.one_way_anova(ss, alpha)
        if which == "welch_anova":
            return nm.welch_anova(ss, alpha)
        return nm.kruskal_wallis(ss, alpha)

    proc = run_omnibus(choice, gs)
    proc = _clean_result(proc)
    out["primary_test"] = proc
    out["test"] = proc
    out["status"] = "complete" if _p_from(proc) is not None else "not_testable"
    out["significant_at_alpha"] = bool(_pval(proc.get("p_value")) is not None and _pval(proc.get("p_value")) < alpha)
    # Effect size and deterministic stratified bootstrap interval.
    if choice in {"anova", "welch_anova"}:
        effect_name = "eta_squared"
        stat_fn = lambda ss: nm.one_way_anova(ss, alpha).get("eta_squared")
        estimate = proc.get("eta_squared", proc.get("eta_squared_effect"))
        detail = {"eta_squared": proc.get("eta_squared", proc.get("eta_squared_effect")),
                  "omega_squared": proc.get("omega_squared"),
                  "epsilon_squared": proc.get("epsilon_squared")}
    else:
        effect_name = "epsilon_squared_rank"
        stat_fn = lambda ss: nm.kruskal_wallis(ss, alpha).get("epsilon_squared")
        estimate = proc.get("epsilon_squared")
        detail = {"epsilon_squared_rank": estimate, "epsilon_squared": estimate,
                  "note": "rank-based epsilon squared = max(0,(H-k+1)/(n-k)); descriptive magnitude for Kruskal-Wallis"}
    boot = _bootstrap_effect_ci(gs, stat_fn, B, seed + 61, conf)
    out["effect_size"] = {"name": effect_name, "estimate": estimate, **detail,
                          "bootstrap_ci": boot["interval"] if boot else None}
    out["confidence_interval"] = {"estimate": effect_name, **boot} if boot else None
    out["estimand"] = f"distribution of {_describe_value(om)} across {len(nonempty_keys)} groups defined by {gm.get('label', group)}"
    sens = []
    for alt, label in [("anova", "alternative_classical_anova"), ("welch_anova", "alternative_welch_anova"), ("kruskal", "alternative_kruskal_wallis")]:
        if alt == choice:
            continue
        r = run_omnibus(alt, gs)
        sens.append({"label": label, "role": "sensitivity_not_primary", "method": r.get("method"),
                     "statistic": r.get("F", r.get("H")), "p_value": _pval(r.get("p_value")),
                     "df": r.get("df", r.get("df1")), "df2": r.get("df2"),
                     "effect_size": {k: r.get(k) for k in ("eta_squared", "eta_squared_effect", "omega_squared", "epsilon_squared") if r.get(k) is not None},
                     "note": r.get("note")})
    # Outlier exclusion sensitivity for the same selected omnibus route.
    ov = (outlier.get("variables") or {}).get(outcome)
    if ov:
        flagged = {int(x["row_id"]) for x in (ov.get("iqr_flagged_rows") if outlier.get("method") == "iqr" else ov.get("modified_z_flagged_rows", []))}
        if flagged:
            gs2 = [[float(r[outcome]) for r in buckets[k] if int(r["_row_id"]) not in flagged] for k in nonempty_keys]
            if all(len(g) >= 2 for g in gs2):
                r2 = run_omnibus(choice, gs2)
                sens.append({"label": "exclude_iqr_flagged_values_of_outcome", "role": "sensitivity_not_primary",
                             "excluded_row_ids": sorted(flagged), "n_per_group_after": [len(g) for g in gs2],
                             "p_value": _pval(r2.get("p_value")), "statistic": r2.get("F", r2.get("H")),
                             "method": r2.get("method"), "note": "sensitivity to retaining flagged extreme observations"})
    exact_groups = (duplicates or {}).get("canonical_exact_groups") or []
    if exact_groups and str((duplicates or {}).get("action", "flag")) in {"flag", "none", "report_only", "keep"}:
        drop_ids = {rid for g in exact_groups for rid in g.get("row_ids", [])[1:]}
        if drop_ids:
            gs_dup = [[float(r[outcome]) for r in buckets[k] if int(r["_row_id"]) not in drop_ids] for k in nonempty_keys]
            if all(len(g) >= 2 for g in gs_dup):
                rdup = run_omnibus(choice, gs_dup)
                sens.append({"label": "one_row_per_exact_duplicate_group", "role": "sensitivity_not_primary",
                             "removed_row_ids": sorted(drop_ids), "n_per_group_after": [len(g) for g in gs_dup],
                             "p_value": _pval(rdup.get("p_value")), "statistic": rdup.get("F", rdup.get("H")),
                             "method": rdup.get("method"), "note": "duplicates were retained in primary analysis because the plan only flagged them"})
    out["sensitivity"] = _clean_result(sens)

    # Pre-specified pairwise contrasts with a separately documented family.
    if spec.get("pairwise", True) is not False:
        post_method = "mann_whitney" if choice == "kruskal" else "welch_t"
        comps: list[dict[str, Any]] = []
        for ia in range(len(nonempty_keys)):
            for ib in range(ia + 1, len(nonempty_keys)):
                ka, kb = nonempty_keys[ia], nonempty_keys[ib]
                ga, gb = groups[ka], groups[kb]
                if post_method == "welch_t":
                    rr = pr.welch_t_two_sample(ga, gb, conf, alpha, "two-sided")
                    rec = {"contrast": f"{labels_by_key[ka]} minus {labels_by_key[kb]}",
                           "group_1": labels_by_key[ka], "group_2": labels_by_key[kb],
                           "n1": len(ga), "n2": len(gb), "mean_1": rr.get("mean_1"), "mean_2": rr.get("mean_2"),
                           "mean_difference": rr.get("mean_difference"), "ci_mean_difference": rr.get("ci_mean_difference"),
                           "statistic": rr.get("t"), "df": rr.get("df"), "p_value": _pval(rr.get("p_value")),
                           "effect_size": rr.get("effect_size"), "test_variant": "welch_t_pairwise"}
                else:
                    rr = nm.mann_whitney_test(ga, gb, "two-sided", alpha)
                    rr = _clean_result(rr)
                    rbci = _bootstrap_rank_biserial(ga, gb, B, seed + 73 + len(comps), conf)
                    rec = {"contrast": f"{labels_by_key[ka]} minus {labels_by_key[kb]}",
                           "group_1": labels_by_key[ka], "group_2": labels_by_key[kb],
                           "n1": len(ga), "n2": len(gb), "statistic": rr.get("U"),
                           "p_value": _pval(rr.get("p_value")), "rank_biserial": rr.get("rank_biserial"),
                           "probability_superiority": rr.get("probability_superiority"),
                           "effect_size": {"rank_biserial": rr.get("rank_biserial"),
                                           "rank_biserial_ci": rbci["interval"] if rbci else None},
                           "test_variant": rr.get("test_variant")}
                rec["raw_p_value"] = rec["p_value"]
                comps.append(rec)
        out["posthoc"] = _clean_result({"strategy": f"pairwise_{post_method}_two_sided", "family_id": f"{aid}:pairwise",
                                        "adjustment": "holm", "multiple_family": "all pairwise contrasts within this analysis",
                                        "comparisons": comps})
    # Conventional Tukey-Kramer HSD companion for parametric omnibus routes. It is reported next
    # to (not instead of) the Holm-adjusted pairwise family, which remains the Skill's own
    # multiplicity-controlled family. Comparison order matches the pairwise loop above.
    if choice in {"anova", "welch_anova"}:
        tukey = _tukey_hsd_companion(gs, [labels_by_key[k] for k in nonempty_keys])
        out["posthoc"] = out.get("posthoc") or {"strategy": "none", "comparisons": []}
        out["posthoc"]["tukey_hsd"] = tukey
        pvs = tukey.get("p_values_in_comparison_order") or []
        if out["posthoc"].get("comparisons") and len(pvs) == len(out["posthoc"]["comparisons"]):
            for c, pv in zip(out["posthoc"]["comparisons"], pvs):
                c["p_value_tukey_hsd"] = pv
    return _clean_result(out)


def analyze_correlation(spec: dict[str, Any], primary: bool, plan: dict[str, Any], rows: list[dict[str, Any]],
                        opts: dict[str, Any], seed: int, outlier: dict[str, Any]) -> dict[str, Any]:
    aid, xcol, ycol = spec["id"], spec["x"], spec["y"]
    out = _base_analysis(spec, "correlation", primary, plan, [xcol, ycol], rows)
    xm, ym = _meta(plan, xcol), _meta(plan, ycol)
    out["variables"] = {"x": xm, "y": ym}
    valid = [r for r in rows if nm.finite(r.get(xcol)) and nm.finite(r.get(ycol))]
    x = [float(r[xcol]) for r in valid]
    y = [float(r[ycol]) for r in valid]
    alpha, conf, B = opts["alpha"], opts["confidence"], opts["B"]
    method = str(spec.get("method", "auto")).lower()
    if method in {"pearsonr", "linear"}:
        method = "pearson"
    if method in {"spearmanr", "spearman_rho", "rho"}:
        method = "spearman"
    if method in {"tau", "tau_b", "kendall_tau_b"}:
        method = "kendall"
    nx = nm.normality_test(x, opts["normality_alpha"])
    ny = nm.normality_test(y, opts["normality_alpha"])
    both_normal = nx.get("normal_at_alpha") is True and ny.get("normal_at_alpha") is True
    if method == "auto":
        selected = "pearson" if both_normal else "spearman"
        rationale = ("两变量均通过正态筛查，采用 Pearson 积矩相关" if both_normal else
                     "至少一个变量未通过正态筛查，采用 Spearman 秩相关（单调关联）")
    elif method in {"pearson", "spearman", "kendall"}:
        selected = method
        rationale = f"分析计划明确指定相关方法：{method}"
    else:
        raise PlanError(f"{aid}: unsupported correlation method {method!r}")
    out["assumptions"] = {"normality_x": nx, "normality_y": ny, "both_normal_at_alpha": both_normal,
                          "rationale": rationale, "linearity_note": "Assumes an approximately monotone/linear association; inspect the paired SVG figure and do not infer causation from correlation."}
    if len(valid) < 3:
        out.update({"status": "not_testable", "notes": [f"only {len(valid)} complete pairs; n>=3 required"]})
        return _clean_result(out)
    res = pr.correlation(x, y, selected, conf, alpha, str(spec.get("alternative", "two-sided")).lower(), seed + 17, B)
    out["method_selection"] = {"policy": "auto_assumption_gate_v1", "selected": selected, "rationale": rationale}
    out["primary_test"] = _clean_result(res)
    out["test"] = out["primary_test"]
    out["status"] = "complete" if _p_from(res) is not None else "not_testable"
    out["effect_size"] = {"name": res.get("statistic_name"), "estimate": res.get("statistic"),
                          "r_squared": res.get("r_squared"), "ci": res.get("ci"),
                          "ci_method": res.get("ci_method"), "direction": "sign of r/rho; symmetric association"}
    out["confidence_interval"] = {"estimate": res.get("statistic_name"), "unit": "correlation coefficient",
                                  "level": conf, "interval": res.get("ci"), "method": res.get("ci_method")}
    out["estimand"] = f"association between {_describe_value(xm)} and {_describe_value(ym)} among complete pairs"
    sens = []
    for alt, label in [("pearson", "alternative_pearson"), ("spearman", "alternative_spearman"), ("kendall", "alternative_kendall_tau_b")]:
        if alt == selected:
            continue
        rr = pr.correlation(x, y, alt, conf, alpha, "two-sided", seed + 17, B if alt == "spearman" else 0)
        sens.append({"label": label, "role": "sensitivity_not_primary", "method": alt,
                     "statistic": rr.get("statistic"), "p_value": _pval(rr.get("p_value")),
                     "effect_size": {"name": rr.get("statistic_name"), "estimate": rr.get("statistic")},
                     "test_variant": rr.get("test_variant")})
    flagged_ids = set()
    for col in (xcol, ycol):
        ov = (outlier.get("variables") or {}).get(col)
        if ov:
            flagged_ids.update(int(a["row_id"]) for a in (ov.get("iqr_flagged_rows") if outlier.get("method") == "iqr" else ov.get("modified_z_flagged_rows", [])))
    if flagged_ids:
        xf = [float(r[xcol]) for r in valid if int(r["_row_id"]) not in flagged_ids]
        yf = [float(r[ycol]) for r in valid if int(r["_row_id"]) not in flagged_ids]
        if len(xf) >= 3:
            rr = pr.correlation(xf, yf, selected, conf, alpha, "two-sided", seed + 17, B)
            sens.append({"label": "exclude_iqr_flagged_values_of_either_variable", "role": "sensitivity_not_primary",
                         "excluded_row_ids": sorted(flagged_ids), "n_after": len(xf), "method": selected,
                         "statistic": rr.get("statistic"), "p_value": _pval(rr.get("p_value")),
                         "note": "outlier flags retained in primary analysis"})
    out["sensitivity"] = _clean_result(sens)
    # Conventional linear companion: when the gate selects a rank-based correlation, Pearson r is
    # still the conventional reference readers expect, so it is reported next to the primary
    # (with Fisher-z CI) instead of being buried in the sensitivity table.
    if selected != "pearson":
        rr = pr.correlation(x, y, "pearson", conf, alpha, "two-sided", seed + 17, 0)
        out["companion_conventional"] = _clean_result({
            "method": "pearson", "role": "conventional_linear_companion_not_primary",
            "statistic": rr.get("statistic"), "p_value": _pval(rr.get("p_value")),
            "r_squared": rr.get("r_squared"), "ci": rr.get("ci"), "ci_method": rr.get("ci_method"),
            "note": "Linear-moment correlation reported alongside the rank-based primary because it is the conventional reference; the gate-selected method remains the primary test"})
    return _clean_result(out)


def analyze_contingency(spec: dict[str, Any], primary: bool, plan: dict[str, Any], rows: list[dict[str, Any]],
                         opts: dict[str, Any], seed: int) -> dict[str, Any]:
    aid, rowcol, colcol = spec["id"], spec["row"], spec["column"]
    out = _base_analysis(spec, "contingency", primary, plan, [rowcol, colcol], rows)
    rm, cm = _meta(plan, rowcol), _meta(plan, colcol)
    out["variables"] = {"row": rm, "column": cm}
    valid = [r for r in rows if r.get(rowcol) is not None and r.get(colcol) is not None]
    if len(valid) < 2:
        out.update({"status": "not_testable", "notes": ["fewer than two complete category pairs"]})
        return _clean_result(out)
    res = pr.contingency([r[rowcol] for r in valid], [r[colcol] for r in valid],
                         spec.get("row_levels", rm.get("levels")), spec.get("column_levels", cm.get("levels")),
                         opts["confidence"], opts["alpha"], seed + 23, opts["B"])
    res = _clean_result(res)
    out["primary_test"] = res
    out["test"] = res
    out["status"] = "complete" if _p_from(res) is not None else "not_testable"
    out["assumptions"] = {"type": "design_and_expected_counts", "df": res.get("df"),
                          "min_expected_count": res.get("min_expected_count"),
                          "fraction_expected_lt5": res.get("fraction_expected_lt5"),
                          "chi_square_assumptions_satisfied": res.get("chi_square_assumptions_satisfied"),
                          "rationale": ("2x2 table with small expected count -> Fisher exact" if res.get("test_variant") == "fisher_exact" else
                                       ("expected-count rule met -> Pearson chi-square" if res.get("chi_square_assumptions_satisfied") else "small expected counts -> Monte-Carlo permutation p")),
                          "sampling_note": "rows are treated as a single random sample; repeated measures/clusters are not handled"}
    out["effect_size"] = {"name": "Cramer's V", "estimate": res.get("cramers_v"), "ci": res.get("cramers_v_ci"),
                          "ci_method": res.get("cramers_v_ci_method"), "odds_ratio": res.get("odds_ratio"),
                          "risk_difference": res.get("risk_difference")}
    out["confidence_interval"] = ({"estimate": "odds_ratio", **res["odds_ratio"]} if res.get("odds_ratio") else
                                  {"estimate": "Cramer's V", "interval": res.get("cramers_v_ci"), "level": opts["confidence"]})
    out["estimand"] = f"association between categorical {rm.get('label', rowcol)} and {cm.get('label', colcol)}"
    # Sensitivity: uncorrected Pearson statistic when a continuity correction was primary.
    sens = []
    if res.get("test_variant") == "pearson_chi_square_yates":
        sens.append({"label": "uncorrected_pearson_chi_square", "role": "sensitivity_not_primary",
                     "method": "Pearson chi-square without continuity correction", "p_value": _pval(res.get("uncorrected_chi_square_p_value")),
                     "statistic": res.get("pearson_chi_square")})
    out["sensitivity"] = sens
    return _clean_result(out)


def analyze_regression(spec: dict[str, Any], primary: bool, plan: dict[str, Any], rows: list[dict[str, Any]],
                       opts: dict[str, Any], seed: int) -> dict[str, Any]:
    aid, ycol, xs = spec["id"], spec["response"], list(spec["predictors"])
    cols = [ycol] + xs
    out = _base_analysis(spec, "linear_regression", primary, plan, cols, rows)
    out["variables"] = {"response": _meta(plan, ycol), "predictors": [_meta(plan, c) for c in xs]}
    valid = [r for r in rows if all(nm.finite(r.get(c)) for c in cols)]
    y = [float(r[ycol]) for r in valid]
    if len(valid) <= len(xs) + 1:
        out.update({"status": "not_testable", "notes": [f"need n>k+1; complete rows={len(valid)}, predictors={len(xs)}"]})
        return _clean_result(out)
    pred = {c: [float(r[c]) for r in valid] for c in xs}
    res = pr.linear_regression(y, pred, opts["confidence"], opts["alpha"], seed)
    res = _clean_result(res)
    # A single overall model p-value participates in the primary-test family.
    # Keep the more descriptive f_p_value field and expose its common alias.
    if res.get("f_p_value") is not None:
        res["p_value"] = res.get("f_p_value")
    out["primary_test"] = res
    out["test"] = res
    out["status"] = "complete" if res.get("testable") else "not_testable"
    out["assumptions"] = {"residual_normality": res.get("residual_normality"), "breusch_pagan": res.get("breusch_pagan"),
                          "vif": res.get("vif"), "influence_diagnostics": res.get("influence_diagnostics"),
                          "linearity_note": "OLS assumes linearity in parameters and independent observations; residual-vs-fitted and Q-Q figures are for visual screening. Breusch-Pagan screens non-constant residual variance; non-normal residuals do not by themselves invalidate large-sample OLS inference.",
                          "causality_note": "coefficients are adjusted associations, not causal effects"}
    out["effect_size"] = {"name": "R_squared", "estimate": res.get("r_squared"),
                          "adjusted_r_squared": res.get("adjusted_r_squared"), "cohens_f2": res.get("f_squared"),
                          "note": "proportion of observed outcome variance linearly accounted for in this sample"}
    out["confidence_interval"] = {"estimate": "coefficients", "level": opts["confidence"],
                                  "intervals": {c["term"]: c.get("ci") for c in res.get("coefficients", [])},
                                  "method": "classical OLS t intervals"}
    out["estimand"] = f"conditional mean of {_describe_value(_meta(plan, ycol))} as a linear function of {xs}"
    out["sensitivity"] = []
    # Control family-wise error over coefficient t-tests as a secondary, transparent screen.
    coefs = res.get("coefficients", [])
    non_intercept = [c for c in coefs if c.get("term") != "intercept" and c.get("p_value") is not None]
    if non_intercept:
        adj = pr.adjust_family([c["p_value"] for c in non_intercept])
        for i, c in enumerate(coefs):
            if c.get("term") == "intercept" or c.get("p_value") is None:
                continue
            j = next(k for k, cc in enumerate(non_intercept) if cc is c)
            c["p_value_holm"] = adj["holm"][j]
            c["p_value_bh"] = adj["bh"][j]
        out["coefficient_multiple_testing"] = {"family_id": f"{aid}:coefficients",
                                                  "method": "Holm across non-intercept coefficients",
                                                  "m": len(non_intercept)}
    return _clean_result(out)


def analyze_one_sample(spec: dict[str, Any], primary: bool, plan: dict[str, Any], rows: list[dict[str, Any]],
                       opts: dict[str, Any], seed: int) -> dict[str, Any]:
    aid, col = spec["id"], spec["outcome"]
    out = _base_analysis(spec, "one_sample", primary, plan, [col], rows)
    out["variables"] = {"outcome": _meta(plan, col)}
    xs = [float(r[col]) for r in rows if nm.finite(r.get(col))]
    mu = float(spec.get("mu", spec.get("null_value", 0.0)))
    alpha, conf = opts["alpha"], opts["confidence"]
    alternative = str(spec.get("alternative", "two-sided")).lower()
    nt = nm.normality_test(xs, opts["normality_alpha"])
    if len(xs) < 2:
        out.update({"status": "not_testable", "notes": ["n>=2 required"]})
        return _clean_result(out)
    if nt.get("normal_at_alpha") is True:
        choice, reason = "one_sample_t", "样本通过正态筛查，采用单样本 t 检验"
        proc = pr.one_sample_t(xs, mu, conf, alpha, alternative)
        out["effect_size"] = proc.get("effect_size")
        out["confidence_interval"] = {"estimate": "mean", "unit": _meta(plan, col).get("unit"), "level": conf,
                                      "interval": proc.get("ci_mean"), "method": "one-sample t interval"}
    else:
        choice, reason = "wilcoxon_signed_rank", "正态筛查不满足，对中心化后的值采用 Wilcoxon 符号秩检验"
        centered = [x - mu for x in xs]
        proc = nm.wilcoxon_signed_rank(centered, alternative, alpha)
        proc = _clean_result(proc)
        out["effect_size"] = {"name": "rank_biserial_matched", "estimate": proc.get("rank_biserial_matched"),
                              "null_value": mu}
        out["confidence_interval"] = {"estimate": "median", "interval": None, "note": "Hodges-Lehmann CI not implemented in v1; report rank-biserial effect and n"}
    out["assumptions"] = {"normality": nt, "rationale": reason}
    out["method_selection"] = {"policy": "auto_assumption_gate_v1", "selected": choice}
    out["primary_test"] = proc
    out["test"] = proc
    out["status"] = "complete" if _p_from(proc) is not None else "not_testable"
    out["estimand"] = f"mean or location of {_describe_value(_meta(plan, col))} versus null value {mu}"
    return _clean_result(out)


def analyze_paired(spec: dict[str, Any], primary: bool, plan: dict[str, Any], rows: list[dict[str, Any]],
                   opts: dict[str, Any], seed: int) -> dict[str, Any]:
    aid, cols = spec["id"], list(spec["columns"])
    out = _base_analysis(spec, "paired", primary, plan, cols, rows)
    out["variables"] = {"columns": [_meta(plan, c) for c in cols]}
    valid = [r for r in rows if all(nm.finite(r.get(c)) for c in cols)]
    a = [float(r[cols[0]]) for r in valid]
    b = [float(r[cols[1]]) for r in valid]
    diffs = [x - y for x, y in zip(a, b)]
    alpha, conf = opts["alpha"], opts["confidence"]
    alternative = str(spec.get("alternative", "two-sided")).lower()
    nt = nm.normality_test(diffs, opts["normality_alpha"])
    if len(valid) < 2:
        out.update({"status": "not_testable", "notes": ["n>=2 complete pairs required"]})
        return _clean_result(out)
    if nt.get("normal_at_alpha") is True:
        choice, reason = "paired_t", "配对差通过正态筛查，采用配对 t 检验"
        proc = pr.paired_t(diffs, conf, alpha, alternative)
        out["effect_size"] = proc.get("effect_size")
        out["confidence_interval"] = {"estimate": "mean_difference", "level": conf, "interval": proc.get("ci_mean_difference"),
                                      "method": "paired t interval for mean within-pair difference"}
    else:
        choice, reason = "wilcoxon_signed_rank", "配对差未通过正态筛查，采用 Wilcoxon 符号秩检验"
        proc = nm.wilcoxon_signed_rank(diffs, alternative, alpha)
        proc = _clean_result(proc)
        out["effect_size"] = {"name": "rank_biserial_matched", "estimate": proc.get("rank_biserial_matched")}
        out["confidence_interval"] = {"estimate": "median_difference", "interval": None, "note": "Hodges-Lehmann interval not implemented in v1"}
    out["assumptions"] = {"normality_of_differences": nt, "rationale": reason,
                          "paired_design_note": "pairs are defined by row position; verify that both columns belong to the same unit before analysis"}
    out["method_selection"] = {"policy": "auto_assumption_gate_v1", "selected": choice}
    out["primary_test"] = proc
    out["test"] = proc
    out["descriptive_of_differences"] = nm.numeric_descriptives(diffs, conf)
    out["status"] = "complete" if _p_from(proc) is not None else "not_testable"
    out["estimand"] = f"mean within-unit change: {_describe_value(_meta(plan, cols[1]))} minus {_describe_value(_meta(plan, cols[0]))} negated (first minus second convention: {cols[0]} minus {cols[1]})"
    return _clean_result(out)


def _apply_family_adjustments(inferences: dict[str, dict[str, Any]], opts: dict[str, Any]) -> dict[str, Any]:
    families: dict[str, list[tuple[dict[str, Any], str]]] = {}
    # Primary tests grouped by explicit family or their own id.
    for aid, out in inferences.items():
        if out.get("status") == "not_testable":
            continue
        pt = out.get("primary_test")
        if isinstance(pt, dict) and _p_from(pt) is not None and "p_value" in pt:
            spec = out.get("specification") or {}
            family = str(spec.get("family") or aid)
            families.setdefault(family, []).append((pt, aid))
        ph = out.get("posthoc")
        if isinstance(ph, dict):
            fam2 = str(ph.get("family_id") or f"{aid}:pairwise")
            for c in ph.get("comparisons", []):
                if _p_from(c) is not None:
                    families.setdefault(fam2, []).append((c, f"{aid}:posthoc"))
    report: dict[str, Any] = {}
    mc_method = opts["mc_method"]
    for fam, entries in families.items():
        for _entry in entries:
            if not isinstance(_entry, tuple) or not isinstance(_entry[0], dict):
                raise TypeError(f"internal family entry shape error for {fam}: {type(_entry).__name__} {_entry!r}")
        ps = [_pval(r.get("p_value")) for r, _ in entries]
        adj = pr.adjust_family(ps)
        chosen_key = "bh" if mc_method == "bh" else "holm"
        report[fam] = {"m": len(entries), "method": ("none" if mc_method == "none" else ("Benjamini-Hochberg" if mc_method == "bh" else "Holm")),
                       "members": []}
        for i, (rec, tag) in enumerate(entries):
            raw = ps[i]
            rec["raw_p_value"] = raw
            rec["p_value_holm"] = adj["holm"][i]
            rec["p_value_bh"] = adj["bh"][i]
            rec["p_value_adjusted"] = raw if mc_method == "none" else (adj["bh"][i] if mc_method == "bh" else adj["holm"][i])
            rec["adjustment_method"] = "none" if mc_method == "none" else ("Benjamini-Hochberg" if mc_method == "bh" else "Holm")
            rec["family_id"] = fam
            rec["family_size"] = len(entries)
            rec["significant_after_family_adjustment"] = bool(rec["p_value_adjusted"] is not None and rec["p_value_adjusted"] < opts["alpha"])
            report[fam]["members"].append({"member": tag, "raw_p_value": raw, "p_value_holm": adj["holm"][i],
                                             "p_value_bh": adj["bh"][i], "p_value_adjusted": rec["p_value_adjusted"],
                                             "significant_after_family_adjustment": rec["significant_after_family_adjustment"]})
        # Update analysis-level flag from adjusted p.
        for rec, tag in entries:
            if tag in inferences:
                inferences[tag]["significant_after_family_adjustment"] = rec["significant_after_family_adjustment"]
                inferences[tag]["adjusted_p_value_for_primary_test"] = rec["p_value_adjusted"]
                inferences[tag]["multiple_testing_family"] = fam
    for fam, info in report.items():
        if info["m"] == 1 and mc_method != "none":
            info["note"] = "Family has one test; Holm and BH adjusted p equal the raw p. Across distinct analyses, no adjustment is implied unless they share an explicit family."
    for _aid, _out in inferences.items():
        if isinstance(_out.get("primary_test"), dict):
            _out["test"] = _out["primary_test"]
    return report


def run_analysis(case_path: str | Path, plan: dict[str, Any] | Path | str, out_dir: str | Path,
                 work_dir: str | Path | None = None) -> dict[str, Any]:
    """Execute a declarative analysis plan and write result.json, report.md and evidence."""
    t0 = time.time()
    case_path = Path(case_path).resolve()
    out = Path(out_dir).resolve()
    work = Path(work_dir).resolve() if work_dir else out / "work"
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    if isinstance(plan, (str, Path)):
        plan = read_json(plan)
    if not isinstance(plan, dict):
        raise PlanError("plan must be a JSON object")
    case = read_json(case_path)
    if not isinstance(case, dict):
        raise PlanError("case.json must be an object")
    if not plan.get("source"):
        raise PlanError("plan needs source; run 'inspect' and copy a candidate path")
    loaded = load_source(case, case_path, plan["source"])
    columns = loaded["columns"]
    plan = prepare_plan(plan, case, columns)
    opts = _options(plan)
    case_id = plan.get("case_id") or case.get("case_id") or case.get("id") or case.get("task_id") or case_path.stem

    warnings: list[str] = list(loaded.get("warnings") or [])
    cleaned = clean_table(loaded, plan, work, out)
    rows = cleaned["rows"]
    outlier = outlier_screen(rows, columns, plan["variables"], plan.get("cleaning") or {})
    outliers_path = out / "outlier_screen.json"
    outliers_path.write_text(json.dumps(sanitize_json(outlier), ensure_ascii=False, indent=2), encoding="utf-8")

    # Descriptive summaries for all declared variables (numeric and categorical).
    descriptives = {}
    for col, meta in plan["variables"].items():
        vals = [r.get(col) for r in rows]
        descriptives[col] = _descriptive_for_variable(vals, meta, opts["confidence"])
        try:
            descriptives[col]["descriptive"] = sanitize_json(descriptives[col].get("descriptive"))
        except Exception:
            pass
    # Pairwise-complete correlations for an at-a-glance overview of numeric variables.
    numeric_cols = [c for c, m in plan["variables"].items() if m.get("type") == "numeric"]
    corr_matrix = []
    for i, ca in enumerate(numeric_cols):
        for cb in numeric_cols[i + 1:]:
            pairs = [(float(r[ca]), float(r[cb])) for r in rows if nm.finite(r.get(ca)) and nm.finite(r.get(cb))]
            if len(pairs) >= 3:
                xs, ys = [v[0] for v in pairs], [v[1] for v in pairs]
                r = nm.pearson(xs, ys)
                rr = nm.ranks(xs); rrk = nm.ranks(ys)
                rho = nm.pearson(rr[0], rrk[0])
                corr_matrix.append({"x": ca, "y": cb, "n_pairwise_complete": len(pairs),
                                    "pearson_r": r, "spearman_rho": rho})

    inferences: dict[str, dict[str, Any]] = {}
    specs: list[tuple[dict[str, Any], bool]] = []
    if plan.get("primary") is not None:
        specs.append((plan["primary"], True))
    specs.extend((s, False) for s in plan.get("secondary") or [])
    for i, (spec, primary) in enumerate(specs):
        kind = spec["kind"]
        seed = opts["seed"] + 101 * i
        try:
            if kind == "group_comparison":
                res = analyze_group_comparison(spec, primary, plan, rows, opts, seed, outlier,
                                               cleaned["summary"]["duplicates"], cleaned["cleaned_all_rows"])
            elif kind == "correlation":
                res = analyze_correlation(spec, primary, plan, rows, opts, seed, outlier)
            elif kind == "contingency":
                res = analyze_contingency(spec, primary, plan, rows, opts, seed)
            elif kind == "linear_regression":
                res = analyze_regression(spec, primary, plan, rows, opts, seed)
            elif kind == "one_sample":
                res = analyze_one_sample(spec, primary, plan, rows, opts, seed)
            elif kind == "paired":
                res = analyze_paired(spec, primary, plan, rows, opts, seed)
            else:
                raise PlanError(f"unsupported kind {kind}")
        except Exception as exc:
            res = {"id": spec["id"], "kind": kind, "role": "primary" if primary else "secondary_exploratory",
                   "primary": primary, "status": "error", "error": f"{type(exc).__name__}: {exc}",
                   "specification": spec}
            warnings.append(f"analysis {spec['id']} raised {type(exc).__name__}: {exc}")
        inferences[spec["id"]] = res
    mc_report = _apply_family_adjustments(inferences, opts)

    # Flattened, contract-friendly views without duplicating heavy sensitivity objects.
    hypothesis_tests = []
    effect_sizes = {}
    confidence_intervals = {}
    assumptions = {}
    sensitivity_analyses = {}
    for aid, res in inferences.items():
        assumptions[aid] = res.get("assumptions")
        sensitivity_analyses[aid] = res.get("sensitivity")
        pt = res.get("primary_test")
        if isinstance(pt, dict):
            if res.get("kind") == "correlation":
                _stat = pt.get("statistic")
            elif res.get("kind") == "contingency":
                _stat = pt.get("pearson_chi_square")
            elif res.get("kind") == "linear_regression":
                _stat = pt.get("f_statistic")
            else:
                _stat = pt.get("t", pt.get("F", pt.get("H", pt.get("chi_square"))))
            hypothesis_tests.append({"analysis_id": aid, "role": res.get("role"), "kind": res.get("kind"),
                                     "method": pt.get("method"), "statistic": _stat,
                                     "statistic_name": pt.get("statistic_name"),
                                     "df": pt.get("df", pt.get("df1", pt.get("df_model"))), "df2": pt.get("df2", pt.get("df_residual")),
                                     "p_value": pt.get("p_value"), "p_value_adjusted": pt.get("p_value_adjusted"),
                                     "adjustment_method": pt.get("adjustment_method"),
                                     "significant_after_family_adjustment": pt.get("significant_after_family_adjustment"),
                                     "alternative": pt.get("alternative"), "test_variant": pt.get("test_variant")})
        if res.get("effect_size") is not None:
            effect_sizes[aid] = res.get("effect_size")
        if res.get("confidence_interval") is not None:
            confidence_intervals[aid] = res.get("confidence_interval")

    cleanup_aliases = {
        "cleaned_data": {"file": "cleaned_data.csv", "format": "csv", "rows": len(rows), "columns": columns,
                         "row_id_column": "source_row_id", "raw_snapshot": "work/raw_snapshot.jsonl",
                         "note": "Cleaned analytic table after declared unit conversions and any plan-authorized deduplication; missing values remain blank, never imputed."},
        "data_dictionary": [{"column": c, **m} for c, m in plan["variables"].items()],
        "code": {"language": "Python 3.10+", "entrypoint": "scripts/statlab.py", "library": "scripts/statlab/",
                 "plan_is_external_configuration": True, "engine_version": __version__,
                 "recompute": "python scripts/statlab.py run <case.json> --plan <analysis_plan.json> --out <output_dir> --work <work_dir>"},
    }
    result: dict[str, Any] = {
        "schema_version": "statlab-result/1",
        "engine": {"name": "StatLab", "version": __version__, "plan_schema": "statlab-plan/1"},
        "case_id": case_id,
        "title": plan.get("title") or case.get("title") or "",
        "question": plan.get("question") or "",
        "is_synthetic_example": bool(plan.get("example") or plan.get("is_example")),
        "status": "complete",
        "primary_analysis_id": next((aid for aid, r in inferences.items() if r.get("primary")), None),
        "input": {"case_file": str(case_path), "case_sha256": sha256_file(case_path),
                  "source": loaded.get("provenance"), "raw_table_sha256": cleaned["summary"]["hashes"]["raw_rows_sha256"],
                  "plan": plan},
        "data_dictionary_used": [{"column": c, **m} for c, m in plan["variables"].items()],
        "data_quality": cleaned["summary"],
        "outlier_screen": outlier,
        "descriptive_statistics": descriptives,
        "correlation_overview_unadjusted": corr_matrix,
        "assumptions": assumptions,
        "inferences": inferences,
        "hypothesis_tests": hypothesis_tests,
        "effect_sizes": effect_sizes,
        "confidence_intervals": confidence_intervals,
        "multiple_comparisons": mc_report,
        "sensitivity_analyses": sensitivity_analyses,
        "uncertainty": {"confidence_level": opts["confidence"], "alpha": opts["alpha"],
                        "interval_definition": "Frequentist intervals describe the long-run coverage of a procedure for the named population parameter; they are not intervals containing 95% of individuals or a posterior probability that the parameter lies in the interval after seeing these data.",
                        "bootstrap_seed": opts["seed"], "bootstrap_resamples": opts["B"],
                        "dependence": "Inference assumes independent observations within and across groups unless the design explicitly pairs observations; no complex survey, clustering, repeated-measures or causal identification adjustment is applied.",
                        "scope": "Observed dataset. No external validity or causal claims without design justification."},
        "warnings": warnings,
        "limitations": [],
        "software": {"python": sys.version.split()[0], "platform": platform.platform(),
                     "numpy": _version_or_none("numpy"), "scipy": nm.SCIPY_VERSION,
                     "statistical_backend": "scipy where available; documented pure-Python fallback otherwise"},
        "reproducibility": {"command": f"python scripts/statlab.py run <case.json> --plan <analysis_plan.json> --out <output_dir> --work <work_dir>",
                            "random_seed": opts["seed"], "deterministic": True,
                            "plan_sha256": _hash_json(plan), "case_sha256": sha256_file(case_path),
                            "result_schema": "statlab-result/1",
                            "runtime_artifacts_are_retained_separately_from_submission": True},
        "artifacts": {"result_json": str(out / "result.json"), "report_md": str(out / "report.md"),
                      "cleaned_csv": str(out / "cleaned_data.csv"), "change_log": str(out / "change_log.jsonl"),
                      "outlier_screen": str(outliers_path), "figures_dir": str(out / "figures")},
        "output_contract_source": case.get("output_contract") if isinstance(case, dict) else None,
        "contract_guidance": "Review case.json/task.md for required output keys. This file provides statistical content under descriptive_statistics, hypothesis_tests, effect_sizes, confidence_intervals, data_quality, figures, interpretation, etc.; the orchestrator must map or add any differently named required fields without inventing values.",
    }
    result.update(cleanup_aliases)
    result["contract_alignment"] = _contract_alignment(case, result)
    # Deferred imports avoid a cycle: reporting uses result schema only.
    from .reporting import attach_interpretation_and_report, make_figures, finalize_result
    make_figures(result, out, plan, rows, work)
    attach_interpretation_and_report(result, plan, opts)
    finalize_result(result, plan, rows, loaded, cleaned, opts, out, work)
    # Reporting/finalization add figures, interpretation, summary and self_checks after the first
    # alignment pass; recompute so those fields are no longer reported as missing.
    result["contract_alignment"] = _contract_alignment(case, result)
    out_json = out / "result.json"
    out_json.write_text(json.dumps(sanitize_json(result), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    # The result itself is written last; add its digest to the auxiliary manifest.
    manifest_path = out / "manifest.json"
    if manifest_path.exists():
        import hashlib
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"] = [f for f in manifest.get("files", []) if f.get("path") != "result.json"]
        manifest["files"].append({"path": "result.json", "bytes": out_json.stat().st_size,
                                  "sha256": hashlib.sha256(out_json.read_bytes()).hexdigest()})
        manifest["note"] = "manifest.json and raw work snapshots are auxiliary; result.json is the authoritative structured output."
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def _version_or_none(name: str) -> str | None:
    try:
        import importlib.metadata as md
        return md.version(name)
    except Exception:
        return None


def _contract_alignment(case: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Inspect declared output-contract fields without fabricating missing content."""
    oc = case.get("output_contract") if isinstance(case, dict) else None
    if oc is None:
        return {"contract_declared_in_case_json": False, "note": "No output_contract key in case.json; follow task.md and the plan."}
    candidates: list[str] = []
    if isinstance(oc, list) and all(isinstance(x, str) for x in oc):
        candidates = list(oc)
    elif isinstance(oc, dict):
        for key in ("required_fields", "required", "fields", "required_keys", "output_fields", "result_fields"):
            v = oc.get(key)
            if isinstance(v, list) and all(isinstance(x, str) for x in v):
                candidates = list(v)
                break
        # JSON-Schema-like contracts: {"schema": {"required": [...]}} or {"properties": {...}}.
        if not candidates and isinstance(oc.get("schema"), dict):
            v = oc["schema"].get("required")
            if isinstance(v, list) and all(isinstance(x, str) for x in v):
                candidates = list(v)
        if not candidates and isinstance(oc.get("properties"), dict):
            candidates = [str(k) for k in oc["properties"].keys()]
    present = [k for k in candidates if k in result]
    missing = [k for k in candidates if k not in result]
    empty = [k for k in present if result.get(k) in (None, "", [], {})]
    return {"contract_declared_in_case_json": True, "declared_contract": oc,
            "candidate_required_fields": candidates,
            "present_top_level_fields": present, "missing_top_level_fields": missing,
            "present_but_empty_fields": empty,
            "note": "Presence checks are mechanical only. The analyst must read task.md and the full contract, map semantically equivalent fields if needed, and never fabricate a field that the computations did not produce. Fields listed as present_but_empty exist but carry no content; decide from task.md whether they must be filled."}


def _tukey_hsd_companion(gs: list[list[float]], labels: list[str]) -> dict[str, Any]:
    """Tukey-Kramer HSD pairwise p-values via SciPy when available; honest 'unavailable' otherwise."""
    try:
        from scipy.stats import tukey_hsd  # SciPy >= 1.8
    except Exception:
        return {"available": False, "method": "Tukey-Kramer HSD",
                "note": "scipy.stats.tukey_hsd is not available in this interpreter; the Holm-adjusted pairwise family is the only multiplicity-controlled post-hoc route"}
    try:
        res = tukey_hsd(*gs)
        pvals = res.pvalue
        pairs: list[str] = []
        values: list[float] = []
        for ia in range(len(labels)):
            for ib in range(ia + 1, len(labels)):
                pairs.append(f"{labels[ia]} minus {labels[ib]}")
                values.append(float(pvals[ia, ib]))
        return {"available": True, "method": "Tukey-Kramer HSD", "backend": f"scipy {nm.SCIPY_VERSION}",
                "controls": "family-wise error rate over all pairwise contrasts",
                "comparisons": [{"contrast": p, "p_value_tukey_hsd": v} for p, v in zip(pairs, values)],
                "p_values_in_comparison_order": values,
                "note": "Conventional post-hoc companion reported next to the Holm-adjusted pairwise Welch t family, which remains the Skill's adjusted family; Tukey p-values are not used to replace it"}
    except Exception as exc:
        return {"available": False, "method": "Tukey-Kramer HSD",
                "note": f"tukey_hsd failed: {type(exc).__name__}: {exc}"}


def _hash_json(obj: Any) -> str:
    import hashlib
    return hashlib.sha256(compact_json(obj).encode("utf-8")).hexdigest()


def run_from_files(case_path: str | Path, plan_path: str | Path, out_dir: str | Path,
                   work_dir: str | Path | None = None) -> dict[str, Any]:
    return run_analysis(case_path, plan_path, out_dir, work_dir)
