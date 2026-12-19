#!/usr/bin/env python3
"""Find and mask personal data in CSV, TXT, MD, JSON and JSONL files. French formats first.

Usage:
    python pii.py mask data/interviews data/clients.csv --out work/masked [--report outputs/pii_report.md]
                       [--names work/names.txt] [--name-columns nom prenom] [--keep iban] [--key work/.pii_key]
    python pii.py check outputs/ work/pitch.md [--names work/names.txt]     # exit 1 if personal data is found

mask   writes masked copies (never touches the originals). The same value always gets the same token,
       across files, so joins still work: "jean.dupont@x.fr" -> "<EMAIL_3f9a1c>" everywhere.
       Tokens come from a secret key in work/.pii_key (created if missing). Keep that file out of git.
check  lists every hit with file, line and type, and exits 1 if there is any. Run it on outputs/ and the pitch
       before anything is shown or shared.

Detected: emails, French phone numbers, IBANs (mod-97 checked; masked IBANs like FR76****1622 are skipped),
French social security numbers (NIR, key checked), card numbers (Luhn checked), names after a title
(M., Mme, Monsieur, Madame, Dr...), names from --names, whole columns named like a person's name,
street addresses, and dates of birth. Company IDs (SIREN, SIRET, VAT) and amounts are left alone.
"""
import argparse
import csv
import hashlib
import hmac
import io
import json
import re
import secrets
import sys
from collections import Counter, defaultdict
from pathlib import Path

TEXT_EXT = {".csv", ".tsv", ".txt", ".md", ".json", ".jsonl", ".srt", ".vtt"}
NAME_COLUMNS = re.compile(r"^(nom|prenom|prénom|name|first_?name|last_?name|full_?name|contact|client_?name|"
                          r"beneficiaire|bénéficiaire|beneficiary|titulaire|holder|interlocuteur|signataire|employe|employé)$", re.I)
TITLE = r"(?:M\.|Mme\.?|Mlle\.?|Monsieur|Madame|Mademoiselle|Me\.?|Maître|Dr\.?|Docteur|Pr\.?|Mr\.?|Mrs\.?|Ms\.?)"
UPPER_WORD = r"[A-ZÀÂÄÇÉÈÊËÎÏÔÖÛÙÜŸ][a-zàâäçéèêëîïôöûùüÿ'\-]+|[A-ZÀÂÄÇÉÈÊËÎÏÔÖÛÙÜŸ]{2,}"
PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?\b")),
    ("NIR", re.compile(r"\b[12][ ]?\d{2}[ ]?(?:0[1-9]|1[0-2]|[2-9]\d)[ ]?(?:\d{2}|2A|2B)[ ]?\d{3}[ ]?\d{3}[ ]?\d{2}\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){12,18}\d\b")),
    ("PHONE", re.compile(r"(?<![\d,.])(?:\+33[ .]?|0033[ .]?|0)[1-9](?:[ .-]?\d{2}){4}(?![\d,])")),
    ("DOB", re.compile(r"(?i)(?:n[ée]e? le|date de naissance|birth ?date|date of birth|DOB)\s*:?\s*\d{1,2}[/.\- ]\d{1,2}[/.\- ]\d{2,4}")),
    ("ADDRESS", re.compile(r"(?i)\b\d{1,4}(?:\s?(?:bis|ter))?,?\s(?:rue|avenue|av\.|boulevard|bd|place|chemin|allée|allee|impasse|"
                           r"quai|route|cours|square|street|road)\s[^\n,;]{2,40}(?:,?\s\d{5}\s[A-Za-zÀ-ÿ\- ]{2,30})?")),
    ("NAME", re.compile(rf"\b{TITLE}\s(?:{UPPER_WORD})(?:[ \-](?:{UPPER_WORD})){{0,2}}")),
]


def iban_ok(s):
    s = s.replace(" ", "")
    if not 15 <= len(s) <= 34 or not s[:2].isalpha():
        return False
    n = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(n) % 97 == 1


