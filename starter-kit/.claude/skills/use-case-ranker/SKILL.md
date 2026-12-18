---
name: use-case-ranker
description: Use at 10:30-11:00 to price and rank 2 to 5 candidate agents. Scores each on the five levers (labour hours, costs, delays, errors, throughput) with low, base and high cases, net of review time and run cost, with a year 1 adoption ramp, payback and an impact-versus-effort chart.
---

# Use-case ranker

Turns the level 1 bottlenecks and the level 2 step tags into one ranked, priced table. The top row becomes the agent you build, once the CEO confirms it at 11:30.

## Run

1. Copy `templates/candidates.yaml` to `work/candidates.yaml`.
2. Fill in one block per candidate from the evidence: `outputs/01-discovery.md`, the interview table, `process-miner` and `anomaly-scan`.
3. Run:

```bash
python .claude/skills/use-case-ranker/scripts/rank.py work/candidates.yaml \
  --out outputs/02-ranking.md --chart outputs/02-ranking.png --claims claims.csv
```

Needs `pyyaml`. The chart needs `matplotlib`.

## How the € are computed

| Lever | Formula |
| --- | --- |
| Labour hours | (volume × minutes × automation share − volume × review minutes) ÷ 60 × loaded hourly cost |
| Costs | € recovered or avoided per year (duplicates, overpayments, missed discounts, unbilled work) |
| Delays | cash freed × cost of capital + penalties avoided + revenue no longer lost |
| Errors | errors per year × cost per error × reduction |
| Throughput | Shown as hours of capacity. Counted as € only when `hire_avoided: true` |
| Run cost | volume × model and infrastructure cost per case, taken off the total |

- **Loaded hourly cost** = gross salary × 1.45 ÷ 1,607 hours (French full-time year).
- **Year 1** applies the ramp: 1 month Shadow, 2 months Assisted, then Automated.
- **Payback** = build cost ÷ monthly net saving (base case).
- **Score** = base net € × feasibility/5 × (6 − blast radius)/5. It's a tie-breaker, not a truth. Say so if asked.

## Rules for credible numbers

- **Triples are [low, base, high] cases.** Put the cautious value in "low": fewer cases, more review minutes, higher run cost.
- **One euro, one lever.** Rework hours go under labour or errors, never both.
- **Interview minutes are ranges.** Use the interview range for low and high, and the process-miner median for base when it exists.
- **Annualise only from complete months**, and flag seasonality (year end, August).
- **Keep one-off recoveries separate** from the yearly run rate. Put a one-off in the notes, not in `costs`.
- **Every input names its source** under `sources`. Untraceable inputs are "assumed" and must be said out loud in the pitch.
- `--claims` appends the net and year 1 figures to `claims.csv`, so `pitch-builder` can check every number on the slides.

## Output

`outputs/02-ranking.md` (ranked table plus a per-lever breakdown for each candidate) and `outputs/02-ranking.png` (impact versus effort, with low-to-high bars).
