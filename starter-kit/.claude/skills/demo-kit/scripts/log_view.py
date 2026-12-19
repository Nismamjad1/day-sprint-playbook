#!/usr/bin/env python3
"""Show the agent's audit log as a readable table, for the live safety moment and for questions.

Usage:
    python log_view.py outputs/agent_log.jsonl [--case CASE_ID] [--last 20] [--no-color]

Each log line is one JSON object. Fields used when present: timestamp, case_id, step (or action), decision,
reason (or reasons), model, cost_eur, approver. Lines about a person, a block, a suspicious document or a
failed check are shown in red, accepted steps in green.
"""
import argparse
import json
import re
import sys
from pathlib import Path

RED, GREEN, DIM, RESET = "\033[31m", "\033[32m", "\033[2m", "\033[0m"
ALERT = re.compile(r"person|block|reject|suspicious|injection|fail|exception|mismatch|differs|expired|shortfall", re.I)
OK = re.compile(r"accept|pass|prepared|ok|approved", re.I)


def cell(v, width):
    s = "" if v is None else (" | ".join(map(str, v)) if isinstance(v, list) else str(v))
    return (s[: width - 1] + "…") if len(s) > width else s.ljust(width)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--case")
    ap.add_argument("--last", type=int, default=0)
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args()
    color = sys.stdout.isatty() and not args.no_color
    rows, bad = [], 0
    for line in Path(args.log).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            bad += 1
            continue
        if args.case and str(r.get("case_id")) != args.case:
            continue
        rows.append(r)
    if args.last:
        rows = rows[-args.last:]
    head = f"{'time':<20} {'case':<14} {'step':<22} {'decision':<10} {'reason':<48} {'cost €':>8}"
    print(head)
    print("-" * len(head))
    for r in rows:
        reason = r.get("reason") or r.get("reasons") or ""
        decision = r.get("decision", "")
        line = (f"{cell(r.get('timestamp') or r.get('ts'), 20)} {cell(r.get('case_id'), 14)} "
                f"{cell(r.get('step') or r.get('action'), 22)} {cell(decision, 10)} {cell(reason, 48)} "
                f"{float(r.get('cost_eur') or 0):>8.4f}")
        text = f"{decision} {reason} {r.get('step', '')}"
        if color:
            line = (RED if ALERT.search(text) else GREEN if OK.search(str(decision)) else DIM) + line + RESET
        print(line)
    print(f"\n{len(rows)} line(s)" + (f" for case {args.case}" if args.case else "") + (f", {bad} unreadable line(s) skipped" if bad else ""))
    if args.case and not rows:
        sys.exit(1)


if __name__ == "__main__":
    main()
