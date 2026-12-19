#!/usr/bin/env python3
"""Check French duration parsing, row extraction and quote verification (no model needed)."""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("tt", HERE / "to_table.py")
tt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tt)

CASES = {
    "On passe à peu près 45 minutes par appel de fonds.": (36, 54),
    "Ça me prend entre 30 et 45 minutes.": (30, 45),
    "Les relances, c'est deux heures par semaine.": (120, 120),
    "Il faut 1h30 pour le rapprochement.": (90, 90),
    "Une demi-heure chaque matin.": (30, 30),
    "Je valide tout par email.": None,
}


def main():
    checks = []
    for text, want in CASES.items():
        got = tt.parse_minutes(text)
        checks.append((f"minutes: {text[:40]}", got == want or (got and want and abs(got[0] - want[0]) < 0.01 and abs(got[1] - want[1]) < 0.01)))
    checks.append(("frequency per week", tt.parse_frequency("deux heures par semaine") == ("semaine", 47)))
    checks.append(("frequency daily", tt.parse_frequency("c'est quotidien")[1] == 220))

    tmp = Path(tempfile.mkdtemp())
    seg = [{"id": "entretien#1", "speaker": "Comptable", "text": "On passe à peu près 45 minutes par appel de fonds. Je vérifie chaque IBAN à la main dans Excel."},
           {"id": "entretien#2", "speaker": "Comptable", "text": "Le reste va bien."}]
    (tmp / "entretien.json").write_text(json.dumps({"segments": seg}), encoding="utf-8")
    sources = list(tt.load_sources(tmp))
    rows = tt.rule_rows(sources)
    checks.append(("2 rows from rules", len(rows) == 2))
    checks.append(("tool found", rows[1]["tool"] == "excel"))
    checks.append(("pain found", rows[1]["pain_point"] == "à la main"))
    fake = rows + [{"segment_id": "entretien#1", "quote": "Nous perdons dix heures par semaine sur les IBAN."}]
    kept, dropped = tt.verify_quotes(fake, sources)
    checks.append(("invented quote dropped", len(dropped) == 1 and len(kept) == 2))
    checks.append(("quote match ignores spacing and apostrophes",
                   tt.verify_quotes([{"segment_id": "x", "quote": "on passe  à peu près 45 minutes"}], sources)[0] != []))
    bad = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(f"{'OK ' if ok else 'BAD'} {n}")
    print("selftest:", "all passed" if not bad else f"{len(bad)} failed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
