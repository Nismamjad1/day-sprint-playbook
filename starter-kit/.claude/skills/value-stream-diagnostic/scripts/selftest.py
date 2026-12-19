#!/usr/bin/env python3
"""Self-test for diagnose.py: tasks with known hours, roles, a process folder and a tiny FEC ledger."""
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


def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        # hours base: capital call 40 min x 600 = 400 h; reporting 300 x 140 = 700 h; KYC 20 x 110 = 36.7 h; fees 10 x 60 = 10 h
        write(d / "tasks.csv", [
            ["task", "role", "minutes_low", "minutes_high", "volume_per_year"],
            ["Capital call check", "Analyst", "30", "50", "600"],
            ["Quarterly report pack", "Analyst", "240", "360", "140"],
            ["KYC renewal", "Compliance", "15", "25", "110"],
            ["Fee reconciliation", "Analyst", "10", "10", "60"],
        ])
        write(d / "roles.csv", [["role", "fte", "gross_salary"], ["Analyst", "0.75", "48000"],
                                ["Compliance", "1", "60000"]])
        (d / "process").mkdir()
        write(d / "process" / "activities.csv", [
            ["activity", "events", "cases", "cases_with_repeat", "resources", "rework_rate", "wait_before_n",
             "wait_before_median_h", "wait_before_p90_h", "wait_before_median_workdays"],
            ["Partner approval", "600", "600", "0", "4", "0.0", "600", "52.0", "120.0", "2"],
            ["Cash check", "600", "600", "90", "10", "0.15", "600", "6.0", "30.0", "0"],
        ])
        write(d / "fec.txt", [
            ["JournalCode", "EcritureNum", "CompteNum", "CompteLib", "CompAuxNum", "CompAuxLib", "Debit", "Credit"],
            ["VT", "1", "706000", "Honoraires", "", "", "0", "1000000,00"],
            ["VT", "1", "411000", "Clients", "", "", "1000000,00", "0"],
            ["HA", "2", "622600", "Honoraires externes", "", "", "120000,00", "0"],
            ["HA", "2", "401000", "Fournisseurs", "F01", "Cabinet A", "0", "120000,00"],
            ["HA", "3", "613200", "Loyers", "", "", "60000,00", "0"],
            ["HA", "3", "401000", "Fournisseurs", "F02", "Bailleur B", "0", "60000,00"],
            ["PA", "4", "641000", "Salaires", "", "", "400000,00", "0"],
            ["PA", "4", "645000", "Charges sociales", "", "", "180000,00", "0"],
            ["PA", "4", "421000", "Personnel", "", "", "0", "580000,00"],
        ], delim=";")
        out, claims = d / "vs", d / "claims.csv"
        r = subprocess.run([sys.executable, str(HERE / "diagnose.py"), "--tasks", str(d / "tasks.csv"), "--roles",
                            str(d / "roles.csv"), "--process", str(d / "process"), "--fec", str(d / "fec.txt"),
                            "--out", str(out), "--claims", str(claims)], capture_output=True, text=True)
        check("CLI runs", r.returncode == 0, r.stderr[-400:])
        if r.returncode:
            return finish()
        import pandas as pd
        p = pd.read_csv(out / "pareto.csv")
        check("biggest task first", p.iloc[0]["task"] == "Quarterly report pack")
        check("hours from minutes x volume", abs(p.iloc[0]["hours_base"] - 700) < 0.01 and
              abs(p.iloc[1]["hours_base"] - 400) < 0.01, f"{list(p['hours_base'])}")
        check("loaded cost = 48,000 x 1.45 / 1,607 per hour", abs(p.iloc[0]["eur_base"] - 700 * 48000 * 1.45 / 1607) < 1)
        check("2 tasks in class A, the small ones in C", list(p["class"]) == ["A", "A", "C", "C"], f"{list(p['class'])}")
        roles = pd.read_csv(out / "roles.csv").set_index("role")
        check("analyst load over capacity flagged first", roles.index[0] == "Analyst" and
              abs(roles.loc["Analyst", "load_share"] - 1110 / (0.75 * 1607)) < 1e-6)
        s = (out / "summary.md").read_text(encoding="utf-8")
        check("constraint candidate is the approval", "Constraint candidate: `Partner approval`" in s)
        eb = pd.read_csv(out / "ebitda.csv").set_index("line")["eur"]
        check("EBITDA = 1,000k - 180k - 580k = 240k", abs(eb["EBITDA (EBE)"] - 240000) < 0.01, str(eb.to_dict()))
        check("supplier Pareto present", "of 2 suppliers make up 80%" in s)
        check("Pareto chart written", (out / "pareto.png").exists())
        cl = pd.read_csv(claims).set_index("id")
        check("claims written", {"vs_total_hours", "vs_constraint_wait_h", "vs_ebitda"} <= set(cl.index))
    return finish()


def finish():
    print("selftest: all passed" if not FAILS else f"selftest: {len(FAILS)} failed: {FAILS}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
