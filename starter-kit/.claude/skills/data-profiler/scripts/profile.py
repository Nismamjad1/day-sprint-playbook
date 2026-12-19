#!/usr/bin/env python3
"""Profile every table in a data folder with DuckDB, read-only.

Usage:
    python profile.py DATA_DIR [--out outputs/01-profile.md] [--json outputs/profile.json]
                      [--claims claims.csv]

Reads CSV/TSV/TXT (UTF-8 or Latin-1, ',' ';' '|' or tab), Excel and Parquet.
Never writes into DATA_DIR.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import duckdb
import pandas as pd

TEXT_EXT = {".csv", ".tsv", ".txt"}
EXCEL_EXT = {".xlsx", ".xlsm", ".xls"}
FEC_COLS = {"journalcode", "ecriturenum", "ecrituredate", "comptenum", "debit", "credit"}
COMMA_NUM = re.compile(r"^-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d+$")
FR_DATE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
FEC_DATE = re.compile(r"^\d{8}$")
ID_NAME = re.compile(r"(num|code|^id|_id|id$|ref|compte|siret|siren|iban|tva|vat|postal|zip)", re.I)
AMOUNT_NAME = re.compile(r"(debit|credit|montant|amount|total|prix|price|solde|balance)", re.I)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def table_name(path, root):
    rel = path.relative_to(root).with_suffix("")
    name = re.sub(r"\W+", "_", str(rel)).strip("_").lower()
    return name if not name[0].isdigit() else "t_" + name


def sniff_encoding(path):
    raw = path.read_bytes()[:200_000]
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "latin-1"


def sniff_delimiter(path, encoding):
    head = path.read_text(encoding=encoding, errors="replace").splitlines()[:20]
    counts = {d: sum(line.count(d) for line in head) for d in [";", ",", "\t", "|"]}
    return max(counts, key=counts.get)


def looks_like_table(path):
    """A .txt file is a table only if its first lines share a delimiter (at least 3 columns)."""
    enc = sniff_encoding(path)
    head = [line for line in path.read_text(encoding=enc, errors="replace").splitlines()[:10] if line.strip()]
    if len(head) < 2:
        return False
    delim = sniff_delimiter(path, enc)
    counts = [line.count(delim) for line in head]
    return counts[0] >= 2 and sum(c == counts[0] for c in counts) >= 0.8 * len(counts)


def count_lines(path, encoding):
    with open(path, encoding=encoding, errors="replace") as f:
        return max(sum(1 for line in f if line.strip()) - 1, 0)


def load(con, path, name):
    """Load one file into DuckDB. Returns (load notes, names of the tables created)."""
    ext = path.suffix.lower()
    rel = os.path.relpath(path)
    notes = {"file": rel if not rel.startswith("..") else str(path), "sha256": sha256(path), "table": name}
    created = [name]
    if ext in TEXT_EXT:
        enc = sniff_encoding(path)
        delim = sniff_delimiter(path, enc)
        notes.update(encoding=enc, delimiter=delim)
        df = pd.read_csv(path, sep=delim, encoding=enc, dtype=str, keep_default_na=False,
                         na_values=[""], on_bad_lines="skip", engine="python")
        notes["lines_in_file"] = count_lines(path, enc)
        notes["rows_skipped"] = max(notes["lines_in_file"] - len(df), 0)
        con.register(f"{name}__raw", df)
        con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM "{name}__raw"')
    elif ext in EXCEL_EXT:
        sheets = pd.read_excel(path, sheet_name=None, dtype=str)
        first = True
        for sheet, df in sheets.items():
            tname = name if first else f"{name}__{re.sub(r'\W+', '_', sheet).lower()}"
            con.register(f"{tname}__raw", df)
            con.execute(f'CREATE TABLE "{tname}" AS SELECT * FROM "{tname}__raw"')
            if not first:
                created.append(tname)
            first = False
        notes["sheets"] = list(sheets)
    elif ext == ".parquet":
        con.execute(f"CREATE VIEW \"{name}\" AS SELECT * FROM read_parquet('{path}')")
    else:
        return None, []
    return notes, created


def to_number(series):
    """Parse numbers, including French style '1 234,56' and '1.234,56'."""
    s = series.dropna().astype(str).str.strip().str.replace(r"[ \u00a0\u202f]", "", regex=True)
    if len(s) and s.str.match(COMMA_NUM.pattern).mean() > 0.5:
        s = s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    return pd.to_numeric(s, errors="coerce")


def profile_column(series, name=""):
    n = len(series)
    non_null = series.dropna()
    non_null = non_null[non_null.astype(str).str.strip() != ""]
    out = {
        "null_pct": round(100 * (1 - len(non_null) / n), 1) if n else 0.0,
        "distinct": int(non_null.nunique()),
        "sample": [str(v) for v in non_null.drop_duplicates().head(3)],
    }
    text = non_null.astype(str).str.strip()
    if ID_NAME.search(name) and not AMOUNT_NAME.search(name):
        out["kind"] = "identifier"
        return out
    if len(text):
        if text.str.match(FR_DATE.pattern).mean() > 0.9:
            d = pd.to_datetime(text, format="%d/%m/%Y", errors="coerce")
            out.update(kind="date (dd/mm/yyyy)", min=str(d.min().date()), max=str(d.max().date()))
            return out
        if text.str.match(FEC_DATE.pattern).mean() > 0.9:
            d = pd.to_datetime(text, format="%Y%m%d", errors="coerce")
            if d.notna().mean() > 0.9:
                out.update(kind="date (yyyymmdd)", min=str(d.min().date()), max=str(d.max().date()))
                return out
        iso = pd.to_datetime(text, errors="coerce", format="ISO8601")
        if iso.notna().mean() > 0.9:
            out.update(kind="date (ISO)", min=str(iso.min()), max=str(iso.max()))
            return out
        nums = to_number(text)
        if nums.notna().mean() > 0.95:
            comma = text.str.contains(",").mean() > 0.5
            out.update(kind="number (comma decimal)" if comma else "number",
                       min=float(nums.min()), max=float(nums.max()), sum=round(float(nums.sum()), 2))
            return out
    out["kind"] = "text"
    return out


def fec_tieout(df):
    cols = {c.lower(): c for c in df.columns}
    if not FEC_COLS.issubset(cols):
        return None
    debit = to_number(df[cols["debit"]].fillna("0")).fillna(0)
    credit = to_number(df[cols["credit"]].fillna("0")).fillna(0)
    entries = pd.DataFrame({"num": df[cols["ecriturenum"]], "journal": df[cols["journalcode"]],
                            "d": debit, "c": credit}).groupby(["journal", "num"]).sum()
    unbalanced = entries[(entries.d - entries.c).abs() > 0.01]
    return {
        "total_debit": round(float(debit.sum()), 2),
        "total_credit": round(float(credit.sum()), 2),
        "balanced": abs(float(debit.sum() - credit.sum())) <= 0.01,
        "entries": int(len(entries)),
        "unbalanced_entries": int(len(unbalanced)),
        "unbalanced_examples": [f"{j}/{n}" for j, n in list(unbalanced.index)[:5]],
    }


def profile_table(con, name):
    df = con.execute(f'SELECT * FROM "{name}"').df()
    rows = len(df)
    columns = {c: profile_column(df[c], c) for c in df.columns}
    keys = [c for c, p in columns.items() if rows and p["distinct"] == rows and p["null_pct"] == 0]
    return {
        "rows": rows,
        "columns": columns,
        "candidate_keys": keys,
        "duplicate_rows": int(df.duplicated().sum()),
        "fec": fec_tieout(df),
    }, df


def join_coverage(frames):
    """For columns with the same name in two tables, share of left values found in right."""
    out = []
    names = list(frames)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared = {c.lower() for c in frames[a].columns} & {c.lower() for c in frames[b].columns}
            for col in sorted(shared):
                ca = next(c for c in frames[a].columns if c.lower() == col)
                cb = next(c for c in frames[b].columns if c.lower() == col)
                left = set(frames[a][ca].dropna().astype(str).str.strip())
                right = set(frames[b][cb].dropna().astype(str).str.strip())
                if not left or not right:
                    continue
                out.append({"left": a, "right": b, "column": col,
                            "left_in_right_pct": round(100 * len(left & right) / len(left), 1),
                            "right_in_left_pct": round(100 * len(left & right) / len(right), 1)})
    return out


def write_markdown(path, loads, profiles, joins):
    lines = ["# Data profile", "", "| Table | File | Rows | Columns | Duplicate rows | Candidate keys | Notes |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for t, p in profiles.items():
        n = loads.get(t, {})
        notes = []
        if n.get("encoding") == "latin-1":
            notes.append("Latin-1")
        if n.get("delimiter") and n["delimiter"] != ",":
            notes.append(f"sep '{n['delimiter']}'")
        if n.get("rows_skipped"):
            notes.append(f"{n['rows_skipped']} bad rows skipped")
        if p["fec"]:
            notes.append("FEC ledger")
        lines.append(f"| `{t}` | {Path(n.get('file', '')).name} | {p['rows']:,} | {len(p['columns'])} | "
                     f"{p['duplicate_rows']:,} | {', '.join(p['candidate_keys'][:3]) or 'none'} | {'; '.join(notes)} |")
    for t, p in profiles.items():
        lines += ["", f"## `{t}`", "", "| Column | Kind | Null % | Distinct | Range or sum | Sample |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for c, cp in p["columns"].items():
            rng = ""
            if "min" in cp:
                rng = f"{cp['min']} to {cp['max']}"
            if "sum" in cp:
                rng += f" (sum {cp['sum']:,})"
            sample = ", ".join(s[:25] for s in cp["sample"])
            lines.append(f"| {c} | {cp['kind']} | {cp['null_pct']} | {cp['distinct']:,} | {rng} | {sample} |")
        if p["fec"]:
            f = p["fec"]
            lines += ["", f"**Ledger tie-out:** debit {f['total_debit']:,} vs credit {f['total_credit']:,} "
                          f"({'balanced' if f['balanced'] else 'NOT balanced'}). "
                          f"{f['unbalanced_entries']} of {f['entries']:,} entries don't balance"
                          + (f", for example {', '.join(f['unbalanced_examples'])}." if f["unbalanced_entries"] else ".")]
    if joins:
        lines += ["", "## Join coverage (same column name in two tables)", "",
                  "| Left | Right | Column | Left found in right | Right found in left |", "| --- | --- | --- | --- | --- |"]
        for j in sorted(joins, key=lambda x: x["left_in_right_pct"]):
            lines.append(f"| `{j['left']}` | `{j['right']}` | {j['column']} | {j['left_in_right_pct']}% | {j['right_in_left_pct']}% |")
    lines += ["", "Low join coverage can mean IDs were hashed differently per file during anonymisation. "
                  "Check before trusting any join."]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def append_claims(path, loads, profiles):
    new = not Path(path).exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids", "confidence"])
        for t, p in profiles.items():
            n = loads.get(t, {})
            w.writerow([f"rows_{t}", p["rows"], "rows", f"Rows in {t}", "measured", n.get("file", ""),
                        f'SELECT COUNT(*) FROM "{t}"', n.get("sha256", ""), "", "high"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data_dir")
    ap.add_argument("--out", default="outputs/01-profile.md")
    ap.add_argument("--json", default="outputs/profile.json")
    ap.add_argument("--claims", help="append row counts to this claims.csv")
    args = ap.parse_args()

    root = Path(args.data_dir).resolve()
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_EXT | EXCEL_EXT | {".parquet"})
    not_tables = [p for p in files if p.suffix.lower() == ".txt" and not looks_like_table(p)]
    for p in not_tables:
        print(f"not a table, skipped: {p.relative_to(root)} (notes or transcript?)", file=sys.stderr)
    files = [p for p in files if p not in not_tables]
    if not files:
        sys.exit(f"No tables found in {root}")

    con = duckdb.connect(":memory:")
    loads, profiles, frames = {}, {}, {}
    for path in files:
        name = table_name(path, root)
        try:
            notes, created = load(con, path, name)
        except Exception as e:  # keep going, report the file
            print(f"SKIPPED {path.name}: {e}", file=sys.stderr)
            continue
        for t in created:
            loads[t] = notes
            profiles[t], frames[t] = profile_table(con, t)

    joins = join_coverage(frames)
    write_markdown(args.out, loads, profiles, joins)
    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps({"loads": loads, "tables": profiles, "joins": joins},
                                          indent=2, default=str), encoding="utf-8")
    if args.claims:
        append_claims(args.claims, loads, profiles)
    print(f"Profiled {len(profiles)} tables -> {args.out}")


if __name__ == "__main__":
    main()
