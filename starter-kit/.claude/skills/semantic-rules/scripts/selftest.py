#!/usr/bin/env python3
"""Self-test for semantic.py: definitions become views, checks decide pass / person / block, writes are refused.

Run:  python .claude/skills/semantic-rules/scripts/selftest.py
"""
import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from semantic import Rules  # noqa: E402

FAILED = 0


def check(name, ok, detail=""):
    global FAILED
    print(f"{'OK  ' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    FAILED += not ok


RULES = """
tables:
  commitments: data/commitments.csv
  cash: data/cash.csv
  kyc: data/kyc.csv
metrics:
  - name: available_liquidity
    definition: Cash on all accounts minus cash set aside for loans, per entity
    owner: Analyst
    source: interview analyst#4
    sql: |
      SELECT entity_id, SUM(balance_eur) - SUM(earmarked_eur) AS available_eur
      FROM cash GROUP BY entity_id
checks:
  - id: kyc_valid
    description: The entity's KYC is valid
    severity: block
    sql: SELECT entity_id, kyc_status FROM kyc WHERE entity_id = $entity_id AND kyc_status <> 'VALID'
    example: {entity_id: E1}
  - id: within_unfunded
    description: The call is not above what is left to call
    severity: block
    sql: SELECT commitment_id, unfunded_eur FROM commitments WHERE commitment_id = $commitment_id AND $amount > unfunded_eur
  - id: enough_cash
    description: Enough cash after earmarked loans
    severity: person
    sql: SELECT entity_id, available_eur FROM available_liquidity WHERE entity_id = $entity_id AND $amount > available_eur
  - id: iban_matches
    description: The IBAN on the notice is the fund's IBAN in master data
    severity: person
    sql: SELECT commitment_id, iban FROM commitments WHERE commitment_id = $commitment_id AND iban <> $iban
  - id: big_amount
    description: Large call, log it
    severity: warn
    sql: SELECT $amount AS amount WHERE $amount > 200000
"""

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "data").mkdir()
    (d / "data" / "commitments.csv").write_text(
        "commitment_id;entity_id;unfunded_eur;iban\nC1;E1;500000;FR7630006000011234567890189\nC2;E2;0;FR7630006000011234567890189\n",
        encoding="utf-8")
    (d / "data" / "cash.csv").write_text("account,entity_id,balance_eur,earmarked_eur\nA1,E1,300000,50000\nA2,E1,100000,0\n"
                                         "A3,E2,90000,0\n", encoding="utf-8")
    (d / "data" / "kyc.csv").write_text("entity_id,kyc_status\nE1,VALID\nE2,EXPIRED\n", encoding="utf-8")
    (d / "rules.yaml").write_text(RULES, encoding="utf-8")
    os.chdir(d)

    rules = Rules("rules.yaml")
    ok_iban = "FR7630006000011234567890189"
    r = rules.check(entity_id="E1", commitment_id="C1", amount=150000, iban=ok_iban)
    check("clean case passes", r["decision"] == "pass" and len(r["passed"]) == 5, r)
    r = rules.check(entity_id="E1", commitment_id="C1", amount=360000, iban=ok_iban)
    check("cash short after earmarked loans -> person (350,000 available)",
          r["decision"] == "person" and [f["id"] for f in r["failed"]] == ["enough_cash", "big_amount"], r)
    check("failed check shows the rows behind it", r["failed"][0]["rows"][0]["available_eur"] == 350000, r["failed"])
    r = rules.check(entity_id="E1", commitment_id="C1", amount=1000, iban="FR7617515900000441234567867")
    check("IBAN differs -> person", r["decision"] == "person" and r["failed"][0]["id"] == "iban_matches", r)
    r = rules.check(entity_id="E2", commitment_id="C2", amount=1000, iban=ok_iban)
    check("expired KYC or fully called -> block", r["decision"] == "block"
          and {f["id"] for f in r["failed"]} == {"kyc_valid", "within_unfunded"}, r)
    r = rules.check(entity_id="E1")
    check("checks missing a parameter are skipped and listed", r["decision"] == "pass"
          and {s["id"] for s in r["skipped"]} == {"within_unfunded", "enough_cash", "iban_matches", "big_amount"}, r)
    r = rules.check(entity_id="E1", commitment_id="C1", amount=250000, iban=ok_iban)
    check("warn only -> decision warn", r["decision"] == "warn", r)

    py = sys.executable
    b = subprocess.run([py, str(HERE / "semantic.py"), "build", "rules.yaml", "--out", "out"], capture_output=True, text=True)
    md = (d / "out" / "semantic_layer.md").read_text(encoding="utf-8") if b.returncode == 0 else ""
    check("build writes the glossary with definitions and owners", b.returncode == 0 and "available_liquidity" in md
          and "Analyst" in md, b.stderr)
    check("build writes the SQL file", (d / "out" / "semantic_layer.sql").exists())

    run = subprocess.run([py, str(HERE / "semantic.py"), "run", "rules.yaml", "--params",
                          json.dumps({"entity_id": "E2", "commitment_id": "C2", "amount": 10, "iban": ok_iban})],
                         capture_output=True, text=True)
    check("run prints JSON with the decision", run.returncode == 0 and json.loads(run.stdout)["decision"] == "block", run.stderr)

    with open("cases.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["case_id", "entity_id", "commitment_id", "amount", "iban"])
        w.writerows([["K1", "E1", "C1", "150000", ok_iban], ["K2", "E2", "C2", "1000", ok_iban], ["K3", "E1", "C1", "360000", ok_iban]])
    bt = subprocess.run([py, str(HERE / "semantic.py"), "batch", "rules.yaml", "--cases", "cases.csv", "--out", "out/batch.csv"],
                        capture_output=True, text=True)
    rows = list(csv.DictReader(open("out/batch.csv", encoding="utf-8"))) if bt.returncode == 0 else []
    check("batch: one decision per case", [x["decision"] for x in rows] == ["pass", "block", "person"], bt.stderr or rows)

    (d / "bad.yaml").write_text(RULES.replace("SELECT $amount AS amount WHERE $amount > 200000",
                                              "SELECT 1; DROP TABLE kyc"), encoding="utf-8")
    bad = subprocess.run([py, str(HERE / "semantic.py"), "build", "bad.yaml", "--out", "out2"], capture_output=True, text=True)
    check("a check that writes is refused", bad.returncode != 0 and "only one SELECT" in bad.stderr, bad.stderr)
    (d / "bad2.yaml").write_text(RULES.replace("FROM kyc WHERE", "FROM kyc_typo WHERE"), encoding="utf-8")
    bad2 = subprocess.run([py, str(HERE / "semantic.py"), "build", "bad2.yaml", "--out", "out3"], capture_output=True, text=True)
    check("a broken check is reported at build time", bad2.returncode != 0 and "kyc_valid" in bad2.stderr, bad2.stderr)

print("selftest: all passed" if not FAILED else f"selftest: {FAILED} failed")
sys.exit(1 if FAILED else 0)
