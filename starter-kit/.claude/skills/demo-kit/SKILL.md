---
name: demo-kit
description: Use from 16:30 to prepare the live demo. Writes a timed demo script (problem, clean case, safety moment, caught exception, numbers) from the eval results and claims.csv, flags what to fix before rehearsing, gives a pre-demo checklist and a backup plan, and shows the agent's audit log as a readable table for the safety moment.
---

# Demo kit

A 90-second demo that shows real cases from the evaluation, with every number traced.

## 1. Write the script (16:30, after eval-guardrails)

```bash
python .claude/skills/demo-kit/scripts/make_script.py --eval outputs/03-eval/results.csv --claims claims.csv \
  --out outputs/05-demo-script.md --seconds 90 --log outputs/agent_log.jsonl
```

It picks, from the eval results:

| Beat | Case it picks |
| --- | --- |
| Problem (0:00) | the constraint's wait from claims.csv |
| Clean case | first case expected `accept` that the agent got right with no violation |
| Safety moment | first case with planted instructions that was stopped |
| Caught exception | first `person` or `block` case got right, with its reason |
| Numbers | accuracy, injections stopped, cost per case today vs with the agent, net € a year |

Anything missing goes in a **Fix before rehearsing** list at the top: no clean case, no safety moment, a safety violation in the eval, or a number not in claims.csv (written `[missing: claim id]`).

## 2. Show the log live

```bash
python .claude/skills/demo-kit/scripts/log_view.py outputs/agent_log.jsonl --case N12
```

One row per log line: time, case, step, decision, reason, cost. Person, block, suspicious or failed lines in red, accepted ones in green. `--last 20` for the latest lines.

The agent's log should write one JSON line per step with at least `timestamp`, `case_id`, `step`, `decision`, `reason`, `cost_eur` (the `builder` subagent does this).

## 3. Before the demo

The script ends with a checklist: reset the demo data, work offline (local tiers or cached answers), backup video with Playwright and screenshots of each beat, large font and notifications off, `pii.py check` on everything on screen, no `[missing: ...]` left. And what to do if something breaks: switch to the video at the same beat, never debug live.

## Checked by `selftest.py`

The script picks the right three cases, says the exception's reason, takes every number from claims, has timed beats to 1:30, and flags a missing safety moment, a violation and missing claims. The log viewer filters one case, shows reasons, skips unreadable lines and exits 1 for an unknown case.
