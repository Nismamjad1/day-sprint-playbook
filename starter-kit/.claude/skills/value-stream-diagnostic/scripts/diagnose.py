#!/usr/bin/env python3
"""Where do the hours and euros go, and which step is the constraint?

Usage:
    python diagnose.py --tasks work/tasks.csv [--roles work/roles.csv] [--process outputs/process]
                       [--fec data/FEC.txt] [--hourly 45] [--out outputs/value-stream] [--claims claims.csv]

--tasks   one row per task: task, role, minutes_low, minutes_high, volume_per_year
          (optional: workflow, error_rate, source). Build it from outputs/01-interviews.csv plus volumes
          counted in the data. A `per_year` column is read as volume_per_year.
--roles   role, fte, gross_salary (yearly, optional), hours_per_fte (default 1607)
--process the folder written by process-miner (adds the wait before each step)
--fec     a French FEC ledger: EBITDA driver tree and Pareto of external spend and suppliers

Loaded hourly cost = gross salary x 1.45 / 1,607 h, unless --hourly is given or the tasks file has hourly_cost.
"""
import argparse
import csv
import sys
from pathlib import Path

import pandas as pd

FR_HOURS = 1607
EMPLOYER_LOAD = 1.45


def read_any(path):
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path)
    raw = path.read_bytes()[:100_000]
    try:
        raw.decode("utf-8")
        enc = "utf-8-sig"
    except UnicodeDecodeError:
        enc = "latin-1"
    head = raw.decode(enc, errors="replace").splitlines()[:10]
    delim = max([";", ",", "\t", "|"], key=lambda d: sum(line.count(d) for line in head))
    return pd.read_csv(path, sep=delim, encoding=enc)


def num(s):
    return pd.to_numeric(s.astype(str).str.replace("\u00a0", "").str.replace(" ", "").str.replace(",", "."),
                         errors="coerce")


def hourly_by_role(roles, default_hourly):
    rates = {}
    if roles is not None and "gross_salary" in roles:
        for r in roles.itertuples():
            if pd.notna(r.gross_salary):
                rates[r.role] = float(r.gross_salary) * EMPLOYER_LOAD / FR_HOURS
    return rates, default_hourly


def pareto(tasks, roles, default_hourly):
    t = tasks.copy()
    if "volume_per_year" not in t and "per_year" in t:
        t["volume_per_year"] = t["per_year"]
    for c in ("minutes_low", "minutes_high", "volume_per_year"):
        t[c] = num(t[c])
    t["minutes_high"] = t["minutes_high"].fillna(t["minutes_low"])
    t["hours_low"] = t["minutes_low"] * t["volume_per_year"] / 60
    t["hours_high"] = t["minutes_high"] * t["volume_per_year"] / 60
    t["hours_base"] = (t["hours_low"] + t["hours_high"]) / 2
    rates, default = hourly_by_role(roles, default_hourly)
    if "hourly_cost" in t:
        t["hourly_cost"] = num(t["hourly_cost"])
    else:
        t["hourly_cost"] = t["role"].map(rates) if "role" in t else float("nan")
    if default is not None:
        t["hourly_cost"] = t["hourly_cost"].fillna(default)
    t["eur_base"] = t["hours_base"] * t["hourly_cost"]
    if "error_rate" in t:
        t["error_rate"] = num(t["error_rate"])
    group = ["task"] + (["workflow"] if "workflow" in t else [])
    agg = {"hours_low": "sum", "hours_high": "sum", "hours_base": "sum", "eur_base": "sum", "volume_per_year": "max"}
    if "role" in t:
        agg["role"] = lambda s: ", ".join(sorted(set(map(str, s.dropna()))))
    p = t.groupby(group, dropna=False).agg(agg).reset_index().sort_values("hours_base", ascending=False)
    total = p["hours_base"].sum()
    p["share"] = p["hours_base"] / total if total else 0
    p["cumulative_share"] = p["share"].cumsum()
    p["class"] = ["A" if c - s < 0.8 else ("B" if c - s < 0.95 else "C") for c, s in zip(p["cumulative_share"], p["share"])]
    return t, p.reset_index(drop=True)


def role_load(t, roles):
    if roles is None or "role" not in t:
        return None
    load = t.groupby("role")["hours_base"].sum()
    r = roles.copy()
    r["hours_per_fte"] = num(r["hours_per_fte"]) if "hours_per_fte" in r else FR_HOURS
    r["hours_per_fte"] = r["hours_per_fte"].fillna(FR_HOURS)
    r["capacity_h"] = num(r["fte"]) * r["hours_per_fte"]
    r["measured_load_h"] = r["role"].map(load).fillna(0)
    r["load_share"] = r["measured_load_h"] / r["capacity_h"]
    return r.sort_values("load_share", ascending=False).reset_index(drop=True)


