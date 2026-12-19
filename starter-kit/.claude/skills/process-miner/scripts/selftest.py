#!/usr/bin/env python3
"""Self-test for mine.py on a synthetic French invoice log with a known bottleneck, loop and bad rows."""
import csv
import random
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mine  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FAIL") + f"  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def make_log(path):
    """60 invoices. 20 loop back from Contrôle to Saisie. Validation waits ~3 days. 5 never close."""
    rnd = random.Random(7)
    rows = []
    t0 = datetime(2026, 3, 2, 9, 0)
    for i in range(60):
        case = f"F{i:03d}"
        t = t0 + timedelta(days=i % 20, hours=rnd.randint(0, 6))
        steps = [("Réception", "agent_1"), ("Saisie", "agent_2"), ("Contrôle", "agent_3")]
        if i < 20:
            steps += [("Saisie", "agent_2"), ("Contrôle", "agent_3")]
        steps += [("Validation N1", "manager_1"), ("Paiement", "agent_4")]
        if i >= 5:
            steps.append(("Clôture", "agent_4"))
        for act, res in steps:
            rows.append([case, act, t.strftime("%d/%m/%Y %H:%M"), res])
            gap = timedelta(hours=72 + rnd.randint(0, 24)) if act == "Contrôle" else timedelta(hours=rnd.randint(1, 4))
            t += gap
    rows.append(["F999", "Réception", "pas une date", "agent_1"])          # unreadable timestamp
    rows.append(rows[0][:])                                                # exact duplicate
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["N° dossier", "Étape", "Date/heure", "Gestionnaire"])
        w.writerows(rows)


def main():
    check("Easter 2026 is 5 April", mine.easter(2026) == date(2026, 4, 5))
    hol = set(mine.fr_holidays(2026, 2026).astype(str))
    check("Ascension and Whit Monday 2026 are holidays", {"2026-05-14", "2026-05-25"} <= hol)
    check("Alsace adds Good Friday", "2026-04-03" in set(mine.fr_holidays(2026, 2026, alsace=True).astype(str)))
    H = mine.fr_holidays(2026, 2027)
    s = pd.Series(pd.to_datetime(["2026-12-18 17:00", "2026-12-18 09:00", "2026-12-24 10:00"]))
    e = pd.Series(pd.to_datetime(["2026-12-21 09:00", "2026-12-18 18:00", "2026-12-28 10:00"]))
    wd = list(mine.workdays(s, e, H))
    check("working days: Fri evening to Mon = 1, same day = 0, 24 to 28 Dec = 1", wd == [1, 0, 1], str(wd))
    g = mine.guess_columns(pd.DataFrame({"case_id": ["a", "b"], "status": ["DONE", "REWORK"],
                                         "activity_step": ["x", "y"], "ts": ["2026-01-01", "2026-01-02"]}), {})
    check("step column beats status column", g["activity"] == "activity_step", str(g))
    t = mine.parse_time(pd.Series(["03/04/2026 14:30", "2026-04-03T14:30:00", "nope"]))
    check("dd/mm/yyyy is read day first", t[0] == pd.Timestamp("2026-04-03 14:30"), str(t[0]))
    check("unreadable date becomes NaT", pd.isna(t[2]))

    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        log = d / "events.csv"
        make_log(log)
        out = d / "process"
        claims = d / "claims.csv"
        r = subprocess.run([sys.executable, str(HERE / "mine.py"), str(log), "--out", str(out), "--claims", str(claims),
                            "--end-activity", "Clôture", "--min-cases", "30"], capture_output=True, text=True)
        check("CLI runs", r.returncode == 0, r.stderr[-400:])
        if r.returncode != 0:
            return finish()
        summary = (out / "summary.md").read_text(encoding="utf-8")
        check("French column names guessed", "case = `N° dossier`, activity = `Étape`, time = `Date/heure`, "
              "resource = `Gestionnaire`" in summary)
        check("bad timestamp reported", "1 row(s) with a timestamp that could not be read" in summary)
        check("exact duplicate removed", "1 exact duplicate event(s)" in summary)
        edges = pd.read_csv(out / "edges.csv")
        top = edges.iloc[0]
        check("top wait is Contrôle → Validation N1", (top["from"], top["to"]) == ("Contrôle", "Validation N1"),
              f"{top['from']} → {top['to']}")
        check("its median wait is about 3 to 4 days", 72 <= top["median_h"] <= 96, str(top["median_h"]))
        loop = edges[(edges["from"] == "Contrôle") & (edges["to"] == "Saisie")].iloc[0]
        check("loop-back edge marked as rework", loop["rework_share"] == 1.0 and loop["n"] == 20)
        check("small transitions flagged", bool(loop["small_sample"]))
        acts = pd.read_csv(out / "activities.csv").set_index("activity")
        check("rework rate on Saisie is 20/60", abs(acts.loc["Saisie", "rework_rate"] - 20 / 60) < 1e-9)
        var = pd.read_csv(out / "variants.csv")
        check("3 variants (loop open, loop closed, straight closed)", len(var) == 3, str(len(var)))
        cases = pd.read_csv(out / "cases.csv")
        check("60 cases (bad row left out), 55 closed", len(cases) == 60 and int(cases["closed"].sum()) == 55,
              f"{len(cases)} cases, {cases['closed'].sum()} closed")
        check("handoffs counted", int(cases["handoffs"].max()) >= 5)
        check("summary has a process map", "```mermaid" in summary and "flowchart LR" in summary)
        cl = pd.read_csv(claims).set_index("id")
        check("claims written", {"pm_cases", "pm_median_throughput_h", "pm_top_wait_median_h"} <= set(cl.index))
        try:
            import duckdb
        except ImportError:
            print("skip  claims SQL check (duckdb not installed)")
        else:
            con = duckdb.connect()
            con.execute(f"CREATE TABLE events AS SELECT * FROM read_csv('{out / 'events_clean.csv'}')")
            n = con.execute(cl.loc["pm_cases", "sql"]).fetchone()[0]
            check("claim SQL reproduces the case count", n == cl.loc["pm_cases", "value"], f"{n}")
            med = con.execute(cl.loc["pm_median_throughput_h", "sql"]).fetchone()[0]
            check("claim SQL reproduces median throughput (closed cases)",
                  abs(med - cl.loc["pm_median_throughput_h", "value"]) < 0.05, f"{med}")
            p90 = con.execute(cl.loc["pm_p90_throughput_h", "sql"]).fetchone()[0]
            check("claim SQL reproduces p90 throughput", abs(p90 - cl.loc["pm_p90_throughput_h", "value"]) < 0.05,
                  f"{p90}")
    return finish()


def finish():
    print("selftest: all passed" if not FAILS else f"selftest: {len(FAILS)} failed: {FAILS}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
