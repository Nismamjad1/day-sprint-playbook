#!/usr/bin/env python3
"""Self-test for check_claims.py: numbers on a slide must match a claim in value, precision and unit.

Run:  python .claude/skills/pitch-builder/scripts/selftest.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLAIMS = """id,value,unit,label,source_type,source,sql,file_hash,row_ids,confidence
saving_base,14639,EUR,Net saving per year,estimated,outputs/02-ranking.md,,,,medium
other_saving,14100,EUR,Another saving,estimated,outputs/02-ranking.md,,,,medium
accuracy,0.924,share,Field accuracy,measured,outputs/ocr-eval/report.md,,,,high
rework,0.138,share,Cases that repeat a step,measured,outputs/process/summary.md,,,,high
wait_h,165.8,hours,Median wait,measured,outputs/process/summary.md,,,,high
straight,67,%,Straight-through,measured,outputs/ocr-eval/report.md,,,,high
model_cost,0.0,,Model cost per case,measured,outputs/extraction/results.jsonl,,,,high
"""
FAILED = 0


def check(name, ok, detail=""):
    global FAILED
    print(f"{'OK  ' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    FAILED += not ok


def run(text):
    with tempfile.TemporaryDirectory() as d:
        pitch, claims = Path(d) / "pitch.md", Path(d) / "claims.csv"
        pitch.write_text(text, encoding="utf-8")
        claims.write_text(CLAIMS, encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE / "check_claims.py"), str(pitch), str(claims)],
                           capture_output=True, text=True)
        return r.returncode, r.stdout


def line_status(out, shown):
    for line in out.splitlines():
        if shown in line:
            return line.split()[0]
    return None


code, out = run("""# Pitch
Net saving €15k a year.
Exact: €14,639.
Wrong: €13,900 is not 14,100 rounded.
Accuracy 92% on the test set.
Straight-through 67% of documents.
Cases wait 166 hours before the cash check.
1 document was accepted by mistake.
The model costs €0 per case.
Shadow mode for 2 weeks. <!-- no-claim -->
""")
check("rounded euros match (€15k ~ 14,639)", line_status(out, "€15k") == "OK", out)
check("exact euros match", line_status(out, "€14,639") == "OK", out)
check("€13,900 does not match 14,100 (shown precision, 0.5% slack)", line_status(out, "€13,900") == "UNTRACED", out)
check("percent matches a share (92% ~ 0.924)", line_status(out, "92%") == "OK", out)
check("percent matches a value stored as 67", line_status(out, "67%") == "OK", out)
check("hours match hours", line_status(out, "166 hours") == "OK", out)
check("'1 document' does not match a share of 0.924", line_status(out, "1 document") == "UNTRACED", out)
check("the reason names the unit mismatch", "unit differs" in out, out)
check("€0 matches a claim with no unit, not the 0.138 share", "model_cost" in out and "rework" not in out, out)
check("no-claim lines are skipped", "2 weeks" not in out, out)
check("exit code 1 when a number is untraced", code == 1, f"exit {code}")

code, out = run("Net saving €14,639 a year, accuracy 92%.\n")
check("exit code 0 when every number is traced", code == 0, out)

print("selftest: all passed" if not FAILED else f"selftest: {FAILED} failed")
sys.exit(1 if FAILED else 0)
