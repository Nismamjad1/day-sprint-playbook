#!/usr/bin/env python3
"""Self-test for pii.py: French personal data is masked consistently, company data and amounts are not.

Run:  python .claude/skills/pii-guard/scripts/selftest.py
"""
import json
import re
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


def luhn_complete(prefix):
    for last in range(10):
        d = [int(c) for c in prefix + str(last)][::-1]
        if sum(x if i % 2 == 0 else (x * 2 - 9 if x * 2 > 9 else x * 2) for i, x in enumerate(d)) % 10 == 0:
            return prefix + str(last)


NIR_BODY = "1850578006084"
NIR = f"{NIR_BODY}{97 - int(NIR_BODY) % 97:02d}"
SIRET = luhn_complete("7328293200007")           # 14 digits, passes Luhn like a card would
IBAN = "FR76 3000 6000 0112 3456 7890 189"       # valid checksum
BAD_IBAN = "FR76 3000 6000 0112 3456 7890 188"   # one digit off
CARD = "4111 1111 1111 1111"

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    data = d / "data"
    (data / "interviews").mkdir(parents=True)
    (data / "clients.csv").write_text(
        "client_id;nom;email;telephone;iban;siret;montant\n"
        f"C1;Jean Dupont;jean.dupont@example.fr;06 12 34 56 78;{IBAN};{SIRET};1 250,00\n"
        f"C2;Marie Curie;marie@example.org;+33 1 44 55 66 77;{BAD_IBAN};{SIRET};980,50\n", encoding="utf-8")
    (data / "interviews" / "entretien.txt").write_text(
        "Conseiller: J'ai appelé Mme Martin hier, elle habite 12 rue des Lilas, 75011 Paris.\n"
        f"Conseiller: Son numéro de sécu est {NIR} et elle est née le 03/05/1985.\n"
        "Conseiller: Pour Jean Dupont, écrivez à jean.dupont@example.fr.\n"
        f"Conseiller: Carte {CARD}. Le compte masqué FR76****1622 reste tel quel. Montant 1 250,00 euros le 12/03/2026.\n",
        encoding="utf-8")
    with open(data / "emails.jsonl", "w", encoding="utf-8") as f:
        f.write(json.dumps({"from": "jean.dupont@example.fr", "body": "Bonjour, c'est Monsieur Dupont.", "amount": 1250}) + "\n")
    (d / "names.txt").write_text("Jean Dupont\n", encoding="utf-8")

    r = subprocess.run([sys.executable, str(HERE / "pii.py"), "mask", str(data), "--out", str(d / "masked"),
                        "--report", str(d / "report.md"), "--key", str(d / "key"), "--names", str(d / "names.txt")],
                       capture_output=True, text=True)
    check("mask runs", r.returncode == 0, r.stderr[-400:])
    csv_out = (d / "masked" / "data" / "clients.csv").read_text(encoding="utf-8")
    txt_out = (d / "masked" / "data" / "interviews" / "entretien.txt").read_text(encoding="utf-8")
    js_out = json.loads((d / "masked" / "data" / "emails.jsonl").read_text(encoding="utf-8"))
    check("originals untouched", "jean.dupont@example.fr" in (data / "clients.csv").read_text(encoding="utf-8"))
    check("email masked", "@example" not in csv_out + txt_out + json.dumps(js_out), csv_out)
    check("name column masked", "Jean Dupont" not in csv_out and "Marie Curie" not in csv_out, csv_out)
    check("French mobile and +33 numbers masked", "06 12" not in csv_out and "+33" not in csv_out, csv_out)
    check("valid IBAN masked", "3000 6000 0112 3456 7890 189" not in csv_out, csv_out)
    check("IBAN with a bad checksum left alone (not an IBAN)", BAD_IBAN in csv_out, csv_out)
    check("SIRET (company ID) left alone", csv_out.count(SIRET) == 2, csv_out)
    check("amounts left alone", "1 250,00" in csv_out and "980,50" in csv_out and "1 250,00" in txt_out, csv_out + txt_out)
    check("title + name masked (Mme Martin, Monsieur Dupont)", "Martin" not in txt_out and "Monsieur Dupont" not in js_out["body"],
          txt_out)
    check("street address masked", "rue des Lilas" not in txt_out, txt_out)
    check("social security number (NIR) masked", NIR not in txt_out, txt_out)
    check("date of birth masked, other dates kept", "03/05/1985" not in txt_out and "12/03/2026" in txt_out, txt_out)
    check("card number masked", "4111" not in txt_out, txt_out)
    check("masked IBAN FR76****1622 kept", "FR76****1622" in txt_out, txt_out)
    check("names from --names masked in free text", "Pour Jean Dupont" not in txt_out, txt_out)
    tok = re.findall(r"<EMAIL_[0-9a-f]{6}>", csv_out)[0]
    check("same value, same token across files (joins still work)", tok in txt_out and tok == js_out["from"], (tok, js_out))
    check("numbers in JSON kept as numbers", js_out["amount"] == 1250, js_out)
    check("report counts by type", "EMAIL" in (d / "report.md").read_text(encoding="utf-8"))

    r2 = subprocess.run([sys.executable, str(HERE / "pii.py"), "mask", str(data / "clients.csv"), "--out", str(d / "m2"),
                         "--report", str(d / "r2.md"), "--key", str(d / "key")], capture_output=True, text=True)
    check("same key, same tokens on a second run", tok in (d / "m2" / "clients.csv").read_text(encoding="utf-8"))

    c1 = subprocess.run([sys.executable, str(HERE / "pii.py"), "check", str(data)], capture_output=True, text=True)
    check("check finds personal data in the originals (exit 1)", c1.returncode == 1 and "EMAIL" in c1.stdout, c1.stdout[-300:])
    c2 = subprocess.run([sys.executable, str(HERE / "pii.py"), "check", str(d / "masked")], capture_output=True, text=True)
    check("check passes on the masked copies (exit 0)", c2.returncode == 0, c2.stdout[-500:])

print("selftest: all passed" if not FAILED else f"selftest: {FAILED} failed")
sys.exit(1 if FAILED else 0)
