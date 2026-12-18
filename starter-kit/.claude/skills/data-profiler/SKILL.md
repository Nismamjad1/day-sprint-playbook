---
name: data-profiler
description: Use first on any client data folder. Profiles every CSV, Excel and Parquet file read-only - rows, keys, nulls, duplicates, date ranges, sums, join coverage and the ledger debit = credit tie-out - and handles French exports (Latin-1, ';' separators, comma decimals, FEC ledgers).
---

# Data profiler

Run this before any analysis. Nothing else is trusted until the tables tie out.

## Run

```bash
python .claude/skills/data-profiler/scripts/profile.py data/ \
  --out outputs/01-profile.md --json outputs/profile.json --claims claims.csv
```

Needs `duckdb` and `pandas` (`openpyxl` for Excel). It never writes into `data/`.

## What it checks

| Check | Why it matters |
| --- | --- |
| Encoding and separator per file | French exports are often Latin-1 with `;` |
| Rows read vs lines in file | Rows the parser had to skip are counted, never silently dropped |
| Column kind | Dates (`dd/mm/yyyy`, `yyyymmdd`, ISO), numbers with comma decimals, identifiers (kept as text so `00123` stays `00123`) |
| Null %, distinct values, sample | Spots empty or constant columns |
| Candidate keys | Columns that are unique and never empty |
| Duplicate rows | Possible double entries or a bad export |
| Ledger tie-out (FEC files) | Total debit = total credit, and every entry balances. Unbalanced entries are listed |
| Join coverage | For columns with the same name in two tables, the share of values that match |

## After running

1. Read `outputs/01-profile.md` top to bottom.
2. Tie out against the data dictionary: row counts and column meanings. Write any mismatch at the top of the profile.
3. Look at low join coverage. If IDs look hashed differently per file, stop and fix the matching (`entity-resolver`) before any join-based number.
4. Check for anonymisation side effects: shifted dates, rounded amounts. If amounts look altered, switch off amount-based checks later.
5. Every row count goes into `claims.csv` with the file hash, so any number on a slide can be traced back.

## Rules

- Read-only. Never edit or "clean" files in `data/`. Write cleaned copies to `work/` if needed.
- Report what you see, with the table and column name. Don't guess what a column means. Ask, or check the data dictionary.
- Personal data stays local. Run `pii-guard` before sending any sample to a model.
