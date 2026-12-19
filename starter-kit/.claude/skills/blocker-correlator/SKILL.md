---
name: blocker-correlator
description: Use when someone states a rule ("every wire above 50k needs a Partner", "no PO, no payment") or names a blocker ("we wait for KYC"), to check it against the data. Each rule is one SQL query run in DuckDB over the data room. Writes conflict cards (said vs data, rows, €, examples, a question for the CEO) and measures how much extra time each blocker adds to cases.
---

# Blocker correlator

Finds the CEO's blind spot: the gap between the rule people describe and what the logs show. Also tells you which blocker actually slows cases down.

## Steps

1. **Collect stated rules** while reading interviews and the case memo. Write down who said it and where (`file#line`).
2. **Write each rule once in SQL** in `work/rules.yaml`. Start from `templates/rules.yaml`:
   - `scope_sql`: rows the rule applies to (all wires above 50k).
   - `violation_sql`: rows that break it (those not approved by a Partner).
   - Optional: `eur_column`, `case_column`, `group_by`, `question`.
3. **Run it:**
   ```bash
   python .claude/skills/blocker-correlator/scripts/correlate.py --data data/ --rules work/rules.yaml \
     --table events=outputs/process/events_clean.csv --cases outputs/process/cases.csv \
     --out outputs/blockers --claims claims.csv
   ```
   Every file in `data/` becomes a table named after the file (`06_ops_event_log.csv` becomes `ops_event_log`).

## Output (in `outputs/blockers/`)

- `conflict_cards.md`: one card per rule. Said (who, where), what the data shows (rows, share, €, example case IDs, who did it instead), the delay it adds, and a question for the CEO.
- `violations/<id>.csv`: the rows behind each card.
- `rules_summary.csv`.

## Blockers and delay

Give a rule a `case_column` and pass `--cases` from `process-miner`. The script compares the median time of flagged cases with the others and runs a permutation test. "Cases with an expired KYC take 109 h longer (p < 0.01)" names the root cause of the constraint, not just where the queue is.

## Rules

- **A card is a question, not an accusation.** Often the rule is out of date, or the exception is approved by phone or email. Ask before you put it on a slide.
- **One card on the slide is enough.** Pick the one with the most € or the most delay.
- **Never let a model decide** between what someone said and what the data shows. Show both.
- Every count goes into `claims.csv` with its SQL, so it can be re-run in front of the client.

## Test

```bash
python .claude/skills/blocker-correlator/scripts/selftest.py
```

It plants 4 Analyst approvals on wires above 50k and a KYC blocker that triples case time, then checks the cards, the delay test and the claims.