def nir_ok(s):
    s = s.replace(" ", "")
    body, key = s[:13], s[13:]
    body = body.replace("2A", "19").replace("2B", "18")
    return body.isdigit() and key.isdigit() and 97 - int(body) % 97 == int(key)


def luhn_ok(s):
    d = [int(c) for c in re.sub(r"\D", "", s)][::-1]
    if not 13 <= len(d) <= 19:
        return False
    return sum(x if i % 2 == 0 else (x * 2 - 9 if x * 2 > 9 else x * 2) for i, x in enumerate(d)) % 10 == 0


VALID = {"IBAN": iban_ok, "NIR": nir_ok, "CARD": luhn_ok}


class Masker:
    def __init__(self, key, names=(), keep=()):
        self.key, self.keep = key, set(k.upper() for k in keep)
        self.counts = Counter()
        self.names = sorted({n.strip() for n in names if len(n.strip()) >= 3}, key=len, reverse=True)
        self.name_re = re.compile(r"\b(?:" + "|".join(map(re.escape, self.names)) + r")\b", re.I) if self.names else None

    def token(self, kind, value):
        norm = re.sub(r"\s+", " ", value.strip().lower())
        return f"<{kind}_{hmac.new(self.key, f'{kind}:{norm}'.encode(), hashlib.sha256).hexdigest()[:6]}>"

    def hits(self, text):
        """[(start, end, kind, value)] without overlaps, first pattern wins."""
        found, taken = [], []
        pats = PATTERNS + ([("NAME", self.name_re)] if self.name_re else [])
        for kind, pat in pats:
            if kind in self.keep:
                continue
            for m in pat.finditer(text):
                v = m.group(0)
                if kind in VALID and not VALID[kind](v):
                    continue
                if kind == "IBAN" and "*" in v:
                    continue
                if kind == "CARD" and len(re.sub(r"\D", "", v)) == 14:
                    continue  # a SIRET (company ID) also passes Luhn
                if any(a < m.end() and m.start() < b for a, b in taken):
                    continue
                taken.append((m.start(), m.end()))
                found.append((m.start(), m.end(), kind, v))
        return sorted(found)

    def mask_text(self, text):
        out, last = [], 0
        for a, b, kind, v in self.hits(text):
            out += [text[last:a], self.token(kind, v)]
            self.counts[kind] += 1
            last = b
        return "".join(out) + text[last:]

    def mask_value(self, v, column=""):
        if isinstance(v, str):
            if column and NAME_COLUMNS.match(column) and v.strip() and "NAME" not in self.keep:
                self.counts["NAME"] += 1
                return self.token("NAME", v)
            return self.mask_text(v)
        if isinstance(v, list):
            return [self.mask_value(x, column) for x in v]
        if isinstance(v, dict):
            return {k: self.mask_value(x, k) for k, x in v.items()}
        return v


def encoding_of(path):
    try:
        path.read_bytes()[:200_000].decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "latin-1"


