---
name: interview-to-table
description: Use after transcribe-interviews, or when the client gives interview notes or exports. Turns French interview transcripts into one table of role, task, tool, minutes (as a range), frequency, pain point and an exact quote with its segment ID. Rule-based by default; an optional Claude Haiku 5.5 pass adds tasks the rules miss. Quotes that are not word for word in the transcript are dropped.
---

# Interview to table

## Run

```bash
python .claude/skills/interview-to-table/scripts/to_table.py outputs/transcripts --out outputs/01-interviews.csv
```

- **Input:** the `<name>.json` files from `transcribe-interviews`, or a CSV with `file` (or `interviewee`), `role` and `text` columns.
- **Rules (default, free, local):** keeps every sentence that gives a duration or a pain word. It reads French durations: `20 minutes`, `entre 10 et 15 min`, `1h30`, `une demi-heure`, `à peu près 2 heures` (±20%). Frequencies like `par jour`, `chaque semaine` and `mensuel` become a count per year (220 days, 47 weeks, 12 months).
- **`--model`:** adds a Claude Haiku 5.5 pass that names the task and the workaround. **Run `pii-guard` first.** If the call fails, the rule rows are still written.

## Output

`outputs/01-interviews.csv` with: `file, segment_id, role, task, tool, minutes_low, minutes_high, frequency, per_year, pain_point, workaround, quote, method`.

Load it in DuckDB and sum hours per task: `minutes × per_year ÷ 60`, as low and high.

## Rules

- **Durations stay ranges.** People guess. Use `minutes_low` for the low case and `minutes_high` for the high case in `use-case-ranker`.
- **Check every number against the data.** A stated "20 minutes" is a claim until the event log or ledger backs it up. Put both in `claims.csv` with `source_type` = `interview` or `data`.
- **Quotes are exact or dropped.** The script checks each quote against the transcript (spacing and apostrophes ignored). Never fix a quote by hand.
- **Fill `task` yourself** for the rule rows you keep. Merge rows that describe the same task in different words.
- **Two or more people saying the same thing** is the signal. One person is an anecdote.

## Test

```bash
python .claude/skills/interview-to-table/scripts/selftest.py
```

It checks the French duration and frequency parsing, the rule rows and that an invented quote is dropped. No model call.
