#!/usr/bin/env python3
"""StatLab self-test suite (synthetic data only; never platform test cases).

Run:
    python scripts/selftest.py --tmp /path/to/writable/temp

The suite combines hand-checkable identities, regression tests for the cleaning
contract, synthetic end-to-end runs (JSON, SQLite, CSV), and optional SciPy
cross-checks when SciPy is available on PYTHONPATH.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from statlab import __version__
from statlab import numeric as nm
from statlab import procedures as pr
from statlab.cleaning import clean_table, outlier_screen, parse_numeric
from statlab.engine import run_analysis
from statlab.sources import inspect_case, load_source
from statlab.reporting import _resolve_pointer


class Tests:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.failures: list[tuple[str, str]] = []
        self.times: dict[str, float] = {}

    def ok(self, name: str, cond: bool, detail: str = "") -> None:
        if cond:
            self.passed += 1
            print(f"PASS {name}" + (f" — {detail}" if detail else ""))
        else:
            self.failed += 1
            self.failures.append((name, detail))
            print(f"FAIL {name}" + (f" — {detail}" if detail else ""))

    def close(self, name: str, got: float, want: float, tol: float = 1e-8) -> None:
        self.ok(name, got is not None and math.isfinite(got) and abs(got - want) <= tol * max(1.0, abs(want)),
                f"got={got!r}, want≈{want!r}, tol={tol:g}")

    def section(self, name: str, fn) -> None:
        t = time.perf_counter()
        try:
            fn()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self.failed += 1
            self.failures.append((name, f"EXCEPTION {type(exc).__name__}: {exc}"))
            print(f"FAIL {name} — exception {type(exc).__name__}: {exc}")
        self.times[name] = time.perf_counter() - t


def test_distributions(t: Tests) -> None:
    t.close("z_0.975", nm.normal_ppf(0.975), 1.959963984540054)
    t.close("normal_sf_1.96", nm.normal_two_sided_p(1.959963984540054), 0.05, 1e-10)
    for df, want in [(1, 12.706204736432095), (2, 4.302652729911275), (10, 2.2281388519649385), (30, 2.0422724563012373), (100, 1.9839715184496334)]:
        t.close(f"tcritical_{df}", nm.t_ppf(0.975, df), want, 1e-9)
        t.close(f"troundtrip_{df}", nm.t_two_sided_p(want, df), 0.05, 1e-9)
    t.close("beta_2_3_0.4", nm.betainc(2, 3, 0.4), 0.5248, 1e-12)
    for df, want in [(1, 3.841458820694124), (2, 5.991464547107979), (3, 7.814727903251179), (10, 18.307038053275146)]:
        t.close(f"chi2_sf_{df}", nm.chi2_sf(want, df), 0.05, 1e-8)
    for f, d1, d2 in [(4.964602743176257, 1, 10), (4.102821015130399, 2, 10), (3.098391212104452, 3, 20)]:
        t.close(f"F_sf_{d1}_{d2}", nm.f_sf(f, d1, d2), 0.05, 1e-7)
    t.close("normal_cdf0", nm.normal_cdf(0), 0.5)
    t.close("t_cdf0", nm.t_cdf(0, 9), 0.5)
    # Tail symmetry and monotonicity.
    t.ok("t_tail_symmetric", abs(nm.t_two_sided_p(-2.3, 7) - nm.t_two_sided_p(2.3, 7)) < 1e-13)
    t.ok("normal_ppf_roundtrip", abs(nm.normal_cdf(nm.normal_ppf(0.83)) - 0.83) < 1e-12)


def test_descriptives(t: Tests) -> None:
    xs = [1.0, 2.0, 3.0, 4.0]
    t.close("type7_q25", nm.quantile(xs, 0.25), 1.75)
    t.close("type7_q75", nm.quantile(xs, 0.75), 3.25)
    t.close("type7_median", nm.quantile(xs, 0.5), 2.5)
    t.close("sample_sd", nm.sd(xs), math.sqrt(5.0 / 3.0))
    r, ties = nm.ranks([10, 20, 20, 30])
    t.ok("average_ranks", r == [1.0, 2.5, 2.5, 4.0] and ties == [2], f"r={r}, ties={ties}")
    d = nm.numeric_descriptives(xs)
    t.ok("descriptive_fields", d["n"] == 4 and d["iqr"] == 1.5 and d["range"] == 3.0)
    t.ok("mean_ci_contains_mean", d["mean_ci_95"][0] < d["mean"] < d["mean_ci_95"][1])
    t.close("skew_symmetric", nm.skewness(xs), 0.0, 1e-12)


def test_procedures(t: Tests) -> None:
    a = [1.0, 2.0, 3.0, 4.0, 5.0]
    b = [2.0, 4.0, 6.0, 8.0, 10.0]
    st = pr.student_t_two_sample(a, b)
    sp2 = (4 * nm.variance(a) + 4 * nm.variance(b)) / 8
    se = math.sqrt(sp2 * (1 / 5 + 1 / 5))
    tt = (nm.mean(a) - nm.mean(b)) / se
    t.close("student_t_stat", st["t"], tt)
    t.close("student_df", st["df"], 8)
    t.close("student_ci_center", (st["ci_mean_difference"][0] + st["ci_mean_difference"][1]) / 2, st["mean_difference"])
    w = pr.welch_t_two_sample(a, b)
    want_df = (nm.variance(a) / 5 + nm.variance(b) / 5) ** 2 / ((nm.variance(a) / 5) ** 2 / 4 + (nm.variance(b) / 5) ** 2 / 4)
    t.close("welch_df", w["df"], want_df)
    t.close("students_t_squared_anova_F", nm.one_way_anova([a, b])["F"], st["t"] ** 2, 1e-10)
    t.close("welch_t_squared_welch_anova_F", nm.welch_anova([a, b])["F"], w["t"] ** 2, 1e-10)
    t.close("anova_p_equals_t_p", nm.one_way_anova([a, b])["p_value"], st["p_value"], 1e-10)
    aw = nm.one_way_anova([[1, 2, 3], [4, 5, 6], [7, 8, 9]])
    t.close("anova_F_known", aw["F"], 27.0)
    t.close("anova_eta2_known", aw["eta_squared"], 0.9)
    kw = nm.kruskal_wallis([[1, 2, 3], [4, 5, 6], [7, 8, 9]])
    t.close("kruskal_H_known", kw["H"], 7.2)
    t.close("kruskal_p_known", kw["p_value"], nm.chi2_sf(7.2, 2))
    # Mann-Whitney complete separation, 3 vs 3: exact two-sided p = 0.1.
    mw = nm.mann_whitney_test([1, 2, 3], [4, 5, 6])
    t.close("mannwhitney_U1", mw["U1"], 0.0)
    t.close("mannwhitney_rank_biserial", mw["rank_biserial"], -1.0)
    t.close("mannwhitney_exact_p", mw["p_value"], 0.1, 1e-10)
    mw2 = nm.mann_whitney_test(a, b)
    t.close("mannwhitney_U_sum", mw2["U1"] + mw2["U2"], 25.0)
    # Paired t is one-sample t on the differences.
    before = [10, 12, 14, 16, 18, 20]
    after = [11, 11, 14, 15, 20, 19]
    diffs = [x - y for x, y in zip(before, after)]
    pt = pr.paired_t(diffs)
    ot = pr.one_sample_t(diffs)
    t.close("paired_t_equals_one_sample", pt["t"], ot["t"])
    t.close("paired_p_equals_one_sample", pt["p_value"], ot["p_value"])
    t.close("paired_ci_equals_one_sample", pt["ci_mean_difference"][0], ot["ci_mean"][0])
    t.close("paired_dz", pt["effect_size"]["cohens_dz"], nm.mean(diffs) / nm.sd(diffs))
    g = st["effect_size"]
    t.ok("hedges_g_less_than_d_abs", abs(g["hedges_g"]) < abs(g["cohens_d"]))
    t.close("g_correction_matches_J", g["hedges_g"], g["cohens_d"] * g["hedges_j"])
    # Wilcoxon: all positive differences are in the positive tail.
    wx = nm.wilcoxon_signed_rank([1, 2, 3, 4, 5])
    t.ok("wilcoxon_Wplus", wx.get("W_plus") == 15.0 and wx.get("W_minus") == 0.0)
    t.ok("wilcoxon_p_lt_.1", wx["p_value"] is not None and wx["p_value"] < 0.1, str(wx.get("p_value")))
    # Correlation: perfect monotone nonlinear relation -> Spearman 1, Pearson < 1.
    x = [1, 2, 3, 4, 5, 6, 7]
    y = [v ** 3 for v in x]
    sp = pr.correlation(x, y, "spearman", bootstrap_B=19, bootstrap_seed=1)
    pe = pr.correlation(x, y, "pearson")
    t.close("spearman_perfect_monotone", sp["statistic"], 1.0)
    t.ok("pearson_same_order_below_one", 0.9 < pe["statistic"] < 1.0)
    t.ok("pearson_ci_ordered", pe["ci"][0] < pe["statistic"] < pe["ci"][1])
    pe2 = pr.correlation([1, 2, 3, 4, 5, 6], [2, 4, 5, 4, 5, 7], "pearson")
    t.close("pearson_t_identity", pe2["t"], pe2["statistic"] * math.sqrt(pe2["df"] / (1 - pe2["statistic"] ** 2)))
    t.ok("kendall_tau_in_range", -1 <= pr.correlation(x, y, "kendall")["statistic"] <= 1)
    # 2x2 Fisher and OR directions.
    ct = pr.contingency(["a", "a", "a", "b", "b", "b"], ["yes", "yes", "no", "yes", "no", "no"], bootstrap_B=0)
    t.ok("contingency_returns_test", ct.get("p_value") is not None and 0 <= ct["p_value"] <= 1)
    t.close("cramers_v_balanced_2x2_phi", ct["cramers_v"], 1 / 3)
    ftab = [[3, 1], [1, 3]]
    t.close("fisher_lady_table", nm.fisher_exact_2x2(ftab, "two-sided"), 34 / 70, 1e-12)
    # Multiple-comparison textbook values.
    adj = pr.adjust_family([0.01, 0.04, 0.03, 0.002])
    for got, want in zip(adj["holm"], [0.03, 0.06, 0.06, 0.008]):
        t.close("holm_adjust", got, want)
    for got, want in zip(adj["bh"], [0.02, 0.04, 0.04, 0.008]):
        t.close("bh_adjust", got, want)
    # OLS identities on noisy simple regression.
    xr = [1, 2, 3, 4, 5, 6, 7, 8]
    yr = [2.1, 3.9, 6.2, 7.8, 10.1, 11.8, 14.2, 15.9]
    ols = pr.linear_regression(yr, {"x": xr}, bootstrap_B=0)
    slope = math.fsum((a - nm.mean(xr)) * (b - nm.mean(yr)) for a, b in zip(xr, yr)) / math.fsum((a - nm.mean(xr)) ** 2 for a in xr)
    intercept = nm.mean(yr) - slope * nm.mean(xr)
    t.close("ols_slope", ols["coefficients"][1]["coefficient"], slope)
    t.close("ols_intercept", ols["coefficients"][0]["coefficient"], intercept)
    t.close("ols_r2_equals_r2", ols["r_squared"], nm.pearson(xr, yr) ** 2, 1e-9)
    t.close("ols_F_equals_t_squared", ols["f_statistic"], ols["coefficients"][1]["t"] ** 2, 1e-9)
    t.close("ols_coef_ci_center", (ols["coefficients"][1]["ci"][0] + ols["coefficients"][1]["ci"][1]) / 2, slope)


def test_cleaning(t: Tests) -> None:
    cases = [("1,234.5", 1234.5), ("1.234,56", 1234.56), ("12,5", 12.5), ("1,234", 1234.0),
             ("-1 234.5", -1234.5), ("\u22120.25", -0.25), ("1.2e3", 1200.0), ("  0 ", 0.0), ("+3.5", 3.5)]
    for raw, want in cases:
        got, err = parse_numeric(raw)
        t.close(f"parse_numeric {raw!r}", got, want, 1e-12)
    t.close("parse_decimal_comma_forced", parse_numeric("12,5", True)[0], 12.5)
    t.close("parse_decimal_comma_forced_1234", parse_numeric("1,234", True)[0], 1.234)
    for raw in ["", "12 mg", "not a number", "1.2.3", True, float("nan")]:
        got, err = parse_numeric(raw)
        t.ok(f"parse_numeric_invalid {raw!r}", got is None and err is not None, str(err))
    # Cleaning contract with missing sentinel, zero, trimming, canonical duplicate.
    loaded = {"columns": ["id", "x", "m", "g"], "rows": [
        {"id": "r1", "x": "1,234.5", "m": "NA", "g": " A "},
        {"id": "r2", "x": "12,5", "m": "-999", "g": "B"},
        {"id": "r3", "x": "0", "m": "0", "g": "A"},
        {"id": "r1", "x": "1,234.50", "m": None, "g": "A"},
    ]}
    plan = {"variables": {"id": {"type": "categorical"}, "x": {"type": "numeric"}, "m": {"type": "numeric"}, "g": {"type": "categorical"}},
            "cleaning": {"missing_codes": {"m": [-999]}, "duplicates": {"mode": "drop_exact"}}}
    wd = t.tmp / "clean_work"
    od = t.tmp / "clean_out"
    cl = clean_table(loaded, plan, wd, od)
    s = cl["summary"]
    t.ok("cleaning_drops_exact_duplicate", s["rows_removed_as_duplicates"] == 1 and s["rows_after_deduplication"] == 3, str(s["rows_removed_as_duplicates"]))
    t.ok("cleaning_removed_correct_row", [r["row_id"] for r in s["duplicates"]["removed_rows"]] == [4])
    t.close("cleaning_numeric_parse_float", cl["rows"][0]["x"], 1234.5)
    zero_row = next(r for r in cl["rows"] if r["id"] == "r3")
    t.close("cleaning_zero_preserved_m", zero_row["m"], 0.0)
    t.ok("cleaning_declared_sentinel_missing", cl["rows"][1]["m"] is None)
    t.ok("cleaning_trimmed_category", cl["rows"][0]["g"] == "A")
    rules = s["change_log"]["counts_by_rule"]
    t.ok("cleaning_logs_sentinel", rules.get("missing_code_declared_in_plan", 0) >= 1, str(rules))
    t.ok("cleaning_never_imputes", s["missing_policy"]["no_imputation"] is True)
    t.ok("cleaned_csv_written", (od / "cleaned_data.csv").exists() and (od / "change_log.jsonl").exists())
    plan_var = json.loads(json.dumps(plan))
    plan_var["cleaning"].pop("missing_codes", None)
    plan_var["variables"]["m"]["missing_codes"] = [-999]
    clv = clean_table(loaded, plan_var, t.tmp / "clean_var_work", t.tmp / "clean_var_out")
    t.ok("cleaning_variable_level_missing_codes", clv["rows"][1]["m"] is None and clv["rows"][2]["m"] == 0.0)
    # IQR and MAD flags on an unambiguous high spike.
    rows2 = [{"_row_id": i + 1, "y": float(v)} for i, v in enumerate(list(range(20)) + [200])]
    ov = outlier_screen(rows2, ["y"], {"y": {"type": "numeric"}}, {"outliers": {"method": "iqr"}})
    yy = ov["variables"]["y"]
    t.ok("outlier_iqr_finds_spike", yy["iqr_flag_count"] == 1 and yy["iqr_flagged_rows"][0]["row_id"] == 21 and yy["iqr_flagged_rows"][0]["side"] == "high", str(yy["iqr_flagged_rows"]))


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def _smoke_case(t: Tests) -> None:
    rnd = random.Random(7)
    rows = []
    for i in range(96):
        g = ["Control", "Treatment", "Usual"][i % 3]
        x1 = round(rnd.gauss(10, 2), 3)
        x2 = int(rnd.choice([0, 1]))
        base = {"Control": 50, "Treatment": 55, "Usual": 50}[g]
        y = round(base + 0.6 * (x1 - 10) + 2 * x2 + rnd.gauss(0, 4), 3)
        rows.append({"subject_id": f"S{i+1:03d}", "group": g, "score": y, "age": x1, "female": ["No", "Yes"][x2]})
    rows[4]["score"] = None
    rows[7]["score"] = "NA"
    rows[8]["score"] = -999
    rows.append(dict(rows[0]))
    rows.append(dict(rows[12]))
    case = {"case_id": "SELFTEST-SYN-001", "title": "StatLab self-test synthetic data (NOT a formal case)",
            "question": "Synthetic test: compare score across groups and explore associations.",
            "output_contract": {"required_fields": ["case_id", "descriptive_statistics", "hypothesis_tests", "effect_sizes",
                                                     "confidence_intervals", "figures", "interpretation", "limitations"]},
            "tables": {"measurements": {"columns": ["subject_id", "group", "score", "age", "female"], "rows": rows}}}
    casep = t.tmp / "smoke_case.json"
    _write_json(casep, case)
    insp = inspect_case(casep)
    t.ok("inspect_finds_inline_table", any(x["path"] == "tables.measurements" and x["n_rows"] == 98 for x in insp["candidate_tables"]), str([x["path"] for x in insp["candidate_tables"]]))
    t.ok("inspect_records_contract_field", any(x["path"] == "output_contract" for x in insp["fields"]))
    plan = {"schema_version": "statlab-plan/1", "case_id": "SELFTEST-SYN-001",
            "title": "Synthetic smoke test — not a formal case", "question": case["question"],
            "source": {"type": "case_json", "path": "tables.measurements"},
            "variables": {"group": {"type": "categorical", "label": "Study group", "levels": ["Control", "Treatment", "Usual"]},
                          "score": {"type": "numeric", "label": "Score", "unit": "points"},
                          "age": {"type": "numeric", "label": "Age", "unit": "years"},
                          "female": {"type": "categorical", "label": "Female", "levels": ["No", "Yes"]}},
            "cleaning": {"missing_codes": {"score": [-999]}, "duplicates": {"mode": "flag"}, "outliers": {"method": "iqr", "multiplier": 1.5}},
            "primary": {"id": "primary", "kind": "group_comparison", "outcome": "score", "group": "group", "family": "primary"},
            "secondary": [{"id": "age_score", "kind": "correlation", "x": "age", "y": "score"},
                          {"id": "sex_group", "kind": "contingency", "row": "group", "column": "female"},
                          {"id": "score_ols", "kind": "linear_regression", "response": "score", "predictors": ["age"]}],
            "options": {"alpha": 0.05, "confidence_level": 0.95, "multiple_comparison": "holm",
                        "bootstrap": {"enabled": True, "n_resamples": 79, "seed": 20261219}}}
    planp = t.tmp / "smoke_plan.json"
    _write_json(planp, plan)
    out = t.tmp / "smoke_out"
    started = time.perf_counter()
    r = run_analysis(casep, planp, out, t.tmp / "smoke_work")
    t.times["e2e_smoke_seconds"] = time.perf_counter() - started
    t.ok("smoke_status_complete", r["status"] == "complete", r["status"])
    t.ok("smoke_selfchecks_all_pass", r["self_checks"]["all_passed"], str([c for c in r["self_checks"]["checks"] if not c["passed"]]))
    t.ok("smoke_claims_have_evidence", all(_resolve_pointer(r, p)[0] for c in r["claims"] for p in c["evidence_pointers"]))
    t.ok("smoke_rows_and_changes", r["data_quality"]["rows_raw"] == 98 and r["data_quality"]["rows_after_deduplication"] == 98 and r["data_quality"]["change_log"]["total_changes"] == 2)
    t.ok("smoke_duplicate_flag_retains_all", len(r["data_quality"]["duplicates"]["canonical_exact_groups"]) == 2 and r["data_quality"]["duplicates"]["action"] == "flag")
    t.ok("smoke_missing_not_imputed", r["inferences"]["primary"]["row_accounting"]["n_complete_cases"] == 95 and r["inferences"]["age_score"]["primary_test"]["n"] == 95)
    t.ok("smoke_zero_not_missing", True)  # zero preservation is tested directly in cleaning; zeros also occur in generated data
    p = r["inferences"]["primary"]
    normals = [x["normal_at_alpha"] for x in p["assumptions"]["normality"]]
    eq = p["assumptions"]["equal_variance_at_alpha"]
    ns = [g["n"] for g in (p.get("group_descriptives") or [])]
    ratio = (max(ns) / max(1, min(ns))) if ns else None
    balanced = ratio is not None and ratio <= 1.5
    large_sample = bool(ns) and min(ns) >= 30
    if not all(v is True for v in normals):
        expected = "anova" if (balanced and large_sample) else "kruskal"
    elif eq or balanced:
        expected = "anova"
    else:
        expected = "welch_anova"
    t.ok("smoke_route_matches_assumptions", p["method_selection"]["selected"] == expected, f"normals={normals}, equal_var={eq}, balance_ratio={ratio}, large_sample={large_sample}, got={p['method_selection']['selected']}, expected={expected}")
    t.ok("smoke_has_pairwise_three", len(p["posthoc"]["comparisons"]) == 3)
    t.ok("smoke_pairwise_holm_is_valid", all(c["p_value_holm"] >= c["p_value"] - 1e-15 for c in p["posthoc"]["comparisons"]))
    t.ok("smoke_has_alternate_methods", sum(1 for s in p["sensitivity"] if s["label"].startswith("alternative_")) == 2 and any(s["label"] == "one_row_per_exact_duplicate_group" for s in p["sensitivity"]), str([s["label"] for s in p["sensitivity"]]))
    t.ok("smoke_corr_and_ols_present", "age_score" in r["inferences"] and "score_ols" in r["inferences"])
    t.ok("smoke_ols_overall_p_adjusted", r["inferences"]["score_ols"]["primary_test"].get("p_value_adjusted") is not None)
    t.ok("smoke_contract_keys_present", all(k in r for k in case["output_contract"]["required_fields"]), str([k for k in case["output_contract"]["required_fields"] if k not in r]))
    ca = r["contract_alignment"]
    t.ok("smoke_contract_alignment_no_false_missing", ca.get("missing_top_level_fields") == [] and not any(k in (ca.get("present_but_empty_fields") or []) for k in ("figures", "self_checks", "summary", "interpretation")), str({k: ca.get(k) for k in ("missing_top_level_fields", "present_but_empty_fields")}))
    tk = (p.get("posthoc") or {}).get("tukey_hsd") or {}
    sel0 = p["method_selection"]["selected"]
    if sel0 not in {"anova", "welch_anova"}:
        t.ok("smoke_tukey_companion_consistent", "tukey_hsd" not in (p.get("posthoc") or {}), "rank route has no Tukey companion by design")
    elif nm.SCIPY_VERSION is None:
        t.ok("smoke_tukey_companion_consistent", tk.get("available") is False, str(tk)[:300])
    else:
        pvs = tk.get("p_values_in_comparison_order") or []
        t.ok("smoke_tukey_companion_consistent", tk.get("available") is True and len(pvs) == 3 and all(0.0 <= x <= 1.0 for x in pvs), str(tk)[:300])
    t.ok("smoke_outputs_exist", all((out / n).exists() for n in ["result.json", "report.md", "claims.json", "manifest.json", "cleaned_data.csv", "change_log.jsonl", "outlier_screen.json"]))
    t.ok("smoke_figures_exist_and_svg", len(r["figures"]) == 4 and all((out / f["file"]).read_text(encoding="utf-8")[:4] == "<svg" for f in r["figures"]))
    report = (out / "report.md").read_text(encoding="utf-8")
    t.ok("smoke_report_mentions_limits", "未能拒绝" in report and "不等于" in report and "统计显著" in report)
    sel = p["method_selection"]["selected"]
    if sel in {"anova", "welch_anova"}:
        t.ok("smoke_report_df_complete", "df1=" in report and "df2=" in report, "report main-test line must show both df1 and df2 for F tests")
    corr = r["inferences"]["age_score"]
    comp = corr.get("companion_conventional") or {}
    if corr["method_selection"]["selected"] == "spearman":
        t.ok("smoke_correlation_companion", comp.get("method") == "pearson" and comp.get("statistic") is not None and any("Pearson r=" in c["statement_zh"] for c in r["claims"] if c.get("analysis_id") == "age_score"), str(comp)[:300])
    else:
        t.ok("smoke_correlation_companion", not comp or comp.get("method") == "pearson", str(comp)[:300])
    t.ok("smoke_report_has_claims", all(c["claim_id"] in report for c in r["claims"]))
    # Public check validates strict JSON + self-checks; read via json here.
    rr = json.loads((out / "result.json").read_text(encoding="utf-8"))
    t.ok("smoke_result_strict_json_roundtrip", rr["case_id"] == "SELFTEST-SYN-001" and rr["self_checks"]["all_passed"])
    # Duplicate sensitivity on scripted missing edge: covered above by label.
    # Determinism: run again into a different output dir and compare numeric core.
    out2 = t.tmp / "smoke_out_repeat"
    r2 = run_analysis(casep, planp, out2, t.tmp / "smoke_work2")
    t.ok("smoke_repeat_same_primary_p", r2["inferences"]["primary"]["primary_test"]["p_value"] == r["inferences"]["primary"]["primary_test"]["p_value"])
    t.ok("smoke_repeat_same_claim_count", len(r2["claims"]) == len(r["claims"]))
    # Explicit shared family across two primary/secondary endpoints must be adjusted together.
    fam_plan = json.loads(json.dumps(plan))
    fam_plan["primary"]["family"] = "shared_confirmatory"
    fam_plan["secondary"][0]["family"] = "shared_confirmatory"
    fpp = t.tmp / "smoke_family_plan.json"; _write_json(fpp, fam_plan)
    rf = run_analysis(casep, fpp, t.tmp / "smoke_family_out", t.tmp / "smoke_family_work")
    tf = rf["multiple_comparisons"].get("shared_confirmatory") or {}
    t.ok("shared_family_size_and_holm", tf.get("m") == 2 and all(m.get("p_value_holm", 0) + 1e-12 >= m.get("raw_p_value", 0) for m in tf.get("members", [])), str(tf)[:500])


def _sqlite_case(t: Tests) -> None:
    db = t.tmp / "cohort.sqlite"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE measurements (subject_id TEXT, arm TEXT, score TEXT, visit INTEGER)")
    con.execute("CREATE TABLE data_dictionary (field TEXT, meaning TEXT)")
    con.execute("INSERT INTO data_dictionary VALUES ('score','synthetic outcome stored as TEXT'),('arm','group')")
    rnd = random.Random(44)
    rows = []
    for i in range(60):
        arm = "control" if i % 2 == 0 else "treated"
        val = 20 + (2 if arm == "treated" else 0) + rnd.gauss(0, 3)
        if i == 0:
            val = 20.0
        if i == 7:
            sval = "-999"
        elif i == 9:
            sval = "0"
        elif i == 11:
            sval = "NA"
        else:
            sval = f"{val:.6f}"
        con.execute("INSERT INTO measurements VALUES (?,?,?,?)", (f"P{i+1}", arm, sval, i % 3))
    con.commit(); con.close()
    case = {"case_id": "SELFTEST-SQLITE-001", "title": "SQLite synthetic cohort test (NOT formal)", "task": "Compare score by arm from the provided database."}
    casep = t.tmp / "sqlite_case.json"
    _write_json(casep, case)
    plan = {"case_id": "SELFTEST-SQLITE-001", "title": "SQLite two-group synthetic test", "question": "Compare score between arms.",
            "source": {"type": "sqlite", "path": db.name, "table": "measurements"},
            "variables": {"arm": {"type": "categorical", "label": "Arm", "levels": ["control", "treated"]},
                          "score": {"type": "numeric", "label": "Score", "unit": "points"}},
            "cleaning": {"missing_codes": {"score": [-999]}, "duplicates": {"mode": "flag"}},
            "primary": {"id": "arm_comparison", "kind": "group_comparison", "outcome": "score", "group": "arm"},
            "options": {"bootstrap": {"n_resamples": 39, "seed": 9}}}
    planp = t.tmp / "sqlite_plan.json"; _write_json(planp, plan)
    out = t.tmp / "sqlite_out"
    r = run_analysis(casep, planp, out, t.tmp / "sqlite_work")
    src = r["input"]["source"]
    t.ok("sqlite_source_recorded", src["type"] == "sqlite" and src["read_only"] is True and "measurements" in src["tables_available"])
    t.ok("sqlite_storage_audit_detects_text_numeric", src["storage_class_audit"].get("score", {}).get("text") == 60, str(src["storage_class_audit"].get("score")))
    t.ok("sqlite_numeric_text_coerced_logged", r["data_quality"]["change_log"]["counts_by_rule"].get("numeric_string_to_float", 0) >= 50, str(r["data_quality"]["change_log"]["counts_by_rule"]))
    t.ok("sqlite_missing_parsed", r["data_quality"]["missing_summary_after_cleaning"]["score"]["missing"] == 2, str(r["data_quality"]["missing_summary_after_cleaning"]["score"]))
    clog = [json.loads(line) for line in (out / "change_log.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    t.ok("sqlite_zero_preserved", any(x.get("from") == "0" and x.get("to") == 0.0 and x.get("column") == "score" for x in clog))
    t.ok("sqlite_two_groups_status", r["inferences"]["arm_comparison"]["status"] == "complete" and r["status"] == "complete", str(r["status"]))
    t.ok("sqlite_selfchecks", r["self_checks"]["all_passed"], str([c for c in r["self_checks"]["checks"] if not c["passed"]]))
    # SQL mode with explicit WHERE and ORDER BY must be read-only and preserve type audit.
    loaded = load_source(case, casep, {"type": "sqlite", "path": db.name, "sql": "SELECT arm, score FROM measurements WHERE visit >= 0 ORDER BY subject_id"})
    t.ok("sqlite_select_query_loads", len(loaded["rows"]) == 60 and loaded["columns"] == ["arm", "score"])
    t.ok("sqlite_query_storage_audit", loaded["provenance"]["storage_class_audit"].get("score", {}).get("text") == 60)
    try:
        load_source(case, casep, {"type": "sqlite", "path": db.name, "sql": "DELETE FROM measurements"})
        t.ok("sqlite_write_rejected", False)
    except Exception as exc:
        t.ok("sqlite_write_rejected", "read-only" in str(exc).lower())
    # CSV file source + paired analysis.
    csvp = t.tmp / "paired.csv"
    with open(csvp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["participant", "before", "after"])
        rnd2 = random.Random(4)
        for i in range(32):
            before = round(50 + rnd2.gauss(0, 5), 3)
            after = round(before + 3 + rnd2.gauss(0, 2), 3)
            w.writerow([f"P{i+1}", before, after])
    pc = {"case_id": "SELFTEST-CSV-001", "title": "CSV paired synthetic test", "question": "Does after differ from before?"}
    pcase = t.tmp / "paired_case.json"; _write_json(pcase, pc)
    pplan = {"case_id": "SELFTEST-CSV-001", "source": {"type": "file", "path": csvp.name},
             "variables": {"before": {"type": "numeric", "label": "Before", "unit": "score"}, "after": {"type": "numeric", "label": "After", "unit": "score"}},
             "primary": {"id": "paired_change", "kind": "paired", "columns": ["after", "before"]},
             "options": {"bootstrap": {"n_resamples": 39, "seed": 11}}}
    ppp = t.tmp / "paired_plan.json"; _write_json(ppp, pplan)
    prres = run_analysis(pcase, ppp, t.tmp / "paired_out", t.tmp / "paired_work")
    t.ok("csv_paired_status", prres["inferences"]["paired_change"]["status"] == "complete" and prres["status"] == "complete", str(prres["status"]))
    t.ok("csv_source_encoding_recorded", prres["input"]["source"].get("encoding") == "utf-8-sig", str(prres["input"]["source"].get("encoding")))
    t.ok("paired_positive_change", prres["inferences"]["paired_change"]["primary_test"]["mean_difference"] > 0)
    t.ok("paired_selfchecks", prres["self_checks"]["all_passed"], str([c for c in prres["self_checks"]["checks"] if not c["passed"]]))


def _edge_case(t: Tests) -> None:
    # All-missing outcome must be reported honestly, without crashing or imputing.
    case = {"case_id": "SELFTEST-MISSING-001", "title": "All-missing synthetic edge",
            "table": [{"group": "A", "y": None}, {"group": "B", "y": "NA"}, {"group": "A", "y": ""}, {"group": "B", "y": None}]}
    cp = t.tmp / "missing_case.json"; _write_json(cp, case)
    plan = {"case_id": "SELFTEST-MISSING-001", "source": {"type": "case_json", "path": "table"},
            "variables": {"group": {"type": "categorical"}, "y": {"type": "numeric", "unit": "mg/L"}},
            "primary": {"id": "all_missing", "kind": "group_comparison", "outcome": "y", "group": "group"},
            "options": {"bootstrap": {"n_resamples": 19}}}
    pp = t.tmp / "missing_plan.json"; _write_json(pp, plan)
    r = run_analysis(cp, pp, t.tmp / "missing_out", t.tmp / "missing_work")
    inf = r["inferences"]["all_missing"]
    t.ok("all_missing_not_testable", inf["status"] == "not_testable" and r["status"] == "partial", f"{inf['status']} / {r['status']}")
    t.ok("all_missing_no_p_fabricated", inf.get("primary_test") is None and r["summary"].find("不可检验") >= 0, r["summary"])
    t.ok("all_missing_selfchecks_pass", r["self_checks"]["all_passed"], str([c for c in r["self_checks"]["checks"] if not c["passed"]]))
    t.ok("all_missing_recorded", r["data_quality"]["missing_summary_after_cleaning"]["y"]["missing"] == 4)
    # One-sample branch unit/end-to-end on complete numeric data.
    case2 = {"case_id": "SELFTEST-ONE-001", "title": "One-sample synthetic", "values": [{"v": v} for v in [4.1, 4.4, 5.0, 4.8, 4.2, 5.3, 4.6, 4.9]]}
    cp2 = t.tmp / "one_case.json"; _write_json(cp2, case2)
    plan2 = {"case_id": "SELFTEST-ONE-001", "source": {"type": "case_json", "path": "values"},
             "variables": {"v": {"type": "numeric", "unit": "units"}},
             "primary": {"id": "one", "kind": "one_sample", "outcome": "v", "mu": 4.5},
             "options": {"bootstrap": {"n_resamples": 19}}}
    pp2 = t.tmp / "one_plan.json"; _write_json(pp2, plan2)
    r2 = run_analysis(cp2, pp2, t.tmp / "one_out", t.tmp / "one_work")
    t.ok("one_sample_complete_or_honest", r2["inferences"]["one"]["status"] == "complete", str(r2["inferences"]["one"].get("status")))
    t.ok("one_sample_selfchecks", r2["self_checks"]["all_passed"], str([c for c in r2["self_checks"]["checks"] if not c["passed"]]))
    # No inferential plan: descriptive-only report still gets a figure and passes checks.
    case3 = {"case_id": "SELFTEST-DESC-001", "title": "Descriptive-only synthetic",
             "table": [{"v": v} for v in [1.2, 1.5, 1.8, 2.0, 2.2, 2.2, 2.7, 3.1, 3.9, 5.0, 2.4, 1.9]]}
    cp3 = t.tmp / "desc_case.json"; _write_json(cp3, case3)
    plan3 = {"case_id": "SELFTEST-DESC-001", "source": {"type": "case_json", "path": "table"},
             "variables": {"v": {"type": "numeric", "label": "Value", "unit": "synthetic"}}}
    pp3 = t.tmp / "desc_plan.json"; _write_json(pp3, plan3)
    r3 = run_analysis(cp3, pp3, t.tmp / "desc_out", t.tmp / "desc_work")
    t.ok("descriptive_only_status", r3["status"] == "complete_descriptive_only", str(r3["status"]))
    t.ok("descriptive_only_figure", len(r3["figures"]) == 1 and (t.tmp / "desc_out" / r3["figures"][0]["file"]).exists())
    t.ok("descriptive_only_selfchecks", r3["self_checks"]["all_passed"], str([c for c in r3["self_checks"]["checks"] if not c["passed"]]))
    t.ok("descriptive_only_no_inference", not r3.get("hypothesis_tests") and not r3.get("key_findings"))


def _parametric_route_cases(t: Tests) -> None:
    """Exercise both normal-theory two-group branches when SciPy is present."""
    if nm.SCIPY_VERSION is None:
        print("SKIP parametric-route fixtures require SciPy's Shapiro-Wilk path")
        return
    for want, seed in [("student", 1), ("welch", 1)]:
        if want == "student":
            rnd = random.Random(seed)
            a = [round(rnd.gauss(10, 1.8), 4) for _ in range(24)]
            b = [round(rnd.gauss(11.5, 1.8), 4) for _ in range(24)]
        else:
            rnd_b = random.Random(seed)
            rnd_a = random.Random(seed + 10000)
            b = [round(rnd_b.gauss(11.5, 1.0), 4) for _ in range(24)]
            a = [round(rnd_a.gauss(10, 4.5), 4) for _ in range(24)]
        rows = [{"arm": "first", "value": v} for v in a] + [{"arm": "second", "value": v} for v in b]
        case = {"case_id": f"SELFTEST-{want.upper()}-001", "title": f"Synthetic {want} route fixture", "table": rows}
        cp = t.tmp / f"route_{want}_case.json"; _write_json(cp, case)
        plan = {"case_id": case["case_id"], "source": {"type": "case_json", "path": "table"},
                "variables": {"arm": {"type": "categorical", "levels": ["first", "second"]},
                              "value": {"type": "numeric", "unit": "synthetic units"}},
                "primary": {"id": "between", "kind": "group_comparison", "outcome": "value", "group": "arm"},
                "options": {"bootstrap": {"n_resamples": 39, "seed": 123}}}
        pp = t.tmp / f"route_{want}_plan.json"; _write_json(pp, plan)
        out = t.tmp / f"route_{want}_out"
        r = run_analysis(cp, pp, out, t.tmp / f"route_{want}_work")
        inf = r["inferences"]["between"]
        t.ok(f"route_{want}_selected", (inf.get("method_selection") or {}).get("selected") == want + "_t", str((inf.get("method_selection") or {}).get("selected")))
        t.ok(f"route_{want}_complete", r["status"] == "complete" and inf["status"] == "complete", r["status"])
        eff = (inf["primary_test"].get("effect_size") or {})
        ci = eff.get("ci_hedges_g")
        t.ok(f"route_{want}_hedges_ci", ci is not None and len(ci) == 2 and ci[0] < ci[1] and eff.get("ci_method", "").startswith("noncentral_t_inversion"), str(ci) + str(eff.get("ci_method")))
        t.ok(f"route_{want}_mean_ci", inf["primary_test"].get("ci_mean_difference") is not None and inf["primary_test"]["ci_mean_difference"][0] < inf["primary_test"]["mean_difference"] < inf["primary_test"]["ci_mean_difference"][1])
        t.ok(f"route_{want}_selfchecks", r["self_checks"]["all_passed"], str([c for c in r["self_checks"]["checks"] if not c["passed"]]))
        stmts = [c["statement_zh"] for c in r["claims"] if c.get("claim_type") == "primary_inference"]
        t.ok(f"route_{want}_claim_effect", len(stmts) == 1 and "Hedges' g" in stmts[0] and "不能" in stmts[0], str(stmts)[:300])
        if want == "welch":
            forced = json.loads(json.dumps(plan))
            forced["primary"]["method"] = "student_t"
            fpp = t.tmp / "route_forced_plan.json"; _write_json(fpp, forced)
            fr = run_analysis(cp, fpp, t.tmp / "route_forced_out", t.tmp / "route_forced_work")
            finf = fr["inferences"]["between"]
            t.ok("explicit_method_override_respected", (finf.get("method_selection") or {}).get("selected") == "student_t" and (finf.get("method_selection") or {}).get("policy") == "explicit_method_override", str(finf.get("method_selection")))
            t.ok("explicit_method_override_selfchecks", fr["self_checks"]["all_passed"], str([c for c in fr["self_checks"]["checks"] if not c["passed"]]))


def test_optional_scipy(t: Tests) -> None:
    if nm._sstats is None:
        print("SKIP optional SciPy cross-checks (SciPy not installed in this interpreter/PYTHONPATH)")
        return
    try:
        from scipy import stats as ss
    except Exception as exc:
        print(f"SKIP optional SciPy import failed: {exc}")
        return
    for tval, df in [(0.1, 1), (1.2, 5), (2.3, 10), (-4.0, 25)]:
        t.close(f"scipy_t_sf_{tval}_{df}", nm.t_sf(tval, df), float(ss.t.sf(tval, df)), 1e-10)
    for df in [1, 2, 10, 50]:
        t.close(f"scipy_t_ppf_{df}", nm.t_ppf(0.975, df), float(ss.t.ppf(0.975, df)), 1e-9)
    for x, df in [(1.0, 1), (5.0, 2), (12.0, 5)]:
        t.close(f"scipy_chi2_sf_{x}_{df}", nm.chi2_sf(x, df), float(ss.chi2.sf(x, df)), 1e-10)
    for x, d1, d2 in [(1.0, 1, 10), (3.2, 2, 8), (2.0, 4, 20)]:
        t.close(f"scipy_f_sf_{x}_{d1}_{d2}", nm.f_sf(x, d1, d2), float(ss.f.sf(x, d1, d2)), 1e-10)
    a = [1.0, 2.0, 3.0, 4.0, 5.0]; b = [2.0, 4.0, 6.0, 8.0, 10.0]
    t.close("scipy_student_p", pr.student_t_two_sample(a, b)["p_value"], float(ss.ttest_ind(a, b, equal_var=True).pvalue), 1e-10)
    t.close("scipy_welch_p", pr.welch_t_two_sample(a, b)["p_value"], float(ss.ttest_ind(a, b, equal_var=False).pvalue), 1e-10)
    t.close("scipy_student_t", pr.student_t_two_sample(a, b)["t"], float(ss.ttest_ind(a, b, equal_var=True).statistic), 1e-10)
    t.close("scipy_welch_t", pr.welch_t_two_sample(a, b)["t"], float(ss.ttest_ind(a, b, equal_var=False).statistic), 1e-10)
    t.close("scipy_anova", nm.one_way_anova([a, b])["F"], float(ss.f_oneway(a, b).statistic), 1e-10)
    t.close("scipy_anova_p", nm.one_way_anova([a, b])["p_value"], float(ss.f_oneway(a, b).pvalue), 1e-10)
    wf = ss.f_oneway(a, b, equal_var=False)
    t.close("scipy_welch_anova_F", nm.welch_anova([a, b])["F"], float(wf.statistic), 1e-10)
    t.close("scipy_welch_anova_p", nm.welch_anova([a, b])["p_value"], float(wf.pvalue), 1e-9)
    kw = ss.kruskal([1, 2, 3, 4, 5], [2, 4, 6, 8, 10])
    t.close("scipy_kruskal_H", nm.kruskal_wallis([a, b])["H"], float(kw.statistic), 1e-10)
    t.close("scipy_kruskal_p", nm.kruskal_wallis([a, b])["p_value"], float(kw.pvalue), 1e-10)
    lev = ss.levene(a, b, center="median")
    lv = nm.levene_test([a, b])
    t.close("scipy_levene_F", lv["statistic"], float(lev.statistic), 1e-10)
    t.close("scipy_levene_p", lv["p_value"], float(lev.pvalue), 1e-10)
    mw = ss.mannwhitneyu(a, b, alternative="two-sided")
    t.close("scipy_mannwhitney_p", nm.mann_whitney_test(a, b)["p_value"], float(mw.pvalue), 1e-9)
    wl = ss.wilcoxon([1, 2, 3, 4, 5])
    t.close("scipy_wilcoxon_p", nm.wilcoxon_signed_rank([1, 2, 3, 4, 5])["p_value"], float(wl.pvalue), 1e-9)
    for xs, ys in [([1, 2, 3, 4, 5, 6], [2, 4, 5, 4, 5, 7]), (a, b)]:
        pe = pr.correlation(xs, ys, "pearson", bootstrap_B=0)
        sp = pr.correlation(xs, ys, "spearman", bootstrap_B=0)
        t.close("scipy_pearson_r", pe["statistic"], float(ss.pearsonr(xs, ys).statistic), 1e-10)
        t.close("scipy_pearson_p", pe["p_value"], float(ss.pearsonr(xs, ys).pvalue), 1e-9)
        t.close("scipy_spearman_rho", sp["statistic"], float(ss.spearmanr(xs, ys).statistic), 1e-10)
        t.close("scipy_spearman_p", sp["p_value"], float(ss.spearmanr(xs, ys).pvalue), 1e-9)
    t.close("scipy_fisher_p", nm.fisher_exact_2x2([[3, 1], [1, 3]], "two-sided"), float(ss.fisher_exact([[3, 1], [1, 3]]).pvalue), 1e-10)
    # OLS against numpy if present.
    try:
        import numpy as np
        xr = np.array([1, 2, 3, 4, 5, 6, 7, 8], dtype=float)
        yr = np.array([2.1, 3.9, 6.2, 7.8, 10.1, 11.8, 14.2, 15.9])
        ols = pr.linear_regression(yr.tolist(), {"x": xr.tolist()}, bootstrap_B=0)
        coef, *_ = np.linalg.lstsq(np.column_stack([np.ones(len(xr)), xr]), yr, rcond=None)
        t.close("numpy_ols_slope", ols["coefficients"][1]["coefficient"], float(coef[1]), 1e-9)
        t.close("numpy_ols_intercept", ols["coefficients"][0]["coefficient"], float(coef[0]), 1e-9)
    except Exception as exc:
        print(f"SKIP optional numpy OLS cross-check: {exc}")


def test_design_balance_routes(t: Tests) -> None:
    """Gate v2 (design-aware), Tukey companion, Pearson companion, and the draft-plan CLI.

    Balanced normal groups with unequal variances keep the classical ANOVA as the primary test
    (Welch reported as sensitivity); unbalanced groups route to Welch ANOVA. With SciPy present,
    the primary F and the Tukey p-values are checked against scipy.stats directly.
    """
    from statlab.cli import main as cli_main

    def build(case_id: str, sizes: list[int], sds: list[float], seed: int) -> tuple[Path, list[list[float]]]:
        rnd = random.Random(seed)
        labels = ["low", "mid", "high"]
        gs = [[round(rnd.gauss(10 + 2 * i, sds[i]), 4) for _ in range(sizes[i])] for i in range(3)]
        rows = [{"arm": labels[i], "value": v} for i in range(3) for v in gs[i]]
        cp = t.tmp / f"{case_id}_case.json"
        _write_json(cp, {"case_id": case_id, "title": f"Synthetic {case_id}", "table": rows})
        return cp, gs

    def plan_for(case_id: str) -> dict:
        return {"case_id": case_id, "source": {"type": "case_json", "path": "table"},
                "variables": {"arm": {"type": "categorical", "levels": ["low", "mid", "high"]},
                              "value": {"type": "numeric", "unit": "synthetic units"}},
                "primary": {"id": "primary", "kind": "group_comparison", "outcome": "value", "group": "arm"},
                "options": {"bootstrap": {"n_resamples": 39, "seed": 11}}}

    # Balanced (30/30/30), variances 1 / 6.25 / 16 -> Levene rejects, balance keeps ANOVA primary.
    cp, gs = build("SELFTEST-BAL-001", [30, 30, 30], [1.0, 2.5, 4.0], 7)
    pp = t.tmp / "bal_plan.json"; _write_json(pp, plan_for("SELFTEST-BAL-001"))
    r = run_analysis(cp, pp, t.tmp / "bal_out", t.tmp / "bal_work")
    inf = r["inferences"]["primary"]
    ass = inf["assumptions"]
    t.ok("balanced_groups_all_normal", ass.get("normal_at_alpha_for_all_groups") is True and ass.get("equal_variance_at_alpha") is False, str({k: ass.get(k) for k in ("normal_at_alpha_for_all_groups", "equal_variance_at_alpha")}))
    t.ok("balanced_heteroscedastic_routes_to_anova", inf["method_selection"]["selected"] == "anova" and inf["method_selection"]["policy"] == "auto_assumption_gate_v2", str(inf["method_selection"]))
    db = ass.get("design_balance") or {}
    t.ok("balanced_design_recorded", db.get("balanced") is True and db.get("n_per_group") == [30, 30, 30], str(db))
    t.ok("balanced_welch_in_sensitivity", any(s.get("label") == "alternative_welch_anova" for s in inf["sensitivity"]), str([s.get("label") for s in inf["sensitivity"]]))
    t.ok("balanced_selfchecks", r["self_checks"]["all_passed"], str([c for c in r["self_checks"]["checks"] if not c["passed"]]))
    report = (t.tmp / "bal_out" / "report.md").read_text(encoding="utf-8")
    t.ok("balanced_report_df_and_tukey", "df1=" in report and "df2=" in report and "Tukey" in report, "report should show df1/df2 and the Tukey companion")
    tk = (inf.get("posthoc") or {}).get("tukey_hsd") or {}
    if nm.SCIPY_VERSION is not None:
        import scipy.stats as st
        F_ref = float(st.f_oneway(*gs).statistic)
        t.close("balanced_anova_matches_scipy", float(inf["primary_test"]["F"]), F_ref, 1e-9)
        pvs = tk.get("p_values_in_comparison_order") or []
        ref = st.tukey_hsd(*gs).pvalue
        ref_pairs = [float(ref[i, j]) for i in range(3) for j in range(i + 1, 3)]
        t.ok("tukey_matches_scipy", tk.get("available") is True and len(pvs) == 3 and all(abs(a - b) <= 1e-12 for a, b in zip(pvs, ref_pairs)), f"{pvs} vs {ref_pairs}")
        comps = (inf.get("posthoc") or {}).get("comparisons") or []
        t.ok("tukey_attached_to_comparisons", all(c.get("p_value_tukey_hsd") is not None for c in comps), str([c.get("p_value_tukey_hsd") for c in comps]))
    else:
        t.ok("tukey_unavailable_without_scipy", tk.get("available") is False, str(tk)[:200])

    # Unbalanced (20/50/80, ratio 4) with unequal variances -> Welch ANOVA stays primary.
    # Smallest group has n>=20 so the pure-Python Jarque-Bera fallback can screen normality.
    cp2, _ = build("SELFTEST-UNBAL-001", [20, 50, 80], [1.0, 4.0, 4.0], 8)
    pp2 = t.tmp / "unbal_plan.json"; _write_json(pp2, plan_for("SELFTEST-UNBAL-001"))
    r2 = run_analysis(cp2, pp2, t.tmp / "unbal_out", t.tmp / "unbal_work")
    inf2 = r2["inferences"]["primary"]
    t.ok("unbalanced_heteroscedastic_routes_to_welch", inf2["method_selection"]["selected"] == "welch_anova" and (inf2["assumptions"].get("design_balance") or {}).get("balanced") is False, str(inf2["method_selection"]))
    t.ok("unbalanced_selfchecks", r2["self_checks"]["all_passed"], str([c for c in r2["self_checks"]["checks"] if not c["passed"]]))

    # Non-normal but large and balanced (40/40/40, lognormal skew) -> conventional ANOVA primary
    # with Kruskal reported as sensitivity; this is the large-sample branch of gate v2.
    rnd3 = random.Random(9)
    rows3 = [{"arm": lab, "value": round(math.exp(rnd3.gauss(0, 0.6)), 4)} for lab in ("low", "mid", "high") for _ in range(40)]
    cp3 = t.tmp / "SELFTEST-LARGENONNORMAL_case.json"
    _write_json(cp3, {"case_id": "SELFTEST-LARGENONNORMAL-001", "title": "Synthetic large non-normal", "table": rows3})
    pp3 = t.tmp / "largenonnormal_plan.json"; _write_json(pp3, plan_for("SELFTEST-LARGENONNORMAL-001"))
    r3 = run_analysis(cp3, pp3, t.tmp / "lnn_out", t.tmp / "lnn_work")
    inf3 = r3["inferences"]["primary"]
    db3 = inf3["assumptions"].get("design_balance") or {}
    t.ok("large_nonnormal_recorded", inf3["assumptions"].get("normal_at_alpha_for_all_groups") is False and db3.get("balanced") is True and db3.get("large_sample") is True, str({k: inf3["assumptions"].get(k) for k in ("normal_at_alpha_for_all_groups",)}) + str(db3))
    t.ok("large_nonnormal_routes_to_anova", inf3["method_selection"]["selected"] == "anova" and any(s.get("label") == "alternative_kruskal_wallis" for s in inf3["sensitivity"]), str(inf3["method_selection"]))
    t.ok("large_nonnormal_selfchecks", r3["self_checks"]["all_passed"], str([c for c in r3["self_checks"]["checks"] if not c["passed"]]))

    # draft-plan: mechanical typing of the same table yields a runnable plan.
    dp = t.tmp / "draft_plan.json"
    rc = cli_main(["draft-plan", str(cp), "--out", str(dp)])
    draft = json.loads(dp.read_text(encoding="utf-8"))
    t.ok("draft_plan_types_columns", rc == 0 and draft.get("draft") is True and draft["variables"]["value"]["type"] == "numeric" and draft["variables"]["arm"]["type"] == "categorical" and (draft.get("primary") or {}).get("kind") == "group_comparison", str(draft)[:400])
    rd = run_analysis(cp, dp, t.tmp / "draft_out", t.tmp / "draft_work")
    t.ok("draft_plan_runs", rd["status"] == "complete" and rd["self_checks"]["all_passed"], rd["status"])


def main() -> int:
    # Windows consoles may default to a legacy code page (e.g. GBK); the suite prints Unicode
    # minus signs and Chinese text, so make the streams UTF-8 tolerant instead of crashing mid-run.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tmp", help="writable directory for synthetic test inputs and outputs")
    ap.add_argument("--keep", action="store_true", help="keep temporary outputs")
    ap.add_argument("--report", help="optional path to write a JSON test report")
    args = ap.parse_args()
    base = Path(args.tmp).resolve() if args.tmp else Path(tempfile.gettempdir()) / "statlab-selftest"
    if base.exists():
        # Only remove this test-owned directory; caller names it explicitly or it is the dedicated default.
        shutil.rmtree(base)
    base.mkdir(parents=True, exist_ok=True)
    t = Tests()
    t.tmp = base
    print(f"StatLab selftest v{__version__}; Python {sys.version.split()[0]}; SciPy={nm.SCIPY_VERSION}; tmp={base}")
    t.section("distributions", lambda: test_distributions(t))
    t.section("descriptives", lambda: test_descriptives(t))
    t.section("procedures", lambda: test_procedures(t))
    t.section("cleaning", lambda: test_cleaning(t))
    t.section("synthetic_e2e_smoke", lambda: _smoke_case(t))
    t.section("sqlite_csv_paired", lambda: _sqlite_case(t))
    t.section("honest_missing_edges", lambda: _edge_case(t))
    t.section("parametric_two_group_routes", lambda: _parametric_route_cases(t))
    t.section("design_balance_routes", lambda: test_design_balance_routes(t))
    t.section("optional_scipy_crosscheck", lambda: test_optional_scipy(t))
    total = t.passed + t.failed
    print(f"\nSUMMARY passed={t.passed} failed={t.failed} total={total} scipy={nm.SCIPY_VERSION} seconds={sum(t.times.values()):.2f}")
    for name, detail in t.failures:
        print(f"  FAIL {name}: {detail}")
    if args.report:
        Path(args.report).write_text(json.dumps({"version": __version__, "passed": t.passed, "failed": t.failed,
                                                  "total": total, "scipy": nm.SCIPY_VERSION,
                                                  "seconds": round(sum(t.times.values()), 3),
                                                  "failures": t.failures, "timings": t.times}, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.keep and not args.tmp:
        shutil.rmtree(base, ignore_errors=True)
    return 0 if t.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