def process_view(folder):
    folder = Path(folder)
    acts = pd.read_csv(folder / "activities.csv") if (folder / "activities.csv").exists() else None
    edges = pd.read_csv(folder / "edges.csv") if (folder / "edges.csv").exists() else None
    return acts, edges


def fec_tree(path):
    df = read_any(path)
    df.columns = [c.strip() for c in df.columns]
    for c in ("Debit", "Credit"):
        df[c] = num(df[c]).fillna(0)
    acc = df["CompteNum"].astype(str).str.strip()
    df["net_charge"] = df["Debit"] - df["Credit"]      # positive for expenses (class 6)
    df["net_product"] = df["Credit"] - df["Debit"]     # positive for revenue (class 7)

    def s(prefixes, col):
        return float(df.loc[acc.str.match("|".join(f"^{p}" for p in prefixes)), col].sum())

    lines = [
        ("Revenue (70)", s(["70"], "net_product")),
        ("Other operating income (71, 72, 74)", s(["71", "72", "74"], "net_product")),
        ("Purchases and stock change (60)", -s(["60"], "net_charge")),
        ("External charges (61, 62)", -s(["61", "62"], "net_charge")),
        ("Taxes (63)", -s(["63"], "net_charge")),
        ("Staff costs (64)", -s(["64"], "net_charge")),
    ]
    ebitda = sum(v for _, v in lines)
    revenue = lines[0][1]
    tree = pd.DataFrame(lines + [("EBITDA (EBE)", ebitda)], columns=["line", "eur"])
    tree["eur"] = tree["eur"].round(2) + 0.0   # no "-0"
    tree["pct_of_revenue"] = tree["eur"] / revenue if revenue else float("nan")
    ext = df[acc.str.match(r"^6[12]")]
    lib = "CompteLib" if "CompteLib" in df else "CompteNum"
    ext_p = ext.groupby(["CompteNum", lib])["net_charge"].sum().sort_values(ascending=False).reset_index()
    sup = None
    if "CompAuxLib" in df:
        purch = df[acc.str.startswith("401") & df["CompAuxLib"].notna() & (df["CompAuxLib"].astype(str).str.strip() != "")]
        sup = (purch.groupby("CompAuxLib")["Credit"].sum().sort_values(ascending=False).reset_index()
               .rename(columns={"Credit": "invoiced_eur"}))
        tot = sup["invoiced_eur"].sum()
        sup["cumulative_share"] = sup["invoiced_eur"].cumsum() / tot if tot else 0
    return tree, ext_p, sup


