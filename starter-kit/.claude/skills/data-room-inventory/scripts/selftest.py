#!/usr/bin/env python3
"""Self-test for inventory.py on a small mixed data room.

Run:  python .claude/skills/data-room-inventory/scripts/selftest.py
"""
import csv
import json
import shutil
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


def build(root):
    (root / "sub").mkdir(parents=True)
    # French supplier invoices list, Latin-1, ';'
    lines = ["num_facture;fournisseur_id;montant;date"] + [f"F{i:03d};S{i % 8:02d};{100 + i},50;0{1 + i % 9}/03/2026" for i in range(40)]
    (root / "factures.csv").write_bytes("\n".join(lines).encode("latin-1"))
    sup = ["fournisseur_id,raison_sociale,iban"] + [f"S{i:02d},Société {i},FR76{i:023d}" for i in range(10)]
    (root / "fournisseurs.csv").write_text("\n".join(sup), encoding="utf-8")
    shutil.copy(root / "fournisseurs.csv", root / "sub" / "fournisseurs_copy.csv")
    fec = ["JournalCode;JournalLib;EcritureNum;EcritureDate;CompteNum;CompteLib;Debit;Credit",
           "AC;Achats;1;20260301;601000;Achats;100,00;0,00", "AC;Achats;1;20260301;401000;Fournisseurs;0,00;100,00"]
    (root / "FEC_2026.txt").write_text("\n".join(fec), encoding="utf-8")
    (root / "entretien_comptable.txt").write_text(
        "Intervieweur: Comment se passe la saisie des factures ?\n"
        "Comptable: Je reçois les factures par mail et je les saisis dans le logiciel, mais pas toujours le jour même.\n"
        "Comptable: Pour les avoirs, nous devons relancer le fournisseur et cela prend du temps.\n", encoding="utf-8")
    with open(root / "emails.jsonl", "w", encoding="utf-8") as f:
        for i in range(12):
            f.write(json.dumps({"email_id": f"M{i}", "subject": f"Facture F{i:03d}", "num_facture": f"F{i:03d}"}) + "\n")
    (root / "call.mp3").write_bytes(b"ID3" + b"\x00" * 2000)
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    doc = pymupdf.open()
    for _ in range(2):
        page = doc.new_page()
        page.insert_text((72, 72), "FACTURE F001 - Fournisseur S01 - Montant 101,50 EUR - IBAN FR76 0000 0000", fontsize=11)
    doc.save(root / "facture_F001.pdf")
    doc = pymupdf.open()
    doc.new_page()
    doc.save(root / "scan.pdf")


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    build(d / "data")
    out = d / "out"
    r = subprocess.run([sys.executable, str(HERE / "inventory.py"), str(d / "data"), "--out", str(out / "inv.md"),
                        "--csv", str(out / "inv.csv"), "--links", str(out / "links.csv"), "--claims", str(d / "claims.csv")],
                       capture_output=True, text=True)
    check("runs", r.returncode == 0, r.stderr[-500:])
    rows = {x["file"]: x for x in csv.DictReader(open(out / "inv.csv", encoding="utf-8"))}
    links = list(csv.DictReader(open(out / "links.csv", encoding="utf-8")))
    md = (out / "inv.md").read_text(encoding="utf-8")
    check("every file listed", len(rows) == 9, list(rows))
    check("Latin-1 ';' table read with 40 rows", rows["factures.csv"]["kind"] == "table" and rows["factures.csv"]["rows"] == "40",
          rows["factures.csv"])
    check("FEC recognised as a ledger", rows["FEC_2026.txt"]["kind"] == "ledger" and rows["FEC_2026.txt"]["stream"] == "record-to-report",
          rows["FEC_2026.txt"])
    check("interview .txt is notes, in French", rows["entretien_comptable.txt"]["kind"] == "notes"
          and rows["entretien_comptable.txt"]["language"] == "fr", rows["entretien_comptable.txt"])
    check("invoices land in purchase-to-pay", rows["factures.csv"]["stream"] == "purchase-to-pay", rows["factures.csv"]["stream"])
    check("digital PDF: 2 pages with text", rows["facture_F001.pdf"]["kind"] == "pdf" and rows["facture_F001.pdf"]["pages"] == "2",
          rows["facture_F001.pdf"])
    check("blank PDF flagged as a scan needing OCR", rows["scan.pdf"]["kind"] == "scan", rows["scan.pdf"])
    check("audio listed and routed to transcribe-interviews", rows["call.mp3"]["kind"] == "audio" and "transcribe-interviews" in md)
    check("duplicate file found", "same bytes as" in rows["fournisseurs.csv"]["notes"], rows["fournisseurs.csv"]["notes"])
    pair = [l for l in links if {l["left"], l["right"]} == {"factures.csv", "fournisseurs.csv"}]
    check("invoices link to suppliers on fournisseur_id", pair and pair[0]["left_column"] == "fournisseur_id", links)
    check("link coverage: every invoice supplier exists (100%)", pair and "100.0" in (pair[0]["left_found_in_right_pct"],
          pair[0]["right_found_in_left_pct"]), pair)
    em = [l for l in links if "emails.jsonl" in (l["left"], l["right"]) and "factures.csv" in (l["left"], l["right"])]
    check("emails link to invoices on num_facture", bool(em), links)
    check("mermaid diagram written", "```mermaid" in md)
    claims = (d / "claims.csv").read_text(encoding="utf-8")
    check("claims written", "inv_files,9,files" in claims, claims[:300])

print("selftest: all passed" if not FAILED else f"selftest: {FAILED} failed")
sys.exit(1 if FAILED else 0)
