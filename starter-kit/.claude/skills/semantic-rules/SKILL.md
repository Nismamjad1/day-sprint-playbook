---
name: semantic-rules
description: Use when the agent needs business definitions and checks it can trust, for example "available cash", "is the KYC valid", "is the IBAN the one in master data". One YAML file holds each definition (with who gave it) and each check (SQL that returns rows when it fails, severity block, person or warn). Builds a glossary, runs checks for one case or a batch, and gives the agent a Python function that returns pass, person or block with reasons.
---

# Semantic rules

The layer between the data and the agent. People define the words ("available cash means balance minus money set aside for loans"), you write each one once in SQL, and the analysis, the agent and the eval all use the same definition.

## 1. Write `work/semantic.yaml`

Start from `templates/semantic.yaml`. The practice case has a full example: `examples/practice-case/work/semantic.yaml`.

```yaml
tables:     {cash: data/bank.csv, kyc: data/kyc.csv}          # read-only views
metrics:                                                       # definitions, each becomes a view
  - name: available_liquidity
    definition: "Cash minus money set aside for loans, per entity"
    owner: Analyst
    source: outputs/transcripts/entretien_analyste.json#4
    sql: SELECT entity_id, SUM(balance_eur) - SUM(earmarked_eur) AS available_eur FROM cash GROUP BY 1
checks:                                                        # SQL returns rows when the check FAILS
  - id: enough_cash
    description: "Enough cash after loans"
    severity: person                                           # block | person | warn
    sql: SELECT * FROM available_liquidity WHERE entity_id = $entity_id AND $amount > available_eur
```

Only `SELECT` and `WITH` are allowed. A check can never change data.

## 2. Build and validate (11:00)

```bash
python .claude/skills/semantic-rules/scripts/semantic.py build work/semantic.yaml --out outputs/semantic
```

Every SQL is compiled and run. `outputs/semantic/semantic_layer.md` is a glossary to show the owners: definition, owner, source, row count, and each check with its parameters. Ask each owner to confirm before 11:30.

## 3. Run it

One case, as JSON:

```bash
python .claude/skills/semantic-rules/scripts/semantic.py run work/semantic.yaml \
  --params '{"entity_id": "ENT-04-S1", "commitment_id": "COM-413", "amount": 208400, "fund_name": "Epsilon Immobilier Value", "iban": "FR76..."}'
```

A batch (one column per parameter), to test the rules on history or on today's documents:

```bash
python .claude/skills/semantic-rules/scripts/semantic.py batch work/semantic.yaml --cases work/cases.csv --out outputs/semantic/batch.csv
```

In the agent (builder):

```python
import sys; sys.path.insert(0, ".claude/skills/semantic-rules/scripts")
from semantic import Rules
rules = Rules("work/semantic.yaml")
r = rules.check(entity_id=e, commitment_id=c, amount=a, fund_name=f, iban=i)
# r["decision"] is "pass", "warn", "person" or "block"; r["failed"] lists each failed check, its reason and the rows behind it
```

The decision is the worst severity among failed checks. A check that errors counts as `person`. Checks whose parameters are not given are skipped and listed under `skipped`, never silently passed.

## Practice case result

On the 16 notices: notice 16 is blocked (fund already fully called), notice 11 goes to a person (IBAN not whitelisted), notices 02, 08 and 14 go to a person (cash short after loans), and the rest only carry the warning that a Partner signs above 50k.

## Checked by `selftest.py`

A clean case passes, cash short after earmarked loans goes to a person with the rows behind it, an IBAN mismatch goes to a person, an expired KYC or a fully called fund blocks, missing parameters are skipped and listed, warn-only gives warn, build writes the glossary and SQL, run and batch work, a check containing `DROP` is refused, and a broken check is reported at build time.
