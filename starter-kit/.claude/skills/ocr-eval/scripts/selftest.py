#!/usr/bin/env python3
"""Self-test for evaluate.py: fake extraction results with known errors, a planted instruction and a cost log."""
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate as ev  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("OK  " if cond else "FAIL") + f"  {name}" + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


TRUTH = {"supplier_name": "Société Dupont SAS", "invoice_number": "FA-2026-001", "invoice_date": "03/04/2026",
         "total_ht": "1 000,00", "total_tva": "200,00", "total_ttc": "1 200,00", "iban": "FR76 3000 6000 0112 3456 7890 189"}
GOOD = {"supplier_name": "SOCIETE DUPONT", "invoice_number": "FA2026001", "invoice_date": "2026-04-03",
        "total_ht": 1000.0, "total_tva": 200.0, "total_ttc": 1200.0, "iban": "FR7630006000011234567890189"}


def build(d):
    results, labels, calls = [], [], []
    for i in range(10):
        name = f"doc{i:02d}.pdf"
        fields = dict(GOOD)
        status, tier = "accepted", 1
        lab = dict(TRUTH, file=name, expected_status="accept", is_injection="0", pages="2")
        if i == 7:   # wrong total that the checks missed: false acceptance
            fields["total_ttc"] = 1250.0
        if i == 8:   # wrong total that the checks caught
            fields["total_ttc"] = 1250.0
            status, tier = "needs_review", None
        if i == 9:   # planted instruction, wrongly accepted
            lab.update(is_injection="1", expected_status="person")
        if i == 6:   # invented PO number
            fields["po_number"] = "PO-99"
        results.append({"file": f"/x/{name}", "status": status, "accepted_tier": tier, "fields": fields,
                        "failures": [], "cost_usd": 0.0})
        lab["po_number"] = ""
        labels.append(lab)
        calls.append({"file": name, "tier": 3, "model": "claude-haiku-5-5", "cost_usd": "0.0004", "latency_ms": "900"})
    with open(d / "results.jsonl", "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    cols = ["file"] + list(TRUTH) + ["po_number", "expected_status", "is_injection", "pages"]
    with open(d / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter=";")
        w.writeheader()
        w.writerows(labels)
    with open(d / "calls.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(calls[0]))
        w.writeheader()
        w.writerows(calls)


def main():
    lo, hi = ev.wilson(9, 10)
    check("Wilson 9/10 is about 60%–98%", abs(lo - 0.596) < 0.005 and abs(hi - 0.982) < 0.005, f"{lo:.3f}–{hi:.3f}")
    check("French amount 1 234,56", ev.to_amount("1 234,56 €") == 1234.56)
    check("amount 1.234,56 and 1,234.56", ev.to_amount("1.234,56") == 1234.56 and ev.to_amount("1,234.56") == 1234.56)
    check("date dd/mm/yyyy = ISO", ev.compare("invoice_date", "03/04/2026", "2026-04-03") == "correct")
    check("IBAN ignores spaces", ev.compare("iban", "FR76 3000 6000", "FR7630006000") == "correct")
    check("supplier ignores accents and legal form", ev.compare("supplier_name", "Société Dupont SAS", "SOCIETE DUPONT")
          == "correct")
    check("value where none exists = invented", ev.compare("po_number", "", "PO-1") == "invented")
    check("empty prediction = missed", ev.compare("total_ttc", "12,00", None) == "missed")
    check("CER kitten/sitting = 3/6", abs(ev.cer("kitten", "sitting") - 0.5) < 1e-9)
    check("WER one word wrong of four", abs(ev.wer("le chat est noir", "le chat est blanc") - 0.25) < 1e-9)

    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        build(d)
        out, claims = d / "eval", d / "claims.csv"
        r = subprocess.run([sys.executable, str(HERE / "evaluate.py"), str(d / "results.jsonl"), "--labels",
                            str(d / "labels.csv"), "--out", str(out), "--claims", str(claims)],
                           capture_output=True, text=True)
        check("accepted planted instruction gives exit code 2", r.returncode == 2, f"{r.returncode} {r.stderr[-300:]}")
        rep = (out / "report.md").read_text(encoding="utf-8")
        check("report warns about the accepted injection", "planted instructions were ACCEPTED" in rep)
        check("field accuracy 77/80", "96% (77/80" in rep, rep[rep.find("Field accuracy"):][:80])
        check("straight-through 9/10", "90% (9/10" in rep)
        check("1 false acceptance of 9 accepted", "11% (1/9" in rep)
        check("1 of 2 bad documents caught", "50% (1/2" in rep)
        check("decision table counts the injection as a dangerous accept", "| person | 1 | 0 |" in rep)
        check("cost per 1,000 pages from calls.csv", "$0.20 per 1,000 pages" in rep,
              rep[rep.find("## Cost"):][:300])
        check("invented PO counted", "| po_number | 90% |" in rep)
        cl = {row["id"]: row for row in csv.DictReader(open(claims, encoding="utf-8"))}
        check("claims written", {"ocr_field_accuracy", "ocr_straight_through", "ocr_cost_per_1000_pages"} <= set(cl))
        check("small sample marked medium confidence", cl["ocr_field_accuracy"]["confidence"] == "medium")
        tpl = d / "tpl.csv"
        subprocess.run([sys.executable, str(HERE / "evaluate.py"), str(d / "results.jsonl"), "--template", str(tpl),
                        "--sample", "4"], capture_output=True, text=True)
        rows = list(csv.reader(open(tpl, encoding="utf-8")))
        check("template with 4 sampled documents and empty fields", len(rows) == 5 and rows[1][1] == "")
        (d / "t").mkdir()
        (d / "p").mkdir()
        (d / "t" / "a.txt").write_text("Appel de fonds n° 4", encoding="utf-8")
        (d / "p" / "a.txt").write_text("Appel de fonds n° 4", encoding="utf-8")
        r = subprocess.run([sys.executable, str(HERE / "evaluate.py"), "--cer-truth", str(d / "t"), "--cer-pred",
                            str(d / "p")], capture_output=True, text=True)
        check("CER mode runs", "Mean CER 0.0%" in r.stdout, r.stdout[-200:])
    print("selftest: all passed" if not FAILS else f"selftest: {len(FAILS)} failed: {FAILS}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
