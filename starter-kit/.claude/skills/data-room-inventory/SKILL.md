---
name: data-room-inventory
description: Use first on a new data room, before profiling. Lists every file (tables, ledgers, PDFs, scans, audio, emails, notes), its size, rows or pages, language, the business stream it most likely belongs to, duplicate files, and what links to what (ID columns whose values overlap between files, with match rates and a diagram).
---

# Data room inventory

The 09:00 answer to "what did they give us, and what links to what?". Read-only.

## Run

```bash
python .claude/skills/data-room-inventory/scripts/inventory.py data/ \
  --out outputs/01-inventory.md --csv outputs/inventory.csv --links outputs/inventory_links.csv --claims claims.csv
```

Needs `pandas` (`openpyxl` for Excel, `pymupdf` for PDF pages). Then run `data-profiler` for the deep check of each table.

## What you get

| Section | What it tells you |
| --- | --- |
| Counts by kind | table, ledger (FEC), excel, records (JSON/JSONL), pdf, scan (PDF with no text layer), image, audio, video, notes, archive |
| By business stream | purchase-to-pay, record-to-report, order-to-cash, leads and CRM, people and payroll, operations log, treasury, compliance, interviews, portfolio. A guess from file names (weighted 3x), column names and first lines |
| Files | size, rows and columns or pages, language (fr/en) for notes and PDFs, duplicates (same bytes) |
| What links to what | ID-like columns (`*_id`, `ref`, `num`, `code`, `siret`, `iban`, `case`...) whose values appear in two files, with the share found on each side |
| Diagram | Mermaid schema. A key shared by 3+ files is drawn once, as a hub |
| Not read here | scans and images (doc-extractor), audio (transcribe-interviews), archives, emails |

## How to read the links

- **100% / 100%**: a clean key. Join on it.
- **One side 100%, the other lower**: normal for a master table (every wire has a fund, not every fund has a wire).
- **Both sides well below 90%**: open cases, another period, or IDs hashed differently per file during anonymisation. Ask before joining.
- A link between columns with different names (`case_id` = `case_id_hint`) is often the one nobody told you about.

## Checked by `selftest.py`

Latin-1 `;` table, FEC detected as a ledger, French interview notes, a 2-page digital PDF, a blank PDF flagged as a scan, an audio file, a duplicate file, invoices linked to suppliers (100%) and emails linked to invoices.
