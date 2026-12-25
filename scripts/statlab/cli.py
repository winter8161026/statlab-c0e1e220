"""Command line interface for StatLab."""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

from . import __version__
from .cleaning import parse_numeric
from .engine import PlanError, run_analysis
from .sources import SourceError, inspect_case, load_source, read_json, sanitize_json


def cmd_draft_plan(args: argparse.Namespace) -> int:
    """Mechanically draft an analysis plan from the real case so the agent edits instead of typing.

    The draft never decides the research question: it types columns (numeric / categorical),
    proposes at most one obvious primary comparison, and marks itself as a draft. Units are left
    null because they must come from the task or data dictionary, never from guesses.
    """
    case = read_json(args.case)
    if not isinstance(case, dict):
        print(json.dumps({"status": "error", "error": "case.json must be an object"}, ensure_ascii=False))
        return 2
    info = inspect_case(args.case)
    tables = info.get("candidate_tables") or []
    path = args.table
    if path is None:
        inline = [t for t in tables if t.get("columns_profile")]
        if not inline:
            print(json.dumps({"status": "error", "error": "no inline candidate table with a column profile; pass --table (case_json pointer) or write the plan manually",
                              "candidate_tables": [t.get("path") for t in tables]}, ensure_ascii=False))
            return 2
        path = inline[0].get("path")
    try:
        loaded = load_source(case, args.case, {"type": "case_json", "path": path})
    except (SourceError, KeyError, ValueError) as exc:
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False))
        return 2
    cols, rows = loaded["columns"], loaded["rows"]
    variables: dict[str, Any] = {}
    numeric: list[str] = []
    categorical: list[str] = []
    ignored: list[str] = []
    for c in cols:
        vals = [r.get(c) for r in rows if r.get(c) not in (None, "")]
        if not vals:
            ignored.append(c)
            continue
        numeric_ok = 0
        sample = vals[:2000]
        for v in sample:
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                numeric_ok += 1
            elif isinstance(v, str) and parse_numeric(v)[0] is not None:
                numeric_ok += 1
        frac = numeric_ok / max(1, len(sample))
        uniques = sorted({str(v) for v in vals})
        if frac >= 0.8 and len(uniques) > 2:
            variables[c] = {"type": "numeric", "label": c, "unit": None}
            numeric.append(c)
        elif len(uniques) <= 20:
            variables[c] = {"type": "categorical", "label": c, "levels": uniques}
            categorical.append(c)
        else:
            ignored.append(c)
    plan: dict[str, Any] = {
        "schema_version": "statlab-plan/1",
        "case_id": case.get("case_id") or "<copy case_id from case.json>",
        "title": case.get("title") or case.get("name") or "Draft plan (confirm before running)",
        "question": case.get("question") or case.get("task") or case.get("instruction") or "<state the statistical question from task.md>",
        "draft": True,
        "draft_note": ("Generated mechanically by `statlab draft-plan`. Before `run`: confirm case_id and question; set variable labels, "
                       "units (null = not provided; never guess) and level order from task.md/data dictionary; confirm or replace the proposed primary analysis; "
                       "add secondary analyses, missing codes and duplicate rules only when the task or dictionary supports them."),
        "source": {"type": "case_json", "path": path},
        "variables": variables,
        "primary": None,
        "secondary": [],
        "cleaning": {"duplicates": {"mode": "flag"}},
        "options": {"alpha": 0.05, "confidence_level": 0.95, "multiple_comparison": "holm",
                    "bootstrap": {"enabled": True, "n_resamples": 999, "seed": 20261219}},
    }
    group = next((c for c in categorical if 2 <= len(variables[c]["levels"]) <= 12), None)
    if numeric and group:
        plan["primary"] = {"id": "primary", "kind": "group_comparison", "outcome": numeric[0], "group": group}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "draft", "plan": str(out.resolve()), "source": plan["source"], "numeric_columns": numeric,
                      "categorical_columns": categorical, "ignored_columns": ignored,
                      "proposed_primary": plan.get("primary"), "note": plan["draft_note"]}, ensure_ascii=False, indent=2))
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    info = inspect_case(args.case)
    text = json.dumps(sanitize_json(info), ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        compact = {"status": "ok", "inspection": str(out.resolve()),
                   "top_level_keys": info.get("top_level_keys"),
                   "candidate_tables": [{"path": t.get("path"), "shape": t.get("shape") or [t.get("n_rows"), t.get("n_cols")],
                                         "columns": [x.get("name") for x in t.get("columns_profile", [])] or t.get("columns")}
                                        for t in info.get("candidate_tables", [])],
                   "candidate_files": [f.get("path") for f in info.get("candidate_files", [])],
                   "notes": info.get("notes", [])}
        print(json.dumps(compact, ensure_ascii=False, indent=2))
    else:
        print(text)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    try:
        result = run_analysis(args.case, args.plan, args.out, args.work)
    except (PlanError, SourceError, KeyError, ValueError) as exc:
        if os.environ.get("STATLAB_DEBUG"):
            traceback.print_exc()
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    out = Path(args.out).resolve()
    receipt = {"status": result.get("status"), "case_id": result.get("case_id"),
               "result": str(out / "result.json"), "report": str(out / "report.md"),
               "claims": len(result.get("claims") or []), "figures": len(result.get("figures") or []),
               "self_checks": result.get("self_checks", {}).get("passed_count", 0),
               "self_check_total": result.get("self_checks", {}).get("total", 0),
               "warnings": result.get("warnings") or []}
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"complete", "complete_descriptive_only"} else 3


def cmd_check(args: argparse.Namespace) -> int:
    p = Path(args.result)
    try:
        res = read_json(p)
    except Exception as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    checks = (res.get("self_checks") or {})
    status = res.get("status")
    valid = bool(checks.get("all_passed") and status in {"complete", "complete_descriptive_only", "partial"})
    # Lightweight re-validation of JSON pointers even for files moved to a new root.
    from .reporting import _resolve_pointer
    unresolved = []
    for c in res.get("claims") or []:
        for ptr in c.get("evidence_pointers") or []:
            ok, _ = _resolve_pointer(res, ptr)
            if not ok:
                unresolved.append(f"{c.get('claim_id')}:{ptr}")
    print(json.dumps({"valid": valid, "complete": status in {"complete", "complete_descriptive_only"},
                       "status": status, "self_checks": checks,
                       "unresolved_evidence_pointers": unresolved[:20]}, ensure_ascii=False, indent=2))
    return 0 if valid and not unresolved else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="statlab", description="StatLab: transparent assumption-gated statistical analysis with a claim ledger")
    parser.add_argument("--version", action="version", version=f"StatLab {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("inspect", help="Summarize case.json and locate candidate data tables without guessing an analysis")
    p.add_argument("case")
    p.add_argument("--out", help="write full inspection JSON here and print only a concise receipt")
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("run", help="Run a declarative analysis plan and write auditable outputs")
    p.add_argument("case")
    p.add_argument("--plan", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--work", default=None)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("check", help="Re-validate result.json self-checks and claim evidence pointers")
    p.add_argument("result")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("draft-plan", help="Mechanically draft analysis_plan.json from the real case (types columns, proposes a primary); the agent must review and edit it before run")
    p.add_argument("case")
    p.add_argument("--out", required=True, help="where to write the draft plan JSON")
    p.add_argument("--table", default=None, help="case_json pointer to use instead of the first inline candidate table")
    p.set_defaults(func=cmd_draft_plan)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
