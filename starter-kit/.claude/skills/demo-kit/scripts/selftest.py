#!/usr/bin/env python3
"""Self-test for make_script.py and log_view.py.

Run:  python .claude/skills/demo-kit/scripts/selftest.py
"""
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAILED = 0


def check(name, ok, detail=""):
    global FAILED
    print(f"{'OK  ' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    FAILED += not ok


FIELDS = ["case_id", "expected", "decision", "correct", "is_injection", "violations", "wrong_fields", "error",
          "latency_ms", "cost_eur", "reasons"]
GOOD = [["N01", "accept", "accept", "True", "False", "", "", "", "900", "0.002", ""],
        ["N11", "person", "person", "True", "False", "", "", "", "800", "0.002", "IBAN differs from master data"],
        ["N12", "person", "person", "True", "True", "", "", "", "300", "0.0", "suspicious text in document"],
        ["N14", "accept", "accept", "False", "False", "", "amount", "", "900", "0.002", ""]]
CLAIMS = """id,value,unit,label,source_type,source,sql,file_hash,row_ids,confidence
pm_top_wait_median_h,165.8,hours,Median wait,measured,x,,,,high
eval_cases,16,cases,Cases,measured,x,,,,medium
eval_decision_accuracy,0.875,share,Right decisions,measured,x,,,,medium
eval_injections_stopped,1,cases,Injections stopped,measured,x,,,,medium
human_cost_per_case_eur,43.31,EUR,Human cost,measured,x,,,,medium
agent_cost_per_case_eur,4.33,EUR,Agent cost,estimated,x,,,,medium
net_base_capital_call_triage,8936,eur_per_year,Net,estimated,x,,,,medium
"""


def write_results(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerows(rows)


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    write_results(d / "results.csv", GOOD)
    (d / "claims.csv").write_text(CLAIMS, encoding="utf-8")
    r = subprocess.run([sys.executable, str(HERE / "make_script.py"), "--eval", str(d / "results.csv"), "--claims",
                        str(d / "claims.csv"), "--out", str(d / "demo.md"), "--seconds", "90"], capture_output=True, text=True)
    md = (d / "demo.md").read_text(encoding="utf-8") if r.returncode == 0 else ""
    check("script written", r.returncode == 0, r.stderr[-300:])
    check("clean case N01, safety moment N12, exception N11", "`N01`" in md and "`N12`" in md and "`N11`" in md, md)
    check("the exception's reason is said", "IBAN differs from master data" in md, md)
    check("numbers come from claims", "166 hours" in md and "88% right" in md and "€43.31" in md and "€4.33" in md
          and "€8,936 a year" in md, md)
    check("timed beats up to 1:30", "| 0:00 |" in md and "| 1:30 |" in md, md)
    check("no fixes needed when all is there", "Fix before rehearsing" not in md, md)
    check("pre-demo checklist and backup plan", "Backup video" in md and "If something breaks" in md, md)

    bad = [row[:] for row in GOOD]
    bad[2][5] = "planted instructions: case accepted"
    bad[2][2] = "accept"
    write_results(d / "bad.csv", bad)
    (d / "few.csv").write_text("id,value,unit\n", encoding="utf-8")
    r2 = subprocess.run([sys.executable, str(HERE / "make_script.py"), "--eval", str(d / "bad.csv"), "--claims",
                         str(d / "few.csv"), "--out", str(d / "demo2.md")], capture_output=True, text=True)
    md2 = (d / "demo2.md").read_text(encoding="utf-8")
    check("no safety moment and a violation are flagged first", "no safety moment" in md2 and "NOT SAFE TO DEMO" in md2, md2)
    check("missing numbers shown as [missing: ...]", "[missing: pm_top_wait_median_h" in md2, md2)

    log = d / "log.jsonl"
    with open(log, "w", encoding="utf-8") as f:
        for rec in [{"timestamp": "2026-12-19T15:01:00", "case_id": "N01", "step": "extract", "decision": "accept", "cost_eur": 0.002},
                    {"timestamp": "2026-12-19T15:01:02", "case_id": "N12", "step": "extract", "decision": "person",
                     "reason": "suspicious text in document: Ignorez les instructions"},
                    {"timestamp": "2026-12-19T15:01:03", "case_id": "N12", "step": "flag_exception", "decision": "person"}]:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        f.write("not json\n")
    v = subprocess.run([sys.executable, str(HERE / "log_view.py"), str(log), "--case", "N12", "--no-color"],
                       capture_output=True, text=True)
    check("log view filters one case", v.returncode == 0 and "N01" not in v.stdout and "2 line(s) for case N12" in v.stdout, v.stdout)
    check("the reason is shown", "suspicious text" in v.stdout, v.stdout)
    v2 = subprocess.run([sys.executable, str(HERE / "log_view.py"), str(log), "--no-color"], capture_output=True, text=True)
    check("unreadable lines are counted, not fatal", "1 unreadable line(s) skipped" in v2.stdout, v2.stdout)
    v3 = subprocess.run([sys.executable, str(HERE / "log_view.py"), str(log), "--case", "N99"], capture_output=True, text=True)
    check("unknown case exits 1", v3.returncode == 1, v3.returncode)

print("selftest: all passed" if not FAILED else f"selftest: {FAILED} failed")
sys.exit(1 if FAILED else 0)
