#!/usr/bin/env python3
"""Rule-based leakage and fraud scan on a table of invoices, payments or wires.

Usage:
    python scan.py data/payments.csv [--amount COL --date COL --party COL --ref COL --po COL --iban COL]
                   [--window 30] [--out outputs/anomalies] [--claims claims.csv]

Checks: exact duplicates, possible duplicate payments (same party and amount within N days, or same
normalised reference), missing PO, amount outliers per party (robust z-score), round amounts,
weekend and French public-holiday dates, more than one IBAN per party, invalid IBAN checksum,
and Benford first-digit fit when there are 300+ amounts. Columns are guessed from their names.
Every flag lists the row numbers in the file, so a person can check it. Flags are leads, not findings.
"""
import argparse
import csv
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

GUESS = {
    "amount": r"(montant|amount|ttc|total|value|valeur|somme|debit)",
    "date": r"(date|dt_|jour|posted|paid|paiement)",
    "party": r"(fournisseur|supplier|vendor|tiers|beneficiar|bénéficiaire|counterparty|client|gp|fund|fonds|payee)",
    "ref": r"(facture|invoice|ref|numero|numéro|piece|pièce|n°|num)",
    "po": r"(\bpo\b|po_|commande|purchase.?order|bon)",
    "iban": r"(iban)",
}


def read_table(path):
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path, dtype=str)
    raw = path.read_bytes()[:200_000]
    try:
        raw.decode("utf-8")
        enc = "utf-8-sig"
    except UnicodeDecodeError:
        enc = "latin-1"
    head = raw.decode(enc, errors="replace").splitlines()[:20]
    delim = max([";", ",", "\t", "|"], key=lambda d: sum(line.count(d) for line in head))
    return pd.read_csv(path, sep=delim, encoding=enc, dtype=str, keep_default_na=False, na_values=[""])


def to_amount(s):
    s = s.astype("string").str.replace("\u00a0", "").str.replace("\u202f", "").str.replace(" ", "")
    s = s.str.replace("€", "", regex=False)
    both = s.str.contains(",", na=False) & s.str.contains(r"\.", na=False)
    s = s.where(~both, s.str.replace(".", "", regex=False))
    return pd.to_numeric(s.str.replace(",", ".", regex=False), errors="coerce")


def to_date(s):
    iso = pd.to_datetime(s, errors="coerce", format="ISO8601")
    fr = pd.to_datetime(s, errors="coerce", format="mixed", dayfirst=True)
    return iso if iso.notna().sum() >= fr.notna().sum() else fr


