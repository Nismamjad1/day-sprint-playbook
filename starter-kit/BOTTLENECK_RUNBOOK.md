# Bottleneck runbook (09:00 to 11:30)

The order to find the one bottleneck worth an agent, with commands to copy. Rehearse it on [`examples/practice-case`](examples/practice-case/) first: `bash run_dry_run.sh` runs every step below on fictional data in about a minute.

Run everything from the project folder. `SK=.claude/skills`. Every step writes to `outputs/` and adds its numbers to `claims.csv`.

**The rule for the whole morning:** a bottleneck counts only with a **number** from the data, a **quote** from a person, and a **€ figure**. If one of the three is missing, it's a lead, not a finding.

## 09:00 Profile every table (A: data-profiler)

```bash
SK=.claude/skills
python $SK/data-profiler/scripts/profile.py data/ --out outputs/01-profile.md --json outputs/profile.json --claims claims.csv
```

Read `outputs/01-profile.md`. Check:
- Row counts match what the client said, or the data dictionary.
- The ledger (FEC) balances: debit = credit.
- Join coverage: which ID links which tables, and what share of rows find a match. Below 90%, ask why before joining.
- Anonymisation side effects: shifted dates, rounded amounts, IDs hashed differently per file. If amounts were altered, don't run amount-based checks.

## 09:10 Interviews to one table (B: transcribe-interviews, interview-to-table)

```bash
python $SK/transcribe-interviews/scripts/transcribe.py data/interviews --out outputs/transcripts
python $SK/interview-to-table/scripts/to_table.py outputs/transcripts --out outputs/01-interviews.csv
```

You get one row per task: role, minutes, frequency, pain, and the exact quote. Quotes that aren't in the transcript are dropped. Note every **rule** people state ("we never…", "always…", "every … goes through…"). You check them at 10:05.

## 09:20 Where cases wait (A: process-miner)

One workflow at a time. Mixing workflows hides the wait.

```bash
python $SK/process-miner/scripts/mine.py data/events.csv --where workflow_type=CAPITAL_CALL \
  --end-activity "Clôture" --out outputs/process-<workflow> --claims claims.csv
```

Check the first lines of `summary.md`: **which columns it used** for case, activity and time. If wrong, pass `--case`, `--activity`, `--time`.

What to read, in order:
1. **Where cases wait.** Ranked by median wait × number of transitions. The top row is your constraint candidate. Rows marked ⚠ have fewer than 30 transitions: a hint, never a finding.
2. **Rework.** The share of cases that repeat a step, and which loop.
3. **Handoffs.** A wait with a handoff is a queue between people. A wait without a handoff is a person's to-do pile.
4. **Variants.** If 4 paths cover 80% of cases, the agent only needs to handle those 4.

If there is no event log: build one from email timestamps, file dates or ticket histories (DuckDB query below), or take waits from interviews and say "stated, not measured".

## 09:35 Hands-on minutes per case (A: DuckDB)

Interviews underestimate. Get touch time from start and end times when the log has both:

```sql
SELECT workflow_type, actor_role, COUNT(DISTINCT case_id) AS cases,
       median(m) AS median_min, quantile_cont(m, 0.1) AS p10_min, quantile_cont(m, 0.9) AS p90_min
FROM (SELECT workflow_type, actor_role, case_id, SUM(epoch(timestamp_end - timestamp_start)) / 60 AS m
      FROM read_csv('data/events.csv') GROUP BY ALL)
GROUP BY ALL ORDER BY 1, 2;
```

Put p10, median and p90 into `work/tasks.csv` as minutes_low, base and high, with a `source` column.

## 09:50 Pareto, constraint, EBITDA (B: value-stream-diagnostic)

```bash
python $SK/value-stream-diagnostic/scripts/diagnose.py --tasks work/tasks.csv --roles work/roles.csv \
  --process outputs/process-<workflow> --fec data/FEC.txt --out outputs/value-stream --claims claims.csv
```

- **Pareto:** the tasks that make up 80% of the hours (class A).
- **Load per role:** a role above about 85% has no slack, and work queues in front of it.
- **Constraint (Theory of Constraints):** the step with the longest wait before it. Speeding up any other step only moves the queue. Automating a step that isn't the constraint saves hours, but cases don't go faster.
- **EBITDA tree** from the ledger: revenue, external charges, staff costs. It tells you how big a € figure has to be to matter.

