---
name: process-miner
description: Use when the client data has an event log, status history, ticket log or any table with a case ID, a step and a timestamp. Finds where cases wait, which steps loop back (rework), where work changes hands and which paths are most common, in hours and French working days. Writes a summary with a process map and adds the headline numbers to claims.csv.
---

# Process miner

Answers "where does the time go?" from timestamps, not from opinions.

## Run

```bash
python .claude/skills/process-miner/scripts/mine.py data/events.csv \
  --end-activity "Clôture" --out outputs/process --claims claims.csv
```

- **Columns** are guessed from names like `dossier`, `étape`, `statut`, `date`, `horodatage`, `gestionnaire`. The guess is printed at the top of the summary. If it's wrong, set `--case`, `--activity`, `--time`, `--resource`.
- **`--where workflow_type=CAPITAL_CALL`:** mine one workflow at a time when the log mixes several.
- **`--end-activity`:** the step that closes a case. Cases that never reach it are left out of throughput times. Without it, unfinished cases make the process look faster than it is.
- **No event log?** Build one in DuckDB first. Each dated column of a table is an event, for example invoice `date_reception`, `date_saisie`, `date_validation`, `date_paiement`. Unpivot them to `(case_id, activity, ts)`.
- **Working days** skip weekends and French public holidays (Easter Monday, Ascension and Whit Monday included). Add `--alsace` for Good Friday and 26 December.

## Output (in `outputs/process/`)

| File | What it holds |
| --- | --- |
| `summary.md` | Data checks, headline, top waits, wait before each step, rework, main paths, Mermaid process map |
| `edges.csv` | Every step-to-step transition: count, median and p90 wait (hours and working days), share with a handoff, share that is rework, score |
| `activities.csv` | Per step: events, cases, rework rate, wait before it |
| `variants.csv` | Every path with its count, share and median throughput. Small ones are flagged |
| `cases.csv` | Per case: start, end, throughput, path, rework, handoffs, closed or not |
| `events_clean.csv` | The cleaned log. The SQL in `claims.csv` runs on it as table `events` |

## How to read it

1. **Top of the "where cases wait" table = the constraint candidate.** The score is median wait × number of transitions: the delay that step adds across all cases.
2. **High rework rate** = errors upstream. Look at what happens just before the repeated step.
3. **High handoff share with a long wait** = a queue between people or teams. Often an approval.
4. **Many variants** = no standard process. Agents work best on the main path (V01) first.

## Rules

- **Wait is not work.** The log shows elapsed time, not effort. Hands-on minutes come from interviews or timesheets (`interview-to-table`). Waits feed the delay lever; minutes feed the labour lever.
- **Flagged rows (⚠) have fewer than 30 cases.** Say so on the slide, or leave them out.
- **Check the top wait with the people who do it.** A wait can be a rule (a legal delay, a weekly payment run), not a bottleneck.
- **Dates only?** If most timestamps are 00:00, the summary says so. Use working days, not hours.
- Outputs contain case IDs and resource names. Keep them in `outputs/`, never in the public repo.

## Test

```bash
python .claude/skills/process-miner/scripts/selftest.py
```

It builds a 60-case French invoice log with a known approval wait, a loop and bad rows, then checks the waits, rework, variants, French holidays and that the claims SQL reproduces the numbers in DuckDB.