def mask_file(path, out_path, m, name_columns):
    enc = encoding_of(path)
    text = path.read_text(encoding=enc, errors="replace")
    ext = path.suffix.lower()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    before = sum(m.counts.values())
    cols_masked = []
    if ext in {".csv", ".tsv"} or (ext == ".txt" and text.count(";") + text.count(",") > 2 * max(text.count("\n"), 1)):
        head = text.splitlines()[:20]
        delim = max([";", ",", "\t", "|"], key=lambda d: sum(line.count(d) for line in head))
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        header = rows[0] if rows else []
        forced = {i for i, c in enumerate(header) if NAME_COLUMNS.match(c.strip()) or c.strip() in name_columns}
        cols_masked = [header[i] for i in sorted(forced)]
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=delim, lineterminator="\n")
        w.writerow(header)
        for r in rows[1:]:
            new = []
            for i, v in enumerate(r):
                if i in forced and v.strip():
                    m.counts["NAME"] += 1
                    new.append(m.token("NAME", v))
                else:
                    new.append(m.mask_text(v))
            w.writerow(new)
        out_path.write_text(buf.getvalue(), encoding=enc)
    elif ext == ".jsonl":
        lines = [json.dumps(m.mask_value(json.loads(x)), ensure_ascii=False) if x.strip() else x for x in text.splitlines()]
        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif ext == ".json":
        out_path.write_text(json.dumps(m.mask_value(json.loads(text)), ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        out_path.write_text(m.mask_text(text), encoding=enc)
    return sum(m.counts.values()) - before, cols_masked


def files_under(paths):
    for p in map(Path, paths):
        if p.is_dir():
            yield from (f for f in sorted(p.rglob("*")) if f.is_file() and f.suffix.lower() in TEXT_EXT)
        elif p.is_file():
            yield p


def load_key(path):
    p = Path(path)
    if p.exists():
        return p.read_bytes().strip()
    p.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32).encode()
    p.write_bytes(key)
    print(f"New secret key written to {p}. Keep it out of git and share it only inside the team.", file=sys.stderr)
    return key


def cmd_mask(args):
    names = Path(args.names).read_text(encoding="utf-8").splitlines() if args.names else []
    m = Masker(load_key(args.key), names, args.keep or [])
    out_root, report, jobs = Path(args.out), [], []
    for p in map(Path, args.paths):
        if p.is_dir():
            jobs += [(f, out_root / p.name / f.relative_to(p)) for f in files_under([p])]
        elif p.is_file():
            jobs.append((p, out_root / p.name))
    for f, target in jobs:
        before = Counter(m.counts)
        n, cols = mask_file(f, target, m, set(args.name_columns or []))
        report.append((str(f), str(target), n, dict(m.counts - before), cols))
        print(f"{n:5d} masked  {f} -> {target}")
    L = ["# Personal data masked", "", f"Total: **{sum(m.counts.values())}** values. " +
         ", ".join(f"{k} {v}" for k, v in m.counts.most_common()) + ".", "",
         "| file | masked copy | values masked | by type | name columns |", "|---|---|---|---|---|"]
    L += [f"| `{a}` | `{b}` | {n} | {', '.join(f'{k} {v}' for k, v in c.items())} | {', '.join(cols)} |" for a, b, n, c, cols in report]
    L += ["", "Originals are untouched. The same value always gets the same token, so joins on masked columns still work.",
          "Names are only found after a title, in a name column, or from --names: check a sample by hand."]
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"{sum(m.counts.values())} values masked in {len(report)} files. Report -> {args.report}")


def cmd_check(args):
    names = Path(args.names).read_text(encoding="utf-8").splitlines() if args.names else []
    m = Masker(b"check", names, args.keep or [])
    hits = defaultdict(list)
    for f in files_under(args.paths):
        for i, line in enumerate(f.read_text(encoding=encoding_of(f), errors="replace").splitlines(), 1):
            for a, b, kind, v in m.hits(line):
                hits[str(f)].append((i, kind, v))
    total = sum(len(v) for v in hits.values())
    for f, hs in hits.items():
        for i, kind, v in hs[:20]:
            shown = v if len(v) <= 6 else v[:3] + "…" + v[-2:]
            print(f"PII  {f}:{i}  {kind}  {shown}")
        if len(hs) > 20:
            print(f"     … {len(hs) - 20} more in {f}")
    print(f"{total} personal data value(s) found." + (" Mask them before sharing." if total else " Clean."))
    sys.exit(1 if total else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("mask")
    a.add_argument("paths", nargs="+")
    a.add_argument("--out", default="work/masked")
    a.add_argument("--report", default="outputs/pii_report.md")
    a.add_argument("--key", default="work/.pii_key")
    a.add_argument("--names", help="text file, one person name per line, to mask wherever it appears")
    a.add_argument("--name-columns", nargs="*", help="extra column names to mask as person names")
    a.add_argument("--keep", nargs="*", help="types to leave alone, e.g. IBAN ADDRESS")
    c = sub.add_parser("check")
    c.add_argument("paths", nargs="+")
    c.add_argument("--names")
    c.add_argument("--keep", nargs="*")
    args = ap.parse_args()
    cmd_mask(args) if args.cmd == "mask" else cmd_check(args)


if __name__ == "__main__":
    main()
