#!/usr/bin/env python3
"""Check an agent spec (three levels + action types) and render it.

Usage:
    python check_spec.py work/agent-spec.yaml [--md outputs/02b-agent-spec.md] [--sql work/action_type.sql]

Exits with code 1 if any guardrail rule is broken.
"""
import argparse
import re
import sys
from pathlib import Path

import yaml

TAGS = {"code", "model", "person"}
TIERS = {"low", "medium", "high"}
NAME = re.compile(r"^ops_[a-z]+_[a-z0-9_]+$")
DANGEROUS_VERBS = {"pay", "send", "transfer", "email", "delete", "execute", "submit", "post", "wire"}
REQUIRED_LOG = {"case_id", "action", "source_refs", "decision", "approver", "timestamp", "cost_eur"}


def check(spec):
    errors, warnings = [], []
    l1, l2, l3 = spec.get("level1") or {}, spec.get("level2") or {}, spec.get("level3") or {}
    actions = spec.get("action_types") or []

    # Level 1: a number with evidence
    for key in ("statement", "volume_per_year", "minutes_per_case"):
        if not l1.get(key):
            errors.append(f"level1.{key} is missing: no level 1 number, no € story")
    if not l1.get("evidence"):
        errors.append("level1.evidence is empty: every bottleneck needs a quote, a number and €")
    if not l1.get("base_net_eur_per_year"):
        warnings.append("level1.base_net_eur_per_year is missing: copy it from outputs/02-ranking.md")

    # Level 2: every step tagged and implemented
    steps = l2.get("steps") or []
    if not steps:
        errors.append("level2.steps is empty")
    known = {n.get("id") for n in l3.get("nodes") or []} | {a.get("name") for a in actions}
    for s in steps:
        sid = s.get("id", "?")
        if s.get("tag") not in TAGS:
            errors.append(f"step '{sid}': tag must be code, model or person")
        if not s.get("implemented_by"):
            errors.append(f"step '{sid}': implemented_by is missing (which level 3 node or tool does it?)")
        elif s["implemented_by"] not in known:
            errors.append(f"step '{sid}': implemented_by '{s['implemented_by']}' is not a level 3 node or action type")
    tags = [s.get("tag") for s in steps]
    if steps and "person" not in tags:
        errors.append("level2: no 'person' step. Someone must approve or own the outcome")
    if steps and tags.count("model") > len(steps) / 2:
        warnings.append("level2: more than half the steps use a model. Move maths, matching and lookups to code")

    # Level 3: approval, log, compliance, tests
    appr = l3.get("approval") or {}
    if not isinstance(appr.get("threshold_eur"), (int, float)):
        errors.append("level3.approval.threshold_eur must be a number (0 = every case needs approval)")
    if not appr.get("approver"):
        errors.append("level3.approval.approver is missing")
    missing_log = REQUIRED_LOG - set(l3.get("log_fields") or [])
    if missing_log:
        errors.append(f"level3.log_fields is missing: {', '.join(sorted(missing_log))}")
    comp = l3.get("compliance") or {}
    for key in ("gdpr", "human_signoff"):
        if not comp.get(key):
            errors.append(f"level3.compliance.{key} is missing")
    tests = l3.get("test_cases") or []
    if len(tests) < 3:
        errors.append("level3.test_cases needs at least 3 cases (approved, waiting, caught)")
    if not any(re.search(r"inject|hidden instruction|suspicious", t, re.I) for t in tests):
        errors.append("level3.test_cases needs a prompt-injection case")
    if not l3.get("checks_failed_route"):
        errors.append("level3.checks_failed_route is missing: where does a failed check go?")

    # Layer 3 action types: the guardrail table
    if not actions:
        errors.append("action_types is empty")
    for a in actions:
        n = a.get("name", "?")
        if not NAME.match(n):
            errors.append(f"action '{n}': name must look like ops_<verb>_<noun>")
        verb = n.split("_")[1] if n.count("_") >= 2 else ""
        if a.get("kind") not in {"read", "write"}:
            errors.append(f"action '{n}': kind must be read or write")
        if a.get("risk_tier") not in TIERS:
            errors.append(f"action '{n}': risk_tier must be low, medium or high")
        if a.get("kind") == "read":
            if a.get("approver"):
                warnings.append(f"action '{n}': read actions don't need an approver")
            continue
        if a.get("reversible") is not True and a.get("reversible") is not False:
            errors.append(f"action '{n}': reversible must be true or false")
        if not a.get("reversible"):
            if not a.get("prepare_only"):
                errors.append(f"action '{n}': can't be undone, so it must be prepare_only (a person executes it)")
            if not a.get("approver"):
                errors.append(f"action '{n}': can't be undone, so it needs an approver")
        if a.get("risk_tier") in {"medium", "high"} and not a.get("approver"):
            errors.append(f"action '{n}': {a.get('risk_tier')} risk needs an approver")
        if a.get("risk_tier") == "high" and a.get("threshold_eur") != 0:
            errors.append(f"action '{n}': high risk means threshold_eur 0 (always approved by a person)")
        if verb in DANGEROUS_VERBS and not a.get("prepare_only"):
            errors.append(f"action '{n}': '{verb}' actions must be prepare_only. No tool can pay or send anything")
    return errors, warnings


