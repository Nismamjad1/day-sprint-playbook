#!/usr/bin/env python3
"""Check subtitle/text import and output format without a speech model."""
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("tr", HERE / "transcribe.py")
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)

SRT = """1
00:00:01,000 --> 00:00:04,500
Comptable: On passe à peu près 45 minutes par appel de fonds.

2
00:01:02,000 --> 00:01:08,000
Comptable: Je vérifie chaque IBAN à la main dans le fichier de l'an dernier.
"""
VTT = """WEBVTT

00:00:00.000 --> 00:00:03.000
<v Associé>Je valide tout par email, parfois avec deux jours de retard.

01:02:03.000 --> 01:02:05.000
Merci.
"""
TXT = "Analyste: Les relances fournisseurs, c'est deux heures par semaine.\n\nOn ressaisit tout dans Excel.\n"


def main():
    tmp = Path(tempfile.mkdtemp())
    src = tmp / "audio"
    src.mkdir()
    (src / "entretien comptable.srt").write_text(SRT, encoding="utf-8")
    (src / "associe.vtt").write_text(VTT, encoding="utf-8")
    (src / "analyste.txt").write_text(TXT, encoding="utf-8")
    out = tmp / "out"
    r = subprocess.run([sys.executable, str(HERE / "transcribe.py"), str(src), "--out", str(out)], capture_output=True, text=True)
    checks = []
    checks.append(("runs", r.returncode == 0))
    j = json.loads((out / "entretien_comptable.json").read_text(encoding="utf-8"))
    s = j["segments"]
    checks.append(("srt: 2 segments", len(s) == 2))
    checks.append(("srt: speaker kept", s[0]["speaker"] == "Comptable"))
    checks.append(("srt: text without speaker", s[0]["text"].startswith("On passe")))
    checks.append(("srt: start time", abs(s[1]["start"] - 62.0) < 0.01))
    checks.append(("segment id", s[1]["id"] == "entretien_comptable#2"))
    v = json.loads((out / "associe.json").read_text(encoding="utf-8"))["segments"]
    checks.append(("vtt: voice tag speaker", v[0]["speaker"] == "Associé" and v[0]["text"].startswith("Je valide")))
    checks.append(("vtt: hour timestamps", abs(v[1]["start"] - 3723.0) < 0.01))
    md = (out / "associe.md").read_text(encoding="utf-8")
    checks.append(("md: hour clock", "[01:02:03]" in md))
    t = json.loads((out / "analyste.json").read_text(encoding="utf-8"))["segments"]
    checks.append(("txt: 2 lines, speaker on first", len(t) == 2 and t[0]["speaker"] == "Analyste" and t[1]["speaker"] is None))
    checks.append(("low confidence flag", tr.flag({"avg_logprob": -1.4, "no_speech_prob": 0.1}) and
                   not tr.flag({"avg_logprob": -0.3, "no_speech_prob": 0.1})))
    rows = (out / "transcripts.csv").read_text(encoding="utf-8").strip().splitlines()
    checks.append(("csv: 6 segments", len(rows) == 7))
    bad = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(f"{'OK ' if ok else 'BAD'} {n}")
    print("selftest:", "all passed" if not bad else f"{len(bad)} failed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
