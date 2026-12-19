---
name: pii-guard
description: Use before personal data leaves the laptop, goes into a model prompt, or appears on a slide. Masks French personal data (emails, phones, IBANs, social security numbers, cards, names, addresses, dates of birth) in CSV, TXT, JSON and JSONL with consistent tokens so joins still work, and checks outputs and the pitch for anything left.
---

# PII guard

Two commands: `mask` makes clean copies, `check` proves nothing is left.

## Mask (09:30, before transcripts or documents go anywhere)

```bash
python .claude/skills/pii-guard/scripts/pii.py mask data/interviews data/clients.csv \
  --out work/masked --report outputs/pii_report.md --names work/names.txt
```

- Originals in `data/` are never touched. Copies go to `work/masked/<folder>/...`.
- **Same value, same token**, in every file: `jean.dupont@x.fr` becomes `<EMAIL_3f9a1c>` everywhere, so you can still join and count.
- Tokens come from a secret key in `work/.pii_key` (created on first run). Keep it out of git. Same key, same tokens tomorrow.
- `--names work/names.txt`: one person name per line (staff and clients from the interviews). Masked wherever it appears.
- `--name-columns contact owner`: extra columns to mask as names. Columns called `nom`, `prenom`, `name`, `contact`, `beneficiaire`... are masked automatically.
- `--keep IBAN`: leave a type alone, for example fund or supplier IBANs the agent needs to compare.

## Check (before every demo, slide or share)

```bash
python .claude/skills/pii-guard/scripts/pii.py check outputs/ work/pitch.md
```

Prints file, line and type for each hit (values shortened), and exits 1 if anything is found. Run it in the eval at 15:30 and before the pitch.

## What it finds

| Type | How | Left alone |
| --- | --- | --- |
| EMAIL | pattern | |
| PHONE | French formats: `06 12 34 56 78`, `+33 1 44…`, `0033…` | amounts like `1 250,00` |
| IBAN | pattern + mod-97 checksum | masked IBANs like `FR76****1622`, bad checksums |
| NIR | French social security number + its key | |
| CARD | 13 to 19 digits + Luhn | 14-digit SIRET numbers |
| NAME | after a title (M., Mme, Monsieur, Madame, Dr, Me…), in a name column, or from `--names` | company names |
| ADDRESS | number + rue/avenue/boulevard/place… + optional postcode and city | |
| DOB | "né le", "date de naissance", "date of birth" + a date | other dates |

Company identifiers (SIREN, SIRET, VAT numbers) and amounts are never masked.

## Limits

Names without a title, outside a name column and not in `--names` are not found. Check 10 lines of the masked interviews by hand. Company IBANs are flagged too: use `--keep IBAN` if they must stay readable.

## Checked by `selftest.py`

Emails, French mobile and +33 numbers, a valid and an invalid IBAN, a NIR, a card, a SIRET that passes Luhn (kept), titles, an address, a date of birth vs other dates, a masked IBAN (kept), JSON numbers kept, the same token across CSV, TXT and JSONL, the same key giving the same tokens, and `check` exiting 1 on originals and 0 on masked copies.
