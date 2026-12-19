#!/usr/bin/env python3
"""Self-test for scan.py on a payments table with planted duplicates, a changed IBAN and an outlier."""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scan  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FAIL") + f"  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


GOOD_IBAN = "FR76 3000 6000 0112 3456 7890 189"
NEW_IBAN = "FR89 1027 8060 0100 0200 3040 520"


def main():
    check("valid IBAN passes mod-97", scan.iban_ok(GOOD_IBAN) is True)
    check("one wrong digit fails mod-97", scan.iban_ok(GOOD_IBAN.replace("189", "188")) is False)
    check("masked IBAN is skipped", scan.iban_ok("FR76****4412") is None)
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        rows = [["N° facture", "Fournisseur", "Date paiement", "Montant TTC", "N° commande", "IBAN"]]
        # rows 2-7: regular supplier A, ~1,200 each, Mondays-Fridays
        days = ["05/01/2026", "12/01/2026", "19/01/2026", "26/01/2026", "02/02/2026", "09/02/2026"]
        for i, dt in enumerate(days):
            rows.append([f"A-{100 + i}", "Fournisseur A", dt, f"{1200 + i * 10},00", f"PO{i}", GOOD_IBAN])
        rows.append(["A-105", "Fournisseur A", "10/02/2026", "1 250,00", "PO5", GOOD_IBAN])       # row 8: same ref as row 7
        rows.append(["A-200", "Fournisseur A", "16/02/2026", "9 800,00", "PO9", NEW_IBAN])        # row 9: outlier + new IBAN
        rows.append(["B-1", "Fournisseur B", "14/02/2026", "5 000,00", "", "FR76****4412"])       # row 10: Saturday, round, no PO
        rows.append(["B-2", "Fournisseur B", "20/02/2026", "5 000,00", "PO11", "FR76****4412"])    # row 11: same amount 6 days later
        rows.append(["B-2", "Fournisseur B", "20/02/2026", "5 000,00", "PO11", "FR76****4412"])    # row 12: exact duplicate
        rows.append(["C-1", "Fournisseur C", "14/07/2026", "321,00", "PO13", GOOD_IBAN.replace("189", "188")])  # row 13
        with open(d / "paiements.csv", "w", newline="", encoding="latin-1") as f:
            csv.writer(f, delimiter=";").writerows(rows)
        out, claims = d / "anom", d / "claims.csv"
        r = subprocess.run([sys.executable, str(HERE / "scan.py"), str(d / "paiements.csv"), "--out", str(out),
                            "--claims", str(claims)], capture_output=True, text=True)
        check("CLI runs on a Latin-1 ; file", r.returncode == 0, r.stderr[-400:])
        if r.returncode:
            return finish()
        import pandas as pd
        f = pd.read_csv(out / "flags.csv")
        by = {c: sorted(g["row"].tolist()) for c, g in f.groupby("check")}
        s = (out / "summary.md").read_text(encoding="utf-8")
        check("French columns guessed", "amount = `Montant TTC`" in s and "party = `Fournisseur`" in s
              and "iban = `IBAN`" in s and "po = `N° commande`" in s, s[:400])
        check("exact duplicate on row 12", by.get("exact duplicate row") == [12], str(by.get("exact duplicate row")))
        check("same amount 6 days later on row 11", 11 in by.get("possible duplicate payment", []),
              str(by.get("possible duplicate payment")))
        check("same reference on row 8", 8 in by.get("same reference twice", []), str(by.get("same reference twice")))
        check("missing PO on row 10", by.get("missing PO") == [10], str(by.get("missing PO")))
        check("outlier on row 9", by.get("amount outlier for this party") == [9], str(by.get("amount outlier for this party")))
        check("changed IBAN on row 9", by.get("IBAN differs from this party's first IBAN") == [9])
        check("bad checksum on row 13", by.get("IBAN checksum invalid") == [13])
        check("Saturday and 14 July flagged", by.get("weekend or public holiday") == [10, 13],
              str(by.get("weekend or public holiday")))
        check("round amounts flagged", set(by.get("round amount", [])) == {10, 11, 12})
        check("claims list the rows", "anom_missing_PO_rows" in claims.read_text(encoding="utf-8"))
    return finish()


def finish():
    print("selftest: all passed" if not FAILS else f"selftest: {len(FAILS)} failed: {FAILS}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
