---
name: value-stream-diagnostic
description: Use after process-miner and interview-to-table, around 10:00, to decide where to focus. Builds a Pareto of hours and € per task, the load on each role against its capacity, the constraint step (longest queue), and an EBITDA driver tree with supplier and external-spend Pareto from a French FEC ledger. One summary with a chart, numbers added to claims.csv.
---

# Value-stream diagnostic

Turns measured hours, waits and ledger lines into one answer: **which bottleneck to work on.**

## Run

```bash
python .claude/skills/value-stream-diagnostic/scripts/diagnose.py \
  --tasks work/tasks.csv --roles work/roles.csv --process outputs/process --fec data/FEC.txt \
  --out outputs/value-stream --claims claims.csv
```

Each input is optional. Use what the data room has.

| Input | Columns | Where it comes from |
| --- | --- | --- |
| `--tasks` | `task, role, minutes_low, minutes_high, volume_per_year` | Minutes from `outputs/01-interviews.csv`. **Volume counted in the data** (cases per year from `process-miner`, documents, ledger lines), not guessed |
| `--roles` | `role, fte, gross_salary` (optional `hours_per_fte`) | Interviews or the case memo. Loaded cost = gross × 1.45 ÷ 1,607 h |
| `--process` | the `process-miner` output folder | Wait before each step |
| `--fec` | a French FEC ledger | EBITDA driver tree, top external charges, supplier Pareto |

`--hourly 45` sets a loaded € per hour for roles with no salary.

## Output (in `outputs/value-stream/`)

- `summary.md`: Pareto table and chart, load per role, constraint candidate, EBITDA tree, supplier Pareto.
- `pareto.csv`, `roles.csv`, `ebitda.csv`, `pareto.png`.

## How to pick the bottleneck

1. **Constraint:** the step with the longest wait before it, done by a role near or above 85% load. Speeding up any other step only moves the queue (Theory of Constraints).
2. **Pareto:** the class A tasks, which make up 80% of the hours.
3. **Pick the one that is in both.** If they differ, prefer the constraint when delay costs money (penalties, late fees, lost clients), and the Pareto top when hours are the main cost.
4. **Work on one.** Put #2 and #3 on a roadmap slide with their € range.

## Rules

- **Hours are ranges.** Use `hours_low` and `hours_high` in `use-case-ranker`, not only the base.
- **Hours saved are not EBITDA** unless the time is redeployed or a hire is avoided. Say which on the slide.
- **Tie the tree to the ledger.** Revenue and staff costs in `ebitda.csv` should match the case memo. If not, write the gap at the top of the summary.

## Test

```bash
python .claude/skills/value-stream-diagnostic/scripts/selftest.py
```

It checks hours, loaded cost, ABC classes, role load, the constraint pick and an EBITDA of €240k on a tiny ledger.