def guess(df, given):
    cols, used = dict(given), {v for v in given.values() if v}
    for key, pat in GUESS.items():
        if cols.get(key):
            continue
        for c in df.columns:
            if c not in used and re.search(pat, str(c), re.I):
                if key == "amount" and to_amount(df[c]).notna().mean() < 0.8:
                    continue
                if key == "date" and to_date(df[c]).notna().mean() < 0.8:
                    continue
                cols[key] = c
                used.add(c)
                break
    if not cols.get("amount"):
        sys.exit(f"No amount column found. Columns: {list(df.columns)}. Use --amount.")
    return cols


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    return date(y, (h + l_ - 7 * m + 114) // 31, (h + l_ - 7 * m + 114) % 31 + 1)


def fr_holidays(years):
    out = set()
    for y in years:
        e = easter(y)
        out |= {date(y, 1, 1), e + timedelta(1), date(y, 5, 1), date(y, 5, 8), e + timedelta(39), e + timedelta(50),
                date(y, 7, 14), date(y, 8, 15), date(y, 11, 1), date(y, 11, 11), date(y, 12, 25)}
    return out


def iban_ok(iban):
    s = re.sub(r"\s", "", str(iban)).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        return None if "*" in s else False   # masked IBANs can't be checked
    s = s[4:] + s[:4]
    return int("".join(str(int(ch, 36)) for ch in s)) % 97 == 1


def norm_ref(s):
    return s.astype("string").str.upper().str.replace(r"[^A-Z0-9]", "", regex=True).str.lstrip("0")


def scan(df, cols, window=30):
    d = pd.DataFrame({"row": np.arange(len(df)) + 2})
    d["amount"] = to_amount(df[cols["amount"]])
    for k in ("party", "ref", "po", "iban"):
        d[k] = df[cols[k]].astype("string").str.strip() if cols.get(k) else pd.NA
    d["date"] = to_date(df[cols["date"]]) if cols.get("date") else pd.NaT
    flags = []

    def add(check, rows, detail, at_stake=0.0):
        for r in rows:
            flags.append({"check": check, "row": int(r), "detail": detail(r) if callable(detail) else detail,
                          "eur_at_stake": at_stake(r) if callable(at_stake) else at_stake})

    amt = dict(zip(d["row"], d["amount"]))
    exact = df.duplicated(keep="first")
    add("exact duplicate row", d.loc[exact.values, "row"], "same values as an earlier row", lambda r: amt[r])

    if cols.get("party"):
        g = d.dropna(subset=["party", "amount"]).sort_values(["party", "amount", "date"])
        same = g.duplicated(["party", "amount"], keep=False)
        for _, grp in g[same & ~exact.reindex(g.index).fillna(False).values].groupby(["party", "amount"]):
            grp = grp.sort_values("date")
            first = grp.iloc[0]
            for _, r in grp.iloc[1:].iterrows():
                gap = (r["date"] - first["date"]).days if pd.notna(r["date"]) and pd.notna(first["date"]) else None
                if gap is None or gap <= window:
                    flags.append({"check": "possible duplicate payment", "row": int(r["row"]),
                                  "detail": f"same party and amount as row {int(first['row'])}"
                                            + (f", {gap} days apart" if gap is not None else ""),
                                  "eur_at_stake": float(r["amount"])})
    if cols.get("ref"):
        nr = norm_ref(d["ref"])
        key = (d["party"].fillna("") + "|" + nr) if cols.get("party") else nr
        dup_ref = key.duplicated(keep="first") & nr.notna() & (nr != "") & ~exact.values
        firsts = {k: r for k, r in zip(key[~key.duplicated(keep="first")], d["row"][~key.duplicated(keep="first")])}
        add("same reference twice", d.loc[dup_ref, "row"],
            lambda r: f"reference also on row {firsts[key[d['row'] == r].iloc[0]]}", lambda r: amt[r])
    if cols.get("po"):
        miss = d["po"].isna() | (d["po"] == "")
        add("missing PO", d.loc[miss, "row"], "no purchase order number", lambda r: amt[r])
    if cols.get("party"):
        for party, grp in d.dropna(subset=["amount"]).groupby("party"):
            if len(grp) < 5:
                continue
            med = grp["amount"].median()
            mad = (grp["amount"] - med).abs().median()
            if mad == 0:
                continue
            z = 0.6745 * (grp["amount"] - med) / mad
            out = grp[(z.abs() > 3.5) & (grp["amount"] > 3 * med)]
            add("amount outlier for this party", out["row"],
                lambda r, med=med: f"{amt[r]:,.2f} vs usual {med:,.2f}", lambda r: amt[r])
    rnd = d["amount"].notna() & (d["amount"] >= 1000) & (d["amount"] % 1000 == 0)
    add("round amount", d.loc[rnd, "row"], "multiple of 1,000", 0.0)
    if cols.get("date"):
        years = sorted({t.year for t in d["date"].dropna()})
        hol = fr_holidays(years)
        wk = d["date"].notna() & ((d["date"].dt.day_of_week >= 5) | d["date"].dt.date.isin(hol))
        add("weekend or public holiday", d.loc[wk, "row"], lambda r: f"{d.loc[d['row'] == r, 'date'].iloc[0]:%a %d/%m/%Y}", 0.0)
    if cols.get("iban") and cols.get("party"):
        nib = d.dropna(subset=["iban", "party"]).assign(ib=lambda x: x["iban"].str.replace(r"\s", "", regex=True).str.upper())
        for party, grp in nib.groupby("party"):
            if grp["ib"].nunique() > 1:
                first_ib = grp.sort_values("date")["ib"].iloc[0] if grp["date"].notna().any() else grp["ib"].iloc[0]
                changed = grp[grp["ib"] != first_ib]
                add("IBAN differs from this party's first IBAN", changed["row"],
                    lambda r, p=party: f"{p}: {grp['ib'].nunique()} IBANs used", lambda r: amt[r])
        bad = [r for r, ib in zip(d["row"], d["iban"]) if pd.notna(ib) and iban_ok(ib) is False]
        add("IBAN checksum invalid", bad, "fails the mod-97 check", lambda r: amt[r])
    benford = None
    pos = d["amount"].dropna()
    pos = pos[pos >= 10]
    if len(pos) >= 300:
        first = pos.astype(str).str.lstrip("0.").str[0].astype(int)
        obs = first.value_counts(normalize=True).reindex(range(1, 10), fill_value=0)
        exp = pd.Series([np.log10(1 + 1 / k) for k in range(1, 10)], index=range(1, 10))
        mad_b = float((obs - exp).abs().mean())
        verdict = ("close" if mad_b < 0.006 else "acceptable" if mad_b < 0.012 else "marginal" if mad_b < 0.015
                   else "does not fit")
        benford = {"n": len(pos), "mad": mad_b, "verdict": verdict, "observed": obs, "expected": exp}
    return pd.DataFrame(flags, columns=["check", "row", "detail", "eur_at_stake"]), benford, d


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("table")
    for k in GUESS:
        ap.add_argument(f"--{k}")
    ap.add_argument("--window", type=int, default=30, help="days for the duplicate-payment check")
    ap.add_argument("--out", default="outputs/anomalies")
    ap.add_argument("--claims")
    args = ap.parse_args()
    df = read_table(args.table)
    cols = guess(df, {k: getattr(args, k) for k in GUESS})
    flags, benford, d = scan(df, cols, args.window)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    flags.to_csv(out / "flags.csv", index=False)
    summ = (flags.groupby("check").agg(rows=("row", "nunique"), eur_at_stake=("eur_at_stake", "sum"))
            .reset_index().sort_values("eur_at_stake", ascending=False))
    L = [f"# Anomaly scan: {Path(args.table).name}", "",
         f"- {len(df):,} rows. Columns used: " + ", ".join(f"{k} = `{v}`" for k, v in cols.items() if v) + ". **Check this.**",
         f"- Total amount: €{d['amount'].sum():,.2f}. {d['amount'].isna().sum()} amounts could not be read.", "",
         "| check | rows | € at stake |", "|---|---|---|"]
    for r in summ.itertuples():
        L.append(f"| {r.check} | {r.rows} | €{r.eur_at_stake:,.2f} |")
    if benford:
        L += ["", f"**Benford first digit:** {benford['verdict']} (MAD {benford['mad']:.4f}, n = {benford['n']}). "
                  "A poor fit is a reason to look closer, never proof."]
    L += ["", "## Examples to check by hand", ""]
    for check, grp in flags.groupby("check"):
        L.append(f"- **{check}:** " + "; ".join(f"row {r.row} ({r.detail})" for r in grp.head(3).itertuples()))
    L += ["", "## Before quoting", "",
          "- **€ at stake is an upper bound.** Check 10 flags by hand and multiply by the share that is real "
          "(match precision). Quote that number, with the sample size.",
          "- Round amounts and weekend dates are normal for some flows (rent, salaries, batch runs). "
          "Only quote them with a reason.", ""]
    (out / "summary.md").write_text("\n".join(L), encoding="utf-8")
    if args.claims:
        new = not Path(args.claims).exists()
        with open(args.claims, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids",
                            "confidence"])
            for r in summ.itertuples():
                rows = ";".join(map(str, sorted(flags.loc[flags["check"] == r.check, "row"].unique())[:50]))
                slug = re.sub(r"\W+", "_", r.check).strip("_")
                w.writerow([f"anom_{slug}_rows", r.rows, "rows", f"Rows flagged: {r.check}", "measured", args.table,
                            "", "", rows, "low"])
    print(f"{len(flags)} flags on {flags['row'].nunique() if len(flags) else 0} rows. Summary -> {out / 'summary.md'}")


if __name__ == "__main__":
    main()
