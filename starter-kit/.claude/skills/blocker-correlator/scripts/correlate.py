#!/usr/bin/env python3
"""Check what people say the rules are against what the data shows, and which blockers slow cases down.

Usage:
    python correlate.py --data data/ --rules work/rules.yaml [--table name=path ...]
                        [--cases outputs/process/cases.csv] [--out outputs/blockers] [--claims claims.csv]

Every CSV, Excel, Parquet and JSONL file under --data becomes a DuckDB table named after the file
(lower case, leading numbers dropped: 06_ops_event_log.csv -> ops_event_log). --table adds more,
for example events=outputs/process/events_clean.csv.

Each rule in the YAML file is written once, in SQL:
    id, stated (the rule in the speaker's words), said_by, source (file#line),
    scope_sql (rows the rule applies to), violation_sql (rows that break it),
    optional: kind (rule | blocker | claim), eur_column, case_column, group_by, question.
    kind defaults to blocker for ids starting with B, else rule. A claim is a statement the data should confirm.

With --cases (case_id, throughput_h from process-miner) and a case_column, the script also
compares how long flagged cases take against the others, with a permutation test.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

try:
    import duckdb
    import yaml
except ImportError as e:
    sys.exit(f"Needs duckdb and pyyaml ({e}).")


def table_name(path):
    name = re.sub(r"\W+", "_", Path(path).stem).strip("_").lower()
    name = re.sub(r"^\d+_?", "", name) or "t_" + Path(path).stem
    return name


def load_folder(con, folder, extra):
    loaded = {}
    files = []
    if folder:
        for p in sorted(Path(folder).rglob("*")):
            if p.suffix.lower() in (".csv", ".txt", ".xlsx", ".xls", ".parquet", ".jsonl", ".json") and p.is_file():
                files.append((table_name(p), p))
    for item in extra or []:
        name, _, path = item.partition("=")
        files.append((name, Path(path)))
    for name, p in files:
        ext = p.suffix.lower()
        try:
            if ext in (".xlsx", ".xls"):
                df = pd.read_excel(p)
            elif ext == ".parquet":
                df = pd.read_parquet(p)
            elif ext in (".jsonl", ".json"):
                df = pd.read_json(p, lines=ext == ".jsonl")
            else:
                raw = p.read_bytes()[:100_000]
                try:
                    raw.decode("utf-8")
                    enc = "utf-8-sig"
                except UnicodeDecodeError:
                    enc = "latin-1"
                head = [x for x in raw.decode(enc, errors="replace").splitlines()[:10] if x.strip()]
                delim = max([";", ",", "\t", "|"], key=lambda d: sum(line.count(d) for line in head))
                counts = [line.count(delim) for line in head]
                if ext == ".txt" and (len(head) < 2 or counts[0] < 2
                                      or sum(c == counts[0] for c in counts) < 0.8 * len(counts)):
                    raise ValueError("not a delimited table")
                df = pd.read_csv(p, sep=delim, encoding=enc)
        except Exception:  # a file that is not a table (notes, transcripts, templates) is skipped, not fatal
            print(f"  not a table, skipped: {p}", file=sys.stderr)
            continue
        if df.empty or len(df.columns) < 2:
            continue
        con.register(f"_{name}", df)
        con.execute(f'CREATE OR REPLACE TABLE "{name}" AS SELECT * FROM "_{name}"')
        loaded[name] = (str(p), len(df))
    return loaded


def perm_test(a, b, n=2000, seed=1):
    """Two-sided permutation test on the difference of medians. Returns (difference, p-value)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    obs = np.median(a) - np.median(b)
    pool = np.concatenate([a, b])
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(n):
        rng.shuffle(pool)
        if abs(np.median(pool[:len(a)]) - np.median(pool[len(a):])) >= abs(obs) - 1e-12:
            hits += 1
    return obs, (hits + 1) / (n + 1)


def run_rule(con, rule, cases):
    kind = rule.get("kind") or ("blocker" if str(rule["id"]).upper().startswith("B") else "rule")
    res = {"id": rule["id"], "kind": kind, "stated": rule.get("stated", ""), "said_by": rule.get("said_by", ""),
           "source": rule.get("source", ""), "error": None}
    try:
        viol = con.execute(rule["violation_sql"]).df()
        scope_n = con.execute(f"SELECT COUNT(*) FROM ({rule['scope_sql']})").fetchone()[0] if rule.get("scope_sql") else None
    except Exception as e:
        res["error"] = f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
        return res, None
    res["violations"] = len(viol)
    res["scope"] = scope_n
    res["share"] = len(viol) / scope_n if scope_n else None
    eur = rule.get("eur_column")
    res["eur"] = float(pd.to_numeric(viol[eur], errors="coerce").sum()) if eur and eur in viol else None
    case_col = rule.get("case_column")
    res["examples"] = (viol[case_col].astype(str).head(5).tolist() if case_col and case_col in viol
                       else [str(i) for i in viol.head(5).index])
    gb = rule.get("group_by")
    res["groups"] = viol[gb].value_counts().head(5).to_dict() if gb and gb in viol else None
    res["question"] = rule.get("question")
    res["delay"] = None
    if cases is not None and case_col and case_col in viol and len(viol):
        flagged = set(viol[case_col].astype(str))
        c = cases.dropna(subset=["throughput_h"])
        hit = c[c["case_id"].astype(str).isin(flagged)]["throughput_h"]
        rest = c[~c["case_id"].astype(str).isin(flagged)]["throughput_h"]
        if len(hit) >= 3 and len(rest) >= 3:
            diff, p = perm_test(hit, rest)
            res["delay"] = {"n_hit": len(hit), "n_rest": len(rest), "median_hit_h": float(hit.median()),
                            "median_rest_h": float(rest.median()), "diff_h": float(diff), "p": p}
    return res, viol


