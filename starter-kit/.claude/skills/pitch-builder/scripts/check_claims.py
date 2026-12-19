#!/usr/bin/env python3
"""Check that every number on the slides is traced to claims.csv.

Usage:
    python check_claims.py outputs/04-pitch.md claims.csv
    python check_claims.py deck.pptx claims.csv

Checks numbers that carry a unit (€, k€, %, minutes, hours, days, months, cases...).
A number matches a claim when they agree to the precision shown on the slide
(€15k matches 14,639; €14,600 does not match 14,100) and the units agree
(€ needs a claim in EUR, % a share or %, "hours" a claim in hours...). A claim with no unit matches any.
Add <!-- no-claim --> to a line to skip it. Exits 1 if any number is untraced.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

UNIT = (r"(?:k€|m€|€|eur\b|euros?\b|%|min(?:utes?)?\b|h\b|hours?\b|heures?\b|days?\b|jours?\b|"
        r"business days?\b|months?\b|mois\b|weeks?\b|cases?\b|calls?\b|invoices?\b|factures?\b|"
        r"documents?\b|pages?\b|rows?\b|people\b|staff\b|fte\b|x\b)")
NUMBER = r"(\d{1,3}(?:[ ,\u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)\s*([kKmM])?(?![\d])"
PATTERNS = [
    re.compile(r"(€|eur\s?)\s?" + NUMBER, re.I),                      # €14,639 / €15k
    re.compile(NUMBER + r"\s*" + UNIT, re.I),                         # 14 639 € / 45 minutes / 67%
]


def parse_number(text, suffix):
    s = text.replace("\u00a0", " ").replace("\u202f", " ")
    if re.fullmatch(r"\d{1,3}(?:[ ,]\d{3})+(?:\.\d+)?", s):          # 14,639 or 14 639 or 14,639.5
        s = s.replace(" ", "").replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?: \d{3})+,\d+", s):                  # 14 639,50
        s = s.replace(" ", "").replace(",", ".")
    else:
        s = s.replace(" ", "").replace(",", ".")
    value = float(s)
    decimals = len(s.split(".")[1]) if "." in s else 0
    unit = 10 ** -decimals
    mult = {"k": 1e3, "m": 1e6}.get((suffix or "").lower(), 1)
    return value * mult, unit * mult


def read_text(path):
    p = Path(path)
    if p.suffix.lower() == ".pptx":
        from pptx import Presentation
        lines = []
        for i, slide in enumerate(Presentation(p).slides, 1):
            for shape in slide.shapes:
                if shape.has_text_frame:
                    lines += [f"[slide {i}] {para.text}" for para in shape.text_frame.paragraphs if para.text.strip()]
                if getattr(shape, "has_table", False) and shape.has_table:
                    for row in shape.table.rows:
                        lines.append(f"[slide {i}] " + " | ".join(c.text for c in row.cells))
            if slide.has_notes_slide:
                lines += [f"[slide {i} notes] {t}" for t in slide.notes_slide.notes_text_frame.text.splitlines() if t.strip()]
        return lines
    return p.read_text(encoding="utf-8").splitlines()


KINDS = [("money", r"€|\beur|euro"), ("share", r"%|share|percent|pct"), ("hours", r"\bh\b|hour|heure"),
         ("minutes", r"\bmin"), ("days", r"day|jour"), ("months", r"month|mois"), ("weeks", r"week|semaine"),
         ("count", r"case|call|invoice|facture|document|page|row|people|staff|fte|transition|event|task|"
                   r"payment|wire|notice|\bx\b")]


def kind(text):
    """Unit family of a slide number or a claims.csv unit; None when unknown."""
    t = (text or "").lower()
    if not t.strip():
        return None
    for name, pat in KINDS:
        if re.search(pat, t):
            return name
    return None


def load_claims(path):
    claims = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                claims.append((row["id"], float(str(row["value"]).replace(",", ".").replace(" ", "")), row))
            except (ValueError, KeyError):
                continue
    return claims


def find_numbers(line):
    seen = set()
    for pat in PATTERNS:
        for m in pat.finditer(line):
            groups = [g for g in m.groups()]
            num_text, suffix = (groups[1], groups[2]) if pat is PATTERNS[0] else (groups[0], groups[1])
            if m.span() in seen or any(a <= m.start() < b for a, b in seen):
                continue
            seen.add(m.span())
            yield m.group(0).strip(), num_text, suffix


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pitch")
    ap.add_argument("claims")
    args = ap.parse_args()
    claims = load_claims(args.claims)
    rows, untraced = [], 0
    for n, line in enumerate(read_text(args.pitch), 1):
        if "no-claim" in line:
            continue
        for shown, num_text, suffix in find_numbers(line):
            try:
                value, unit = parse_number(num_text, suffix)
            except ValueError:
                continue
            # (value, precision shown): a percentage may be stored as 67 or as 0.67
            candidates = [(value, unit)] + ([(value / 100, unit / 100)] if "%" in shown else [])
            same_value = [(cid, row) for cid, cval, row in claims for v, u in candidates
                          if abs(v - cval) <= max(u / 2, 0.005 * abs(cval))]
            want = kind(shown.replace(num_text, " "))
            fits = [(cid, row) for cid, row in same_value if want is None or kind(row.get("unit")) in (want, None)]
            # several claims can share a value: prefer the one whose id and label share most words with the line
            words = set(re.findall(r"[a-zà-ÿ]{4,}", line.lower()))
            fits.sort(key=lambda c: -len(words & set(re.findall(r"[a-zà-ÿ]{4,}",
                                                                   (c[0] + " " + c[1].get("label", "")).lower().replace("_", " ")))))
            match = fits[0][0] if fits else None
            note = None
            if match is None and same_value:
                note = f"same value as {same_value[0][0]} but the unit differs ({same_value[0][1].get('unit')})"
            untraced += match is None
            rows.append((n, shown, match, note))
    for n, shown, match, note in rows:
        print(f"{'OK      ' if match else 'UNTRACED'} line {n:<4} {shown:<18} "
              f"{match or note or 'add it to claims.csv or remove it'}")
    print(f"\n{len(rows) - untraced}/{len(rows)} numbers traced to {args.claims}.")
    sys.exit(1 if untraced else 0)


if __name__ == "__main__":
    main()
