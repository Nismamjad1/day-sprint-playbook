---
name: anomaly-scan
description: Use on any table of invoices, payments or wires to find leakage and fraud leads - duplicate payments, the same invoice reference twice, missing PO, amount outliers per supplier, round amounts, weekend or French holiday dates, a supplier whose IBAN changed, invalid IBAN checksums, and a Benford first-digit check. Lists row numbers and € at stake for each flag.
---

# Anomaly scan

Finds the money that leaks out quietly. Every flag is a lead to check, not a finding.

## Run

```bash
python .claude/skills/anomaly-scan/scripts/scan.py data/paiements.csv \
  --out outputs/anomalies --claims claims.csv
```

Columns are guessed from French or English names (`montant`, `fournisseur`, `date`, `n° facture`, `commande`, `iban`). Check the guess at the top of `summary.md`, and set `--amount`, `--date`, `--party`, `--ref`, `--po`, `--iban` if it's wrong. `--window 30` sets the days for the duplicate-payment check.

## Checks

| Check | What it catches |
| --- | --- |
| Exact duplicate row | A bad export, or a line keyed twice |
| Possible duplicate payment | Same party and amount within 30 days |
| Same reference twice | Same invoice number for the same party, after removing spaces, dashes and leading zeros |
| Missing PO | Spend with no purchase order |
| Amount outlier for this party | Robust z-score above 3.5 and more than 3× the party's median (5+ rows needed) |
| Round amount | Multiples of €1,000 |
| Weekend or public holiday | Dated on a Saturday, Sunday or French public holiday |
| IBAN differs | A party paid to a different IBAN than its first one: the classic fraud pattern |
| IBAN checksum invalid | Typo or fake IBAN (mod-97). Masked IBANs are skipped |
| Benford | First-digit fit, only with 300+ amounts |

## Output (in `outputs/anomalies/`)

- `summary.md`: rows and € at stake per check, 3 examples each.
- `flags.csv`: every flag with its row number in the file.

## Rules

- **€ at stake is an upper bound.** Check 10 flags by hand. Quote € at stake × the share that was real, and say how many you checked.
- **Three-way match and policy rules** (PO vs receipt vs invoice, approval thresholds) go in `blocker-correlator` as SQL rules.
- Round amounts and weekend dates are normal for some flows (rent, salaries, batch runs). Only quote them with a reason.

## Test

```bash
python .claude/skills/anomaly-scan/scripts/selftest.py
```

It plants each anomaly in a Latin-1 `;` payments file and checks that each one is flagged on the right row.