def chart(p, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: chart skipped", file=sys.stderr)
        return False
    top = p.head(12)
    fig, ax = plt.subplots(figsize=(8, 4.5))
    x = range(len(top))
    ax.bar(x, top["hours_base"], color="#4C72B0")
    ax.set_ylabel("Hours per year (base case)")
    ax.set_xticks(list(x))
    ax.set_xticklabels([str(t)[:22] for t in top["task"]], rotation=35, ha="right", fontsize=8)
    ax2 = ax.twinx()
    ax2.plot(list(x), top["cumulative_share"] * 100, color="#C44E52", marker="o")
    ax2.axhline(80, color="#999999", linestyle="--", linewidth=0.8)
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("Cumulative share of hours (%)")
    ax.set_title("Where the hours go")
    for spine in ("top",):
        ax.spines[spine].set_visible(False)
        ax2.spines[spine].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return True


def md_table(df, cols, fmt):
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        out.append("| " + " | ".join("" if pd.isna(r[c]) else (fmt[c].format(r[c]) if c in fmt else str(r[c]))
                                     for c in cols) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks")
    ap.add_argument("--roles")
    ap.add_argument("--process")
    ap.add_argument("--fec")
    ap.add_argument("--hourly", type=float, help="loaded € per hour when the role has no salary")
    ap.add_argument("--out", default="outputs/value-stream")
    ap.add_argument("--claims")
    args = ap.parse_args()
    if not (args.tasks or args.process or args.fec):
        sys.exit("Give at least one of --tasks, --process, --fec.")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    L = ["# Value-stream diagnostic", ""]
    claims = []
    roles = read_any(args.roles) if args.roles else None

    if args.tasks:
        t, p = pareto(read_any(args.tasks), roles, args.hourly)
        p.to_csv(out / "pareto.csv", index=False)
        a = p[p["class"] == "A"]
        L += ["## Where the hours go (Pareto)", "",
              f"{len(p)} tasks, **{p['hours_base'].sum():,.0f} hours per year** in the base case "
              f"(range {p['hours_low'].sum():,.0f}–{p['hours_high'].sum():,.0f}). "
              f"**{len(a)} task(s) make up 80% of the hours.**", ""]
        L.append(md_table(p.head(15), ["task", "role", "volume_per_year", "hours_low", "hours_high", "hours_base",
                                       "eur_base", "cumulative_share", "class"],
                          {"volume_per_year": "{:,.0f}", "hours_low": "{:,.0f}", "hours_high": "{:,.0f}",
                           "hours_base": "{:,.0f}", "eur_base": "€{:,.0f}", "cumulative_share": "{:.0%}"}))
        if chart(p, out / "pareto.png"):
            L += ["", "![Pareto](pareto.png)"]
        top = p.iloc[0]
        claims += [("vs_total_hours", round(p["hours_base"].sum()), "hours/year", "Hours per year on the listed tasks"),
                   ("vs_top_task_hours", round(top["hours_base"]), "hours/year", f"Hours per year on {top['task']}"),
                   ("vs_tasks_for_80pct", len(a), "tasks", "Tasks that make up 80% of the hours")]
        if pd.notna(top["eur_base"]):
            claims.append(("vs_top_task_eur", round(top["eur_base"]), "EUR/year", f"Loaded cost per year of {top['task']}"))
        rl = role_load(t, roles)
        if rl is not None:
            rl.to_csv(out / "roles.csv", index=False)
            L += ["", "## Load per role", "",
                  "Measured hours on the listed tasks against the role's yearly capacity. A role above about 85% "
                  "has no slack: work queues in front of it. That is the classic sign of a constraint.", ""]
            L.append(md_table(rl, ["role", "fte", "capacity_h", "measured_load_h", "load_share"],
                              {"capacity_h": "{:,.0f}", "measured_load_h": "{:,.0f}", "load_share": "{:.0%}"}))

    if args.process:
        acts, edges = process_view(args.process)
        if acts is not None:
            wb = acts.dropna(subset=["wait_before_median_h"]).sort_values("wait_before_median_h", ascending=False)
            L += ["", "## The constraint (Theory of Constraints)", "",
                  "The constraint is the step where work queues longest. Speeding up any other step only moves "
                  "the queue. Check the top row against the load per role above.", ""]
            L.append(md_table(wb.head(8), ["activity", "events", "wait_before_median_h", "wait_before_p90_h",
                                           "rework_rate", "resources"],
                              {"wait_before_median_h": "{:.1f}", "wait_before_p90_h": "{:.1f}", "rework_rate": "{:.0%}"}))
            if len(wb):
                c = wb.iloc[0]
                L += ["", f"**Constraint candidate: `{c['activity']}`**, median wait before it "
                          f"{c['wait_before_median_h']:.1f} h (p90 {c['wait_before_p90_h']:.1f} h)."]
                claims.append(("vs_constraint_wait_h", round(c["wait_before_median_h"], 1), "hours",
                               f"Median wait before {c['activity']}"))

    if args.fec:
        tree, ext, sup = fec_tree(args.fec)
        tree.to_csv(out / "ebitda.csv", index=False)
        L += ["", "## EBITDA driver tree (from the ledger)", ""]
        L.append(md_table(tree, ["line", "eur", "pct_of_revenue"], {"eur": "€{:,.0f}", "pct_of_revenue": "{:.1%}"}))
        L += ["", "Every € of hours saved goes to EBITDA only if the time is redeployed or hiring is avoided. "
                  "Say which one on the slide.", "", "### Top external charges (61, 62)", ""]
        L.append(md_table(ext.head(10), list(ext.columns[:2]) + ["net_charge"], {"net_charge": "€{:,.0f}"}))
        if sup is not None and len(sup):
            n80 = int((sup["cumulative_share"] < 0.8).sum() + 1)
            L += ["", f"### Supplier spend: {n80} of {len(sup)} suppliers make up 80%", ""]
            L.append(md_table(sup.head(10), ["CompAuxLib", "invoiced_eur", "cumulative_share"],
                              {"invoiced_eur": "€{:,.0f}", "cumulative_share": "{:.0%}"}))
        eb = tree.set_index("line")["eur"]
        claims += [("vs_revenue", round(eb["Revenue (70)"]), "EUR", "Revenue from the ledger"),
                   ("vs_ebitda", round(eb["EBITDA (EBE)"]), "EUR", "EBITDA (EBE) from the ledger"),
                   ("vs_staff_costs", round(-eb["Staff costs (64)"]), "EUR", "Staff costs from the ledger")]

    L += ["", "## Next", "",
          "1. Take the class A tasks and the constraint candidate to `use-case-ranker`.",
          "2. Work on **one** bottleneck: the one that is both the constraint and high in the Pareto. "
          "Show the next two as a roadmap.", ""]
    (out / "summary.md").write_text("\n".join(L), encoding="utf-8")
    if args.claims and claims:
        new = not Path(args.claims).exists()
        with open(args.claims, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids",
                            "confidence"])
            src = ", ".join(x for x in (args.tasks, args.process, args.fec) if x)
            for cid, val, unit, label in claims:
                w.writerow([cid, val, unit, label, "derived", src, "", "", "", "medium"])
    print(f"Summary -> {out / 'summary.md'}")


if __name__ == "__main__":
    main()
