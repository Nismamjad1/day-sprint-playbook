#!/usr/bin/env python3
"""Self-test for correlate.py: a wire log that breaks the stated approval rule, and a blocker that adds delay."""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAILS = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FAIL") + f"  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def write(path, rows, delim=","):
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, delimiter=delim).writerows(rows)


RULES = """
rules:
  - id: R1
    stated: "Any wire above 50k needs a Managing Partner sign-off"
    said_by: "Managing Partner"
    source: "partner.txt#L14"
    scope_sql: "SELECT * FROM wires WHERE amount_eur > 50000"
    violation_sql: "SELECT * FROM wires WHERE amount_eur > 50000 AND approver_role <> 'Managing Partner'"
    eur_column: amount_eur
    case_column: case_id
    group_by: approver_role
  - id: R2
    stated: "Every wire has an approver"
    scope_sql: "SELECT * FROM wires"
    violation_sql: "SELECT * FROM wires WHERE approver_role IS NULL"
  - id: B1
    stated: "Blocker: KYC expired"
    violation_sql: "SELECT w.case_id FROM wires w JOIN kyc k USING (entity_id) WHERE k.status = 'EXPIRED'"
    case_column: case_id
  - id: BAD
    stated: "A rule with a typo"
    violation_sql: "SELECT * FROM no_such_table"
"""


def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        data = d / "data"
        data.mkdir()
        wires = [["case_id", "entity_id", "amount_eur", "approver_role"]]
        cases = [["case_id", "throughput_h"]]
        for i in range(40):
            amt = 80000 if i < 12 else 20000
            role = "Analyst" if i in (3, 7, 9, 11) else ("Managing Partner" if amt > 50000 else "Analyst")
            ent = "E1" if i % 4 == 0 else "E2"            # E1 has an expired KYC: 10 cases
            wires.append([f"CC-{i:03d}", ent, amt, role])
            cases.append([f"CC-{i:03d}", 150 + i % 5 if ent == "E1" else 40 + i % 7])
        write(data / "06_wires.csv", wires, ";")
        write(data / "kyc.csv", [["entity_id", "status"], ["E1", "EXPIRED"], ["E2", "VALID"]])
        (data / "notes.txt").write_text("not a table", encoding="utf-8")
        write(d / "cases.csv", cases)
        (d / "rules.yaml").write_text(RULES, encoding="utf-8")
        out, claims = d / "out", d / "claims.csv"
        r = subprocess.run([sys.executable, str(HERE / "correlate.py"), "--data", str(data), "--rules", str(d / "rules.yaml"),
                            "--cases", str(d / "cases.csv"), "--out", str(out), "--claims", str(claims)],
                           capture_output=True, text=True)
        check("CLI runs", r.returncode == 0, r.stderr[-400:])
        if r.returncode:
            return finish()
        cards = (out / "conflict_cards.md").read_text(encoding="utf-8")
        check("leading numbers dropped from table names", "`wires` (40 rows)" in cards)
        check("4 of 12 large wires break the rule", "**4 rows break it** of 12 in scope (33%), €320,000 in total" in cards,
              cards[cards.find("### R1"):][:500])
        check("examples are case IDs", "CC-003, CC-007, CC-009, CC-011" in cards)
        check("who approved instead", "Analyst (4)" in cards)
        check("a rule that holds says so", "no row breaks it out of 40 in scope" in cards)
        check("blocker delay measured", "flagged cases take a median 152 h vs 43 h" in cards, cards[cards.find("### B1"):][:600])
        check("delay is significant", "a real difference" in cards)
        check("SQL error reported, not fatal", "### BAD: SQL error" in cards)
        check("violations saved", (out / "violations" / "R1.csv").exists())
        cl = claims.read_text(encoding="utf-8")
        check("claims carry the SQL and the case IDs", "rule_R1_violations,4" in cl and "CC-003;CC-007" in cl
              and "rule_B1_delay_h" in cl)
    return finish()


def finish():
    print("selftest: all passed" if not FAILS else f"selftest: {len(FAILS)} failed: {FAILS}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
