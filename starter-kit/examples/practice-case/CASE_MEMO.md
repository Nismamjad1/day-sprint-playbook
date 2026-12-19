# Case memo: Maison Aubrac (practice case, fully fictional)

Everything in this folder is invented: the company, families, funds, banks, IBANs, SIRET numbers and amounts.
It is built to look like a real SME data room so you can rehearse the day before it counts.

## The company

Maison Aubrac is a French multi-family office. It manages the wealth of 12 families
(32 legal entities: people, holding companies and family companies) and invests a growing share
of that wealth in private funds: private equity, private debt, real estate and infrastructure.

| Role (French title) | Staff | Gross salary per year | What they do |
|---|---|---|---|
| Analyste | 2 | €48,000 | Capital calls, wires, Excel trackers, quarterly report data |
| Associé (Partner) | 4 | €160,000 | Client relationship, sign wires above the limit |
| Conseiller (Advisor) | 8 | €75,000 | Quarterly reports and client meetings |
| Conformité (Compliance) | 3 | €62,000 | KYC files, anti-money-laundering checks |

Other staff (assistants, IT, management) exist but are out of scope.
Loaded hourly cost = gross salary × 1.45 ÷ 1,607 hours (French full-time year).

## The question from the managing partner

> "Private funds went from 15% to 38% of our clients' portfolios in three years.
> We hire one more analyst every year just to keep up. Where are we losing time and money,
> and what is the one AI agent that would fix it? Show me in euros, and show me it is safe."

## What you have (data/, made by `python generate.py`)

| File | What it is | Key columns |
|---|---|---|
| `01_families_and_entities.csv` | Who owns what: families, people, holdings | entity_id, family_group_id, parent_entity_id, ownership_pct |
| `03_private_equity_commitments.csv` | The Excel commitment tracker: one row per fund commitment | commitment_id, entity_id, fund_name, commitment_eur, called_to_date_eur, unfunded_eur, whitelisted_iban |
| `04_bank_cash_and_liabilities.csv` | Bank accounts at up to 3 private banks, with cash set aside for loans | entity_id, custodian_bank, balance_eur, earmarked_cash_eur |
| `05_compliance_kyc_mifid.csv` | KYC and investor profile per entity | entity_id, kyc_status, kyc_expiry_date, kyc_renewed_date |
| `06_ops_event_log.csv` | Work log: one row per step of a case (capital calls, quarterly reports, KYC renewals, fee checks) | case_id, workflow_type, activity_step, actor_role, timestamp_start, timestamp_end, rework_flag |
| `07_wire_transfers.csv` | Every capital-call wire paid in 2026 | case_id, amount_eur, iban, iban_is_new, callback_done, approver_role, executed_at, due_date, kyc_status_at_payment |
| `08_inbox_export.jsonl` | The shared inbox: one email per capital call (some without a case number) | email_id, received_at, subject, case_id_hint |
| `09_notices/` | 16 capital-call notices (PDF) received this week, still to process | the call amount, the fund, the IBAN to pay |
| `10_FEC_2026.txt` | The general ledger in the French FEC format (Latin-1, `;`) | CompteNum, Debit, Credit, CompAuxLib |
| `11_interviews/` | 4 interview transcripts in French: Partner, Analyst, Advisor, Compliance | what people say they do, how long it takes, the rules they follow |

The data was extracted on 16 December 2026 at 18:00, so a few cases are still open.

## What a capital call is

A fund asks the investor to send part of the money they promised (the commitment).
The analyst must: read the notice, find the commitment in the tracker, check there is enough cash
(minus cash set aside for loans), check the IBAN, get a Partner to sign above the limit, pay before the due date,
and update the tracker. Late payment means penalty interest and an unhappy family.

## What good looks like at the end of the day

1. A process map that shows where cases wait, with numbers from the log.
2. Each stated rule from the interviews checked against the data.
3. Three candidate agents scored in euros (low, base, high), and one chosen.
4. One working agent that prepares the payment but never pays alone, with its error rate measured.
5. A pitch where every number traces to a file and a row.

The answer key is in `README.md`. Try the runbook first, then compare.
