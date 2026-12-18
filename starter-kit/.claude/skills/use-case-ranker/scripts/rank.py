#!/usr/bin/env python3
"""Score candidate agents on the five levers with low, base and high cases.

Usage:
    python rank.py candidates.yaml [--out outputs/02-ranking.md] [--chart outputs/02-ranking.png]
                   [--claims claims.csv]
"""
import argparse
import csv
import sys
from pathlib import Path

import yaml

CASES = ("low", "base", "high")


def triple(value, name):
    if isinstance(value, (int, float)):
        return [value] * 3
    if isinstance(value, list) and len(value) == 3:
        return value
    sys.exit(f"'{name}' must be a number or a [low, base, high] list, got {value!r}")


def get(block, key, i, default=0):
    if not block or key not in block:
        return default
    return triple(block[key], key)[i]


def score_case(c, s, i):
    """Return the lever breakdown for case i (0=low, 1=base, 2=high)."""
    hourly = triple(s["gross_salary_eur"], "gross_salary_eur")[i] * s.get("load_factor", 1.45) / s.get("hours_per_year", 1607)
    volume = triple(c["volume_per_year"], "volume_per_year")[i]
    lab = c.get("labour")
    minutes = get(lab, "minutes_per_case", i)
    saved_h = volume * minutes * get(lab, "automation_share", i) / 60
    review_h = volume * get(lab, "review_minutes_per_case", i) / 60
    labour = (saved_h - review_h) * hourly

    costs = get(c.get("costs"), "eur_per_year", i)
    d = c.get("delays")
    delays = get(d, "cash_freed_eur", i) * s.get("cost_of_capital", 0.06) + get(d, "penalties_avoided_eur", i) + get(d, "revenue_eur", i)
    e = c.get("errors")
    errors = get(e, "errors_per_year", i) * get(e, "cost_per_error_eur", i) * get(e, "reduction", i)

    t = c.get("throughput") or {}
    extra = get(t, "extra_cases_per_year", i)
    capacity_h = extra * minutes / 60
    throughput = capacity_h * hourly if t.get("hire_avoided") else 0.0

    run = volume * triple(c.get("run_cost_per_case_eur", 0), "run_cost_per_case_eur")[i]
    net = labour + costs + delays + errors + throughput - run
    ramp = s.get("ramp", [1] * 12)
    year1 = net / 12 * sum(ramp[:12])
    build = triple(c.get("build_cost_eur", 0), "build_cost_eur")[i]
    payback = build / (net / 12) if net > 0 else None
    return {
        "labour": labour, "costs": costs, "delays": delays, "errors": errors, "throughput": throughput,
        "run_cost": run, "net": net, "year1": year1, "payback_months": payback,
        "hours_saved": saved_h - review_h, "capacity_hours": capacity_h, "hourly": hourly,
    }


def automation_potential(steps):
    if not steps:
        return None
    total = sum(steps.values())
    return (steps.get("code", 0) + steps.get("model", 0)) / total if total else None