def card(r):
    if r["error"]:
        return [f"### {r['id']}: SQL error", "", f"`{r['error']}`", ""]
    L = [f"### {r['id']}: {r['stated']}", "",
         f"- **Said:** \"{r['stated']}\" ({r['said_by'] or 'unknown'}, `{r['source'] or 'no source'}`)"]
    scope = f" of {r['scope']:,} in scope ({r['share']:.0%})" if r["scope"] else ""
    eur = f", €{r['eur']:,.0f} in total" if r["eur"] is not None else ""
    verb = {"rule": "rows break it", "blocker": "cases hit this blocker", "claim": "rows confirm it"}[r["kind"]]
    if r["violations"] == 0:
        none = {"rule": "no row breaks it", "blocker": "no case hits it", "claim": "no row confirms it"}[r["kind"]]
        L.append(f"- **Data:** {none}" + (f" out of {r['scope']:,} in scope." if r["scope"] else "."))
    else:
        L.append(f"- **Data:** **{r['violations']:,} {verb}**{scope}{eur}.")
        L.append(f"- **Examples:** {', '.join(r['examples'])}")
        if r["groups"]:
            L.append("- **Where:** " + ", ".join(f"{k} ({v})" for k, v in r["groups"].items()))
    if r["delay"]:
        d = r["delay"]
        sig = "a real difference" if d["p"] < 0.05 else "could be chance"
        L.append(f"- **Delay:** flagged cases take a median {d['median_hit_h']:.0f} h vs {d['median_rest_h']:.0f} h "
                 f"for the others ({d['diff_h']:+.0f} h, n = {d['n_hit']} vs {d['n_rest']}, permutation p = {d['p']:.3f}: {sig}).")
    if r["violations"] and (r["kind"] == "rule" or r["question"]):
        q = r["question"] or (f"The rule is \"{r['stated']}\", but the data shows {r['violations']} exceptions. "
                              "Is the rule out of date, or are these exceptions approved somewhere we can't see?")
        L.append(f"- **Question for the CEO:** {q}")
    return L + [""]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data")
    ap.add_argument("--rules", required=True)
    ap.add_argument("--table", action="append", help="name=path, extra table to load")
    ap.add_argument("--cases", help="cases.csv from process-miner")
    ap.add_argument("--out", default="outputs/blockers")
    ap.add_argument("--claims")
    args = ap.parse_args()
    con = duckdb.connect()
    loaded = load_folder(con, args.data, args.table)
    if not loaded:
        sys.exit("No tables loaded.")
    rules = yaml.safe_load(Path(args.rules).read_text(encoding="utf-8"))["rules"]
    cases = pd.read_csv(args.cases) if args.cases else None
    out = Path(args.out)
    (out / "violations").mkdir(parents=True, exist_ok=True)
    results = []
    for rule in rules:
        r, viol = run_rule(con, rule, cases)
        results.append(r)
        if viol is not None and len(viol):
            viol.to_csv(out / "violations" / f"{rule['id']}.csv", index=False)
    broken = [r for r in results if not r["error"] and r["violations"] and r["kind"] == "rule"]
    n_rules = sum(r["kind"] == "rule" for r in results)
    L = ["# Stated rules vs the data", "",
         f"{len(results)} statements checked on {len(loaded)} tables. **{len(broken)} of {n_rules} stated rules "
         "don't match the data.** "
         "Each card below is a question for the CEO, not an accusation: often the rule is out of date, "
         "or the exception is approved somewhere the data doesn't show.", "",
         "Tables: " + ", ".join(f"`{k}` ({v[1]:,} rows)" for k, v in loaded.items()), "",
         "## Conflict cards", ""]
    order = {"rule": 0, "claim": 1, "blocker": 2}
    for r in sorted(results, key=lambda x: (order.get(x["kind"], 3), -(x.get("violations") or 0))):
        L += card(r)
    (out / "conflict_cards.md").write_text("\n".join(L), encoding="utf-8")
    summ = pd.DataFrame([{k: r.get(k) for k in ("id", "kind", "stated", "said_by", "source", "scope", "violations", "share",
                                                 "eur", "error")} for r in results])
    summ.to_csv(out / "rules_summary.csv", index=False)
    if args.claims:
        new = not Path(args.claims).exists()
        with open(args.claims, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids",
                            "confidence"])
            for rule, r in zip(rules, results):
                if r["error"]:
                    continue
                w.writerow([f"rule_{r['id']}_violations", r["violations"], "rows", f"Rows breaking: {r['stated']}",
                            "measured", args.rules, " ".join(rule["violation_sql"].split()), "",
                            ";".join(r["examples"]), "high"])
                if r.get("eur"):
                    w.writerow([f"rule_{r['id']}_eur", round(r["eur"], 2), "EUR", f"EUR on rows breaking {r['id']}",
                                "measured", args.rules, f"SELECT SUM({rule.get('eur_column')}) FROM ({' '.join(rule['violation_sql'].split())})",
                                "", ";".join(r["examples"]), "high"])
                if r["delay"]:
                    w.writerow([f"rule_{r['id']}_delay_h", round(r["delay"]["diff_h"], 1), "hours",
                                f"Extra median time for cases flagged by {r['id']}", "measured", args.cases, "", "", "",
                                "high" if r["delay"]["p"] < 0.05 else "low"])
    print(f"{len(broken)} of {n_rules} stated rules don't match the data. Cards -> {out / 'conflict_cards.md'}")
    for r in results:
        if r["error"]:
            print(f"  {r['id']}: {r['error']}", file=sys.stderr)


if __name__ == "__main__":
    main()
