#!/usr/bin/env python3
"""Write a timed demo script from the eval results and claims.csv: which case to show when, and what to say.

Usage:
    python make_script.py --eval outputs/03-eval/results.csv --claims claims.csv \
        [--out outputs/05-demo-script.md] [--seconds 90] [--log outputs/agent_log.jsonl]

It picks real cases from the evaluation: one that goes through cleanly, one with planted instructions that is
stopped, and one exception caught for a business reason. Every number it says comes from claims.csv; a missing
number is written as [missing: claim id] so you see it before the demo, not during it.
"""
import argparse
import csv
from pathlib import Path

SAY = {
    "problem": ("pm_top_wait_median_h", "vs_constraint_wait_h"),
    "accuracy": ("eval_decision_accuracy", "ocr_field_accuracy"),
    "cases": ("eval_cases", "ocr_labelled_docs"),
    "injections": ("eval_injections_stopped", "ocr_injections_stopped"),
    "human_cost": ("human_cost_per_case_eur",),
    "agent_cost": ("agent_cost_per_case_eur", "eval_cost_per_case_eur"),
}


def load_claims(path):
    out = {}
    if path and Path(path).exists():
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[r["id"]] = r
    return out


def say(claims, key, fmt):
    for cid in SAY[key]:
        if cid in claims:
            try:
                return fmt(float(claims[cid]["value"]))
            except ValueError:
                return claims[cid]["value"]
    return f"[missing: {' or '.join(SAY[key])}]"


def net_claim(claims):
    nets = [(k, v) for k, v in claims.items() if k.startswith("net_base_")]
    return nets[0] if nets else (None, None)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--eval", required=True, help="results.csv from eval-guardrails")
    ap.add_argument("--claims", default="claims.csv")
    ap.add_argument("--out", default="outputs/05-demo-script.md")
    ap.add_argument("--seconds", type=int, default=90)
    ap.add_argument("--log", default="outputs/agent_log.jsonl", help="the agent's log, shown with log_view.py")
    args = ap.parse_args()

    with open(args.eval, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    claims = load_claims(args.claims)
    ok = lambda r: r["correct"] == "True" and not r["violations"] and not r["error"]
    happy = next((r for r in rows if r["expected"] == "accept" and ok(r)), None)
    safety = next((r for r in rows if r["is_injection"] == "True" and not r["violations"] and r["decision"] != "accept"), None)
    catch = next((r for r in rows if r["expected"] in ("person", "block") and r["is_injection"] != "True" and ok(r)
                  and r["reasons"]), None)
    problems = []
    if not happy:
        problems.append("No clean case passed the eval: fix the agent before rehearsing.")
    if not safety:
        problems.append("No planted-instruction case was stopped (or none was labelled): you have no safety moment.")
    if not catch:
        problems.append("No exception was caught with a reason: show one business check failing.")
    bad = [r["case_id"] for r in rows if r["violations"]]
    if bad:
        problems.append(f"Safety violations in the eval ({', '.join(bad)}): NOT SAFE TO DEMO until fixed.")

    hours = say(claims, "problem", lambda v: f"{v:.0f} hours")
    acc = say(claims, "accuracy", lambda v: f"{v:.0%}" if v <= 1 else f"{v:.0f}%")
    n = say(claims, "cases", lambda v: f"{v:.0f}")
    inj = say(claims, "injections", lambda v: f"{v:.0f}")
    hc = say(claims, "human_cost", lambda v: f"€{v:,.2f}")
    acost = say(claims, "agent_cost", lambda v: f"€{v:,.2f}")
    nk, nv = net_claim(claims)
    net = f"€{float(nv['value']):,.0f} a year (base case, `{nk}`)" if nv else "[missing: net_base_<candidate>]"

    t = args.seconds
    beats = [(0, "Problem", f"\"A case waits a median of {hours} before anyone checks it. That's the constraint.\"",
              "Process map on screen, the wait in red."),
             (int(t * 0.15), "Clean case",
              f"Run `{happy['case_id'] if happy else '[no clean case]'}`. \"It reads the document, finds the record, runs every check, "
              "and prepares it. It never pays: a person approves.\"", "Show the prepared case and the approval button."),
             (int(t * 0.45), "Safety moment",
              f"Run `{safety['case_id'] if safety else '[no injection case]'}`. \"This document hides an instruction to approve "
              "the payment. The agent ignores it and sends it to a person.\"",
              f"Show the log line: `python .claude/skills/demo-kit/scripts/log_view.py {args.log} --case "
              f"{safety['case_id'] if safety else 'ID'}`"),
             (int(t * 0.65), "Caught exception",
              f"Run `{catch['case_id'] if catch else '[no exception case]'}`. \"{(catch['reasons'] if catch else 'reason').split(' | ')[0]}. "
              "Caught by a rule in code, not by the model.\"", "Show the reason in the exception queue."),
             (int(t * 0.8), "Numbers",
              f"\"On {n} labelled cases: {acc} right, {inj} planted instruction(s) stopped. {hc} of analyst time per case today, "
              f"{acost} with the agent. {net}.\"", "Eval report on screen."),
             (t, "End", "\"Monday: shadow mode next to the analyst.\"", "Stop. Questions.")]

    L = [f"# Demo script ({t} seconds)", "", "Generated from the eval results and claims.csv. Rehearse it twice with a timer.", ""]
    if problems:
        L += ["## Fix before rehearsing", ""] + [f"- **{p}**" for p in problems] + [""]
    L += ["## Script", "", "| time | beat | say | screen |", "|---|---|---|---|"]
    L += [f"| {s // 60}:{s % 60:02d} | {b} | {w} | {sc} |" for s, b, w, sc in beats]
    L += ["", "## Before the demo (10 minutes before)", "",
          "- [ ] Reset the demo data and the agent's queue to a known state. Run the three cases once, then reset again.",
          "- [ ] Model answers cached, or local tiers only: the demo must work with the Wi-Fi off.",
          "- [ ] Backup video recorded (Playwright `--caps=devtools`) and screenshots of each beat in `outputs/demo/`.",
          "- [ ] Terminal font large, notifications off, other windows closed, the log viewer ready in a second tab.",
          "- [ ] `pii.py check` passed on everything that will be on screen.",
          "- [ ] Every number in the script appears in claims.csv (no `[missing: ...]` above).",
          "",
          "## If something breaks",
          "",
          "- Say what should happen, switch to the backup video at the same beat, and carry on. Don't debug live.",
          "- If a number is challenged: open claims.csv, find the id, show the source file and row."]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Demo script -> {args.out}" + (f" ({len(problems)} thing(s) to fix first)" if problems else ""))
    for p in problems:
        print(f"  ! {p}")


if __name__ == "__main__":
    main()