def eur(x):
    return "n/a" if x is None else f"€{x:,.0f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("candidates")
    ap.add_argument("--out", default="outputs/02-ranking.md")
    ap.add_argument("--chart", default="outputs/02-ranking.png")
    ap.add_argument("--claims", help="append base-case figures to this claims.csv")
    args = ap.parse_args()

    spec = yaml.safe_load(Path(args.candidates).read_text(encoding="utf-8"))
    s, cands = spec["settings"], spec["candidates"]
    rows = []
    for c in cands:
        cases = {name: score_case(c, s, i) for i, name in enumerate(CASES)}
        feas, blast = c.get("feasibility", 3), c.get("blast_radius", 3)
        score = cases["base"]["net"] * feas / 5 * (6 - blast) / 5
        rows.append({"c": c, "cases": cases, "score": score, "auto": automation_potential(c.get("steps"))})
    rows.sort(key=lambda r: r["score"], reverse=True)

    L = ["# Candidate agents ranked", "",
         "Score = base-case net € per year × feasibility/5 × (6 − blast radius)/5. Ties go to the smaller blast radius.", "",
         "| Rank | Candidate | Net € per year (low / base / high) | Year 1 (base, with ramp) | Payback (base) | Feasibility | Blast radius | Code + model steps | Score |",
         "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for n, r in enumerate(rows, 1):
        k = r["cases"]
        pb = k["base"]["payback_months"]
        L.append(f"| {n} | {r['c']['name']} | {eur(k['low']['net'])} / {eur(k['base']['net'])} / {eur(k['high']['net'])} | "
                 f"{eur(k['base']['year1'])} | {'n/a' if pb is None else f'{pb:.1f} months'} | {r['c'].get('feasibility', 3)} | "
                 f"{r['c'].get('blast_radius', 3)} | {'n/a' if r['auto'] is None else f'{r['auto']:.0%}'} | {eur(r['score'])} |")
    for r in rows:
        b = r["cases"]["base"]
        L += ["", f"## {r['c']['name']}: base case by lever", "",
              "| Lever | € per year | How it was computed |", "| --- | --- | --- |",
              f"| Labour hours | {eur(b['labour'])} | {b['hours_saved']:,.0f} net hours × €{b['hourly']:.2f} loaded hourly cost (review time already taken off) |",
              f"| Costs | {eur(b['costs'])} | € recovered or avoided per year |",
              f"| Delays | {eur(b['delays'])} | cash freed × cost of capital + penalties avoided + revenue no longer lost |",
              f"| Errors | {eur(b['errors'])} | errors per year × cost per error × reduction |",
              f"| Throughput | {eur(b['throughput'])} | {b['capacity_hours']:,.0f} hours of capacity" +
              (" (counted as €: a hire is avoided)" if (r['c'].get('throughput') or {}).get('hire_avoided') else " (shown as capacity, not cash)") + " |",
              f"| Run cost | −{eur(b['run_cost'])} | model and infrastructure cost per case × volume |",
              f"| **Net** | **{eur(b['net'])}** | |"]
        if r["c"].get("sources"):
            L += ["", "Sources: " + "; ".join(f"{k}: {v}" for k, v in r["c"]["sources"].items())]
    L += ["", "Each input's source and type (measured, stated, benchmark or assumed) belongs under `sources` in the candidates file. "
              "One euro is counted under one lever only."]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("\n".join(L) + "\n", encoding="utf-8")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(7, 4.5))
        for r in rows:
            k = r["cases"]
            x = 6 - r["c"].get("feasibility", 3)
            ax.errorbar(x, k["base"]["net"] / 1000, yerr=[[(k["base"]["net"] - k["low"]["net"]) / 1000],
                        [(k["high"]["net"] - k["base"]["net"]) / 1000]], fmt="o", capsize=4)
            ax.annotate(r["c"]["name"], (x, k["base"]["net"] / 1000), textcoords="offset points", xytext=(8, 4), fontsize=9)
        ax.set_xlabel("Effort (6 − feasibility): lower is easier")
        ax.set_ylabel("Net € per year, thousands (low to high)")
        ax.set_title("Impact versus effort")
        ax.set_xlim(0.5, 5.5)
        ax.grid(alpha=0.3)
        fig.tight_layout()
        Path(args.chart).parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(args.chart, dpi=150)
    except ImportError:
        print("matplotlib not installed: chart skipped", file=sys.stderr)

    if args.claims:
        new = not Path(args.claims).exists()
        with open(args.claims, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids", "confidence"])
            for r in rows:
                slug = "".join(ch if ch.isalnum() else "_" for ch in r["c"]["name"].lower()).strip("_")
                for case in CASES:
                    w.writerow([f"net_{case}_{slug}", round(r["cases"][case]["net"]), "eur_per_year",
                                f"Net saving per year, {case} case: {r['c']['name']}", "computed", args.candidates, "", "", "",
                                "medium"])
                w.writerow([f"year1_base_{slug}", round(r["cases"]["base"]["year1"]), "eur",
                            f"Year 1 saving with ramp, base case: {r['c']['name']}", "computed", args.candidates, "", "", "", "medium"])
                pb = r["cases"]["base"]["payback_months"]
                if pb is not None:
                    w.writerow([f"payback_base_{slug}", round(pb, 1), "months",
                                f"Payback in months, base case: {r['c']['name']}", "computed", args.candidates, "", "", "", "medium"])
    print(f"Ranked {len(rows)} candidates -> {args.out}")


if __name__ == "__main__":
    main()