**When the Pareto and the constraint disagree** (common): the biggest task by hours is not where cases wait. Pick the constraint if it also has money at risk or broken rules. Put the biggest-hours task on the roadmap.

## 10:05 Stated rules vs the data (A: blocker-correlator)

Write each stated rule as two SQL queries in `work/rules.yaml` (copy `$SK/blocker-correlator/templates/rules.yaml`): what is in scope, and what breaks the rule. Add blockers people mention ("waiting for the KYC", "three bank portals").

```bash
python $SK/blocker-correlator/scripts/correlate.py --data data --rules work/rules.yaml \
  --cases outputs/process-<workflow>/cases.csv --out outputs/blockers --claims claims.csv
```

`conflict_cards.md` gives one card per rule: what was said, by whom, what the data shows, example case IDs, € involved, and the extra delay (with a permutation test: p < 0.05 means a real difference). Each card is a **question for the CEO before 11:30**, not an accusation: a quarter-end delegation may exist outside the data.

## 10:15 Money leaks (B: anomaly-scan, DuckDB)

```bash
python $SK/anomaly-scan/scripts/scan.py data/payments.csv --date executed_at --party supplier \
  --out outputs/anomalies --claims claims.csv
```

Duplicates, same reference twice, missing PO, outliers per party, round amounts, weekend or holiday payments, changed IBANs, bad IBAN checksums, Benford (only with 300+ rows). "€ at stake" is an upper bound: check 10 flags by hand and quote the confirmed share.

Late payments and penalties, if there is a due date:

```sql
SELECT COUNT(*) AS late, SUM(amount_eur * date_diff('day', due_date, paid_on) * 0.10 / 365) AS penalty_eur
FROM read_csv('data/payments.csv') WHERE paid_on > due_date;
```

## 10:20 Today's documents (B: doc-extractor, ocr-eval)

```bash
python $SK/doc-extractor/scripts/extract.py data/documents --out outputs/extraction --suppliers work/suppliers.csv --max-tier 2
python $SK/ocr-eval/scripts/evaluate.py outputs/extraction/results.jsonl --template work/labels.csv --sample 20   # fill it by hand
python $SK/ocr-eval/scripts/evaluate.py outputs/extraction/results.jsonl --labels work/labels.csv --out outputs/ocr-eval --claims claims.csv
```

Label 15 to 20 documents by hand **from the document, never from the extraction**. Include one with a hidden instruction: it must go to a person. Then write the business checks the agent will run (unfunded amount, KYC, cash after earmarked money) as SQL. See step 11 of `examples/practice-case/run_dry_run.sh`.

## 10:45 Score 3 candidates on the five levers (B: use-case-ranker)

```bash
python $SK/use-case-ranker/scripts/rank.py work/candidates.yaml --out outputs/02-ranking.md --chart outputs/02-ranking.png --claims claims.csv
```

Every input is `[low, base, high]` with a source. Count each euro under one lever only. Net = time saved − review time − run cost. The score weights base net € by feasibility and blast radius.

**Several bottlenecks?** Build an agent for one only. Show #2 and #3 as a roadmap slide with their base € and payback. One agent that works and is measured beats three half-agents.

## 11:15 Spec the winner (A: agent-spec)

```bash
python $SK/agent-spec/scripts/check_spec.py work/agent-spec.yaml --md outputs/02b-agent-spec.md --sql outputs/action_types.sql
```

Every step tagged code, model or person. Every action has a risk level. Payments are `prepare_only`, with a named approver.

## 11:30 Check with the CEO

Bring three things: the process map with the constraint, the conflict cards, and the ranking. Ask the card questions. Change the pick if the CEO gives a reason the data doesn't show.

## Sanity checks before any number leaves the laptop

- Was it computed with SQL or a script, never by the model in its head? It must be in `claims.csv` with its SQL.
- Was it annualised from complete months only? Flag seasonality (year end, August).
- Is a one-off recovery kept apart from the yearly saving?
- Is "€ at stake" an upper bound, or confirmed by hand?
- Does `python $SK/pitch-builder/scripts/check_claims.py outputs/04-pitch.md claims.csv` print "N/N numbers traced"?