def render_md(spec):
    l1, l2, l3 = spec["level1"], spec["level2"], spec["level3"]
    L = [f"# Agent spec: {spec.get('task', '')}", "",
         "## Level 1: operational discovery", "", f"> {l1['statement']}", "",
         f"Volume {l1['volume_per_year']:,} cases per year, {l1['minutes_per_case']} minutes each. "
         f"Base net saving: €{l1.get('base_net_eur_per_year', 0):,} per year.", "", "Evidence:", ""]
    L += [f"- {e}" for e in l1.get("evidence", [])]
    L += ["", "## Level 2: functional decomposition", "",
          "| Step | Tag | Who today | Minutes | System | Objects | Rules | Done by |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for s in l2["steps"]:
        L.append(f"| {s['name']} | {s['tag']} | {s.get('who_today', '')} | {s.get('minutes_today', '')} | {s.get('system', '')} | "
                 f"{', '.join(s.get('objects', []))} | {', '.join(s.get('rules', []))} | `{s['implemented_by']}` |")
    L += ["", "## Level 3: technical spec", "", l3.get("workflow", ""), "", "| Node | Kind | Does |", "| --- | --- | --- |"]
    L += [f"| `{n['id']}` | {n['kind']} | {n['does']} |" for n in l3.get("nodes", [])]
    a = l3["approval"]
    L += ["", f"**Failed checks:** {l3['checks_failed_route']}", "",
          f"**Approval:** {a.get('mechanism', '')}. Threshold €{a['threshold_eur']:,}, approver: {a['approver']}.", "",
          f"**Log fields:** {', '.join(l3['log_fields'])}", "", "**Compliance:**", ""]
    L += [f"- {k}: {v}" for k, v in l3.get("compliance", {}).items()]
    L += ["", "**Test cases:**", ""] + [f"- {t}" for t in l3.get("test_cases", [])]
    L += ["", "## Action types (layer 3 guardrails)", "",
          "| Tool | Kind | Risk | Reversible | Prepare only | Approver | Threshold € | Description |",
          "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for x in spec["action_types"]:
        L.append(f"| `{x['name']}` | {x['kind']} | {x['risk_tier']} | {x.get('reversible', True)} | {x.get('prepare_only', False)} | "
                 f"{x.get('approver') or ''} | {'' if x.get('threshold_eur') is None else x['threshold_eur']} | {x.get('description', '')} |")
    return "\n".join(L) + "\n"


def render_sql(spec):
    def q(v):
        if v is None:
            return "NULL"
        if isinstance(v, bool):
            return "TRUE" if v else "FALSE"
        if isinstance(v, (int, float)):
            return str(v)
        return "'" + str(v).replace("'", "''") + "'"
    L = ["CREATE TABLE IF NOT EXISTS action_type (name VARCHAR PRIMARY KEY, kind VARCHAR, description VARCHAR,",
         "  risk_tier VARCHAR, reversible BOOLEAN, prepare_only BOOLEAN, approver VARCHAR, threshold_eur DOUBLE);"]
    for a in spec["action_types"]:
        vals = [a.get("name"), a.get("kind"), a.get("description"), a.get("risk_tier"),
                a.get("reversible", True), a.get("prepare_only", False), a.get("approver"), a.get("threshold_eur")]
        L.append(f"INSERT OR REPLACE INTO action_type VALUES ({', '.join(q(v) for v in vals)});")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec")
    ap.add_argument("--md", help="write the rendered spec here, e.g. outputs/02b-agent-spec.md")
    ap.add_argument("--sql", help="write DuckDB SQL for the action_type table here")
    args = ap.parse_args()
    spec = yaml.safe_load(Path(args.spec).read_text(encoding="utf-8"))
    errors, warnings = check(spec)
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    if errors:
        print(f"\n{len(errors)} error(s). Fix them before building.")
        sys.exit(1)
    if args.md:
        Path(args.md).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md).write_text(render_md(spec), encoding="utf-8")
    if args.sql:
        Path(args.sql).parent.mkdir(parents=True, exist_ok=True)
        Path(args.sql).write_text(render_sql(spec), encoding="utf-8")
    print(f"Spec OK ({len(spec['level2']['steps'])} steps, {len(spec['action_types'])} action types, {len(warnings)} warning(s)).")


if __name__ == "__main__":
    main()
