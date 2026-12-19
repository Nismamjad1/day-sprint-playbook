#!/usr/bin/env python3
"""Mine an event log: where do cases wait, loop back and change hands?

Usage:
    python mine.py data/events.csv [--case COL --activity COL --time COL --resource COL]
                   [--where workflow_type=CAPITAL_CALL] [--end-activity "Clôture"] [--out outputs/process] [--claims claims.csv]
                   [--min-cases 30] [--alsace]

Input: one row per event (CSV, Excel or Parquet). Columns are guessed from their names
(dossier, case, ticket / activité, étape, statut / date, horodatage / utilisateur, agent).
Check the guess printed at the top of the summary, and set columns by hand if it is wrong.
Needs pandas and numpy only (no pm4py).

Waits are given in calendar hours and in working days (weekends and French public holidays
excluded; same day = 0, Friday evening to Monday morning = 1).
"""
import argparse
import csv
import hashlib
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

CASE_RE = re.compile(r"(case|\bcas\b|dossier|ticket|commande|order|facture|invoice|demande|request|claim|sinistre)", re.I)
ACT_RE = re.compile(r"(activit|step|[ée]tape|action|task|t[aâ]che|op[ée]ration|event|[ée]v[ée]nement)", re.I)
ACT_WEAK_RE = re.compile(r"(statut|status|state|[ée]tat)", re.I)
TIME_RE = re.compile(r"(timestamp|horodat|date|time|heure|created|cr[ée]{2}|start|d[ée]but)", re.I)
RES_RE = re.compile(r"(resource|ressource|user|utilisateur|agent|owner|assign|employ|actor|acteur|gestionnaire|"
                    r"op[ée]rateur|team|[ée]quipe|service)", re.I)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_table(path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(path, dtype=object)
    if ext == ".parquet":
        return pd.read_parquet(path)
    raw = path.read_bytes()[:200_000]
    try:
        raw.decode("utf-8")
        enc = "utf-8-sig"
    except UnicodeDecodeError:
        enc = "latin-1"
    head = path.read_text(encoding=enc, errors="replace").splitlines()[:20]
    delim = max([";", ",", "\t", "|"], key=lambda d: sum(line.count(d) for line in head))
    return pd.read_csv(path, sep=delim, encoding=enc, dtype=str, keep_default_na=False, na_values=[""])


def parse_time(col):
    """Parse timestamps written as ISO, dd/mm/yyyy hh:mm or Excel dates. Unparsed values become NaT."""
    if pd.api.types.is_datetime64_any_dtype(col):
        t = col
    else:
        s = col.astype("string").str.strip()
        best = None
        for kw in ({"format": "ISO8601"}, {"format": "mixed", "dayfirst": True}):
            try:
                t = pd.to_datetime(s, errors="coerce", **kw)
            except (ValueError, TypeError):
                continue
            if best is None or t.notna().sum() > best.notna().sum():
                best = t
        t = best if best is not None else pd.Series(pd.NaT, index=col.index)
    if getattr(t.dt, "tz", None) is not None:
        t = t.dt.tz_convert("Europe/Paris").dt.tz_localize(None)
    return t


def guess_columns(df, given):
    """Fill in case/activity/time/resource from column names. Columns given by hand win."""
    cols = dict(given)
    used = {v for v in cols.values() if v}
    if not cols.get("time"):
        named = [c for c in df.columns if TIME_RE.search(str(c)) and c not in used]
        pool = named or [c for c in df.columns if c not in used]
        rates = {c: parse_time(df[c]).notna().mean() for c in pool}
        best = max(rates, key=rates.get) if rates else None
        if best is not None and rates[best] >= 0.8:
            cols["time"] = best
            used.add(best)
    if not cols.get("case"):
        named = [c for c in df.columns if CASE_RE.search(str(c)) and c not in used]
        if named:
            cols["case"] = named[0]
            used.add(named[0])
    if not cols.get("activity"):
        for pattern in (ACT_RE, ACT_WEAK_RE):  # a step name beats a status column
            named = [c for c in df.columns if pattern.search(str(c)) and c not in used and df[c].nunique() > 1
                     and not str(c).lower().endswith("_id")]
            if named:
                cols["activity"] = named[0]
                used.add(named[0])
                break
    if not cols.get("resource"):
        named = [c for c in df.columns if RES_RE.search(str(c)) and c not in used]
        cols["resource"] = named[0] if named else None
    missing = [k for k in ("case", "activity", "time") if not cols.get(k)]
    if missing:
        sys.exit(f"Could not guess the {', '.join(missing)} column(s). Columns are: {list(df.columns)}. "
                 f"Set them with --case, --activity, --time.")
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
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return date(y, month, day)


def fr_holidays(y0, y1, alsace=False):
    out = []
    for y in range(y0, y1 + 1):
        e = easter(y)
        out += [date(y, 1, 1), e + timedelta(1), date(y, 5, 1), date(y, 5, 8), e + timedelta(39),
                e + timedelta(50), date(y, 7, 14), date(y, 8, 15), date(y, 11, 1), date(y, 11, 11), date(y, 12, 25)]
        if alsace:
            out += [e - timedelta(2), date(y, 12, 26)]
    return np.array(sorted(out), dtype="datetime64[D]")


def workdays(start, end, holidays):
    """Working days from start to end, not counting the start day. NaN where either side is missing."""
    s = start.values.astype("datetime64[D]")
    e = end.values.astype("datetime64[D]")
    ok = ~(np.isnat(s) | np.isnat(e))
    out = np.full(len(s), np.nan)
    one = np.timedelta64(1, "D")
    out[ok] = np.busday_count(s[ok] + one, e[ok] + one, holidays=holidays)
    return out


def q90(s):
    return s.quantile(0.9)


def load_events(path, given, where=None):
    df = read_table(path)
    if where:
        col, _, val = where.partition("=")
        if col not in df.columns:
            sys.exit(f"--where column {col!r} not found. Columns are: {list(df.columns)}")
        df = df[df[col].astype(str).str.strip() == val.strip()].reset_index(drop=True)
        if df.empty:
            sys.exit(f"No rows where {col} = {val}")
    cols = guess_columns(df, given)
    ev = pd.DataFrame({
        "case_id": df[cols["case"]].astype("string").str.strip(),
        "activity": df[cols["activity"]].astype("string").str.strip(),
        "ts": parse_time(df[cols["time"]]),
        "resource": df[cols["resource"]].astype("string").str.strip() if cols.get("resource") else pd.NA,
    })
    ev["_row"] = np.arange(len(ev)) + 2  # line number in the file (header = 1)
    notes = [f"{len(df):,} rows read."]
    bad_time = ev["ts"].isna()
    bad_key = ev["case_id"].isna() | (ev["case_id"] == "") | ev["activity"].isna() | (ev["activity"] == "")
    if bad_time.any():
        notes.append(f"{bad_time.sum():,} row(s) with a timestamp that could not be read (left out), "
                     f"e.g. file lines {list(ev.loc[bad_time, '_row'][:5])}.")
    if bad_key.any():
        notes.append(f"{bad_key.sum():,} row(s) with no case or no activity (left out).")
    ev = ev[~bad_time & ~bad_key].copy()
    dups = ev.duplicated(["case_id", "activity", "ts"])
    if dups.any():
        notes.append(f"{dups.sum():,} exact duplicate event(s) (same case, activity and time) removed.")
        ev = ev[~dups]
    midnight = (ev["ts"].dt.normalize() == ev["ts"]).mean()
    if midnight > 0.9:
        notes.append(f"{midnight:.0%} of timestamps are at 00:00, so the log has dates only. "
                     "Waits are only meaningful in days, not hours.")
    ev = ev.sort_values(["case_id", "ts", "_row"]).reset_index(drop=True)
    ties = ev.duplicated(["case_id", "ts"], keep=False)
    if ties.any():
        notes.append(f"{ties.sum():,} events share a timestamp with another event of the same case. "
                     "Their order follows the file order and may be wrong.")
    return ev, cols, notes


def mine(ev, holidays, min_cases, end_activity=None):
    g = ev.groupby("case_id", sort=False)
    ev["occ"] = ev.groupby(["case_id", "activity"]).cumcount()
    ev["next_activity"] = g["activity"].shift(-1)
    ev["next_ts"] = g["ts"].shift(-1)
    ev["next_resource"] = g["resource"].shift(-1)
    ev["next_occ"] = g["occ"].shift(-1)

    e = ev[ev["next_activity"].notna()].copy()
    e["wait_h"] = (e["next_ts"] - e["ts"]).dt.total_seconds() / 3600
    e["wait_workdays"] = workdays(e["ts"], e["next_ts"], holidays)
    e["handoff"] = (e["resource"].notna() & e["next_resource"].notna() & (e["resource"] != e["next_resource"]))
    e["rework"] = e["next_occ"] > 0

    edges = (e.groupby(["activity", "next_activity"])
             .agg(n=("wait_h", "size"), cases=("case_id", "nunique"), median_h=("wait_h", "median"),
                  p90_h=("wait_h", q90), total_h=("wait_h", "sum"), median_workdays=("wait_workdays", "median"),
                  p90_workdays=("wait_workdays", q90), handoff_share=("handoff", "mean"),
                  rework_share=("rework", "mean"))
             .reset_index().rename(columns={"activity": "from", "next_activity": "to"}))
    edges["score_h"] = edges["median_h"] * edges["n"]
    edges["small_sample"] = edges["n"] < min_cases
    edges = edges.sort_values("score_h", ascending=False).reset_index(drop=True)

    before = (e.groupby("next_activity")
              .agg(wait_before_n=("wait_h", "size"), wait_before_median_h=("wait_h", "median"),
                   wait_before_p90_h=("wait_h", q90), wait_before_median_workdays=("wait_workdays", "median"))
              .reset_index().rename(columns={"next_activity": "activity"}))
    per_case = ev.groupby(["activity", "case_id"]).size()
    acts = pd.DataFrame({
        "events": ev.groupby("activity").size(),
        "cases": per_case.groupby(level=0).size(),
        "cases_with_repeat": (per_case > 1).groupby(level=0).sum(),
        "resources": ev.groupby("activity")["resource"].nunique(),
    }).reset_index()
    acts["rework_rate"] = acts["cases_with_repeat"] / acts["cases"]
    acts = acts.merge(before, on="activity", how="left").sort_values("events", ascending=False)

    cases = g.agg(start=("ts", "min"), end=("ts", "max"), events=("activity", "size"),
                  path=("activity", lambda s: " → ".join(s)), rework=("occ", lambda s: bool((s > 0).any())))
    cases["handoffs"] = e.groupby("case_id")["handoff"].sum().reindex(cases.index).fillna(0).astype(int)
    cases["throughput_h"] = (cases["end"] - cases["start"]).dt.total_seconds() / 3600
    cases["throughput_workdays"] = workdays(cases["start"], cases["end"], holidays)
    if end_activity:
        closed = ev.loc[ev["activity"] == end_activity, "case_id"].unique()
        cases["closed"] = cases.index.isin(closed)
    else:
        cases["closed"] = True
    cases = cases.reset_index()

    var = (cases.groupby("path")
           .agg(cases=("case_id", "size"), median_throughput_h=("throughput_h", "median"),
                median_throughput_workdays=("throughput_workdays", "median"), rework_share=("rework", "mean"))
           .reset_index().sort_values("cases", ascending=False).reset_index(drop=True))
    var.insert(0, "variant", [f"V{i + 1:02d}" for i in range(len(var))])
    var["share"] = var["cases"] / var["cases"].sum()
    var["cumulative_share"] = var["share"].cumsum()
    var["small_sample"] = var["cases"] < min_cases
    cases = cases.merge(var[["path", "variant"]], on="path", how="left")
    return {"edges": edges, "activities": acts, "cases": cases, "variants": var, "transitions": e}


def mermaid(edges, top=15):
    top_edges = edges.sort_values("n", ascending=False).head(top)
    names = pd.unique(pd.concat([top_edges["from"], top_edges["to"]]))
    ids = {a: f"A{i}" for i, a in enumerate(names)}
    lines = ["flowchart LR"]
    for a, i in ids.items():
        lines.append(f'    {i}["{str(a).replace(chr(34), "")}"]')
    for r in top_edges.itertuples():
        lines.append(f"    {ids[r._1]} -->|n={r.n} · med {r.median_h:.0f} h| {ids[r.to]}")
    return "\n".join(lines)


def md_table(df, cols, fmt=None):
    fmt = fmt or {}
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            if c in fmt and pd.notna(v):
                v = fmt[c].format(v)
            cells.append("" if pd.isna(v) else str(v).replace("|", "/"))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def headline(res):
    c = res["cases"]
    done = c[c["closed"]]
    t = res["transitions"]
    return {
        "cases": len(c), "closed_cases": len(done), "events": int(c["events"].sum()),
        "start": c["start"].min(), "end": c["end"].max(),
        "median_throughput_h": done["throughput_h"].median(), "p90_throughput_h": done["throughput_h"].quantile(0.9),
        "median_throughput_workdays": done["throughput_workdays"].median(),
        "p90_throughput_workdays": done["throughput_workdays"].quantile(0.9),
        "rework_case_share": c["rework"].mean(),
        "handoff_share": t["handoff"].mean() if len(t) else float("nan"),
        "variants_for_80pct": int((res["variants"]["cumulative_share"] < 0.8).sum() + 1),
        "variants": len(res["variants"]),
    }


def write_summary(path, src, file_hash, cols, notes, res, h, min_cases, end_activity):
    edges, acts, var = res["edges"], res["activities"], res["variants"]
    L = [f"# Process mining summary: {Path(src).name}", "",
         f"- **Source:** `{src}` (sha256 `{file_hash[:12]}`)",
         f"- **Columns used:** case = `{cols['case']}`, activity = `{cols['activity']}`, time = `{cols['time']}`, "
         f"resource = `{cols.get('resource') or 'none'}`. **Check this first.**", "",
         "## Data checks", ""] + [f"- {n}" for n in notes]
    if end_activity:
        L.append(f"- {h['cases'] - h['closed_cases']:,} cases never reach `{end_activity}`. "
                 "They are left out of throughput times.")
    else:
        L.append("- No `--end-activity` given, so unfinished cases count in throughput times. "
                 "Cases that started near the end of the extract will look fast.")
    L += ["", "## Headline", "",
          f"- **{h['cases']:,} cases, {h['events']:,} events**, from {h['start']:%d/%m/%Y} to {h['end']:%d/%m/%Y}.",
          f"- **Throughput:** median {h['median_throughput_h']:.1f} h ({h['median_throughput_workdays']:.0f} working days), "
          f"p90 {h['p90_throughput_h']:.1f} h ({h['p90_throughput_workdays']:.0f} working days).",
          f"- **Rework:** {h['rework_case_share']:.0%} of cases repeat at least one activity.",
          f"- **Handoffs:** {h['handoff_share']:.0%} of transitions change person." if pd.notna(h["handoff_share"])
          else "- **Handoffs:** no resource column.",
          f"- **Variants:** {h['variants']:,} different paths. {h['variants_for_80pct']} of them cover 80% of cases.",
          "", "## Where cases wait", "",
          "Ranked by median wait × number of transitions. That is the delay this step adds across all cases. "
          f"⚠ = fewer than {min_cases} transitions, treat as a hint.", ""]
    top = edges.head(10).copy()
    top["flag"] = np.where(top["small_sample"], "⚠", "")
    L.append(md_table(top, ["from", "to", "n", "median_h", "p90_h", "median_workdays", "handoff_share", "score_h", "flag"],
                      {"median_h": "{:.1f}", "p90_h": "{:.1f}", "median_workdays": "{:.0f}",
                       "handoff_share": "{:.0%}", "score_h": "{:,.0f}"}))
    L += ["", "## Wait before each activity", ""]
    wb = acts.dropna(subset=["wait_before_n"]).sort_values("wait_before_median_h", ascending=False).head(10)
    L.append(md_table(wb, ["activity", "wait_before_n", "wait_before_median_h", "wait_before_p90_h",
                           "wait_before_median_workdays"],
                      {"wait_before_n": "{:.0f}", "wait_before_median_h": "{:.1f}", "wait_before_p90_h": "{:.1f}",
                       "wait_before_median_workdays": "{:.0f}"}))
    L += ["", "## Rework", ""]
    rw = acts[acts["cases_with_repeat"] > 0].sort_values("rework_rate", ascending=False).head(10)
    L.append(md_table(rw, ["activity", "cases", "cases_with_repeat", "rework_rate"], {"rework_rate": "{:.0%}"})
             if len(rw) else "No activity is repeated within a case.")
    L += ["", "## Main paths", ""]
    tv = var.head(10).copy()
    tv["flag"] = np.where(tv["small_sample"], "⚠", "")
    L.append(md_table(tv, ["variant", "cases", "share", "median_throughput_workdays", "path", "flag"],
                      {"share": "{:.0%}", "median_throughput_workdays": "{:.0f}"}))
    L += ["", "## Process map (15 most frequent transitions)", "", "```mermaid", mermaid(edges), "```", "",
          "## Read this before quoting", "",
          "- **Wait is not work.** The log shows elapsed time between steps. Hands-on minutes come from interviews "
          "or timesheets (`interview-to-table`). Use waits for the delay lever, not the labour lever.",
          "- **Small samples** (⚠) can swing a lot. Say so on the slide or leave them out.",
          "- **Check the top wait with the people who do it.** A long wait can be a rule (e.g. a cooling-off period), "
          "not a bottleneck.", ""]
    Path(path).write_text("\n".join(L), encoding="utf-8")


def write_claims(path, src, file_hash, res, h, end_activity=None):
    new = not Path(path).exists()
    sql_cases = "SELECT COUNT(DISTINCT case_id) FROM events"
    closed = ""
    if end_activity:
        closed = " WHERE case_id IN (SELECT case_id FROM events WHERE activity = '{}')".format(
            end_activity.replace("'", "''"))
    sql_tp = ("SELECT median(h) FROM (SELECT (epoch(max(ts)) - epoch(min(ts))) / 3600 AS h "
              f"FROM events{closed} GROUP BY case_id)")
    rows = [
        ["pm_cases", h["cases"], "cases", "Cases in the event log", sql_cases],
        ["pm_events", h["events"], "events", "Events in the event log", "SELECT COUNT(*) FROM events"],
        ["pm_median_throughput_h", round(h["median_throughput_h"], 1), "hours", "Median time from first to last event",
         sql_tp],
        ["pm_p90_throughput_h", round(h["p90_throughput_h"], 1), "hours", "90th percentile time from first to last event",
         sql_tp.replace("median(h)", "quantile_cont(h, 0.9)")],
        ["pm_rework_case_share", round(h["rework_case_share"], 3), "share", "Cases that repeat an activity", ""],
    ]
    if len(res["edges"]):
        top = res["edges"].iloc[0]
        label = f"Median wait {top['from']} → {top['to']}"
        rows += [["pm_top_wait_median_h", round(top["median_h"], 1), "hours", label, ""],
                 ["pm_top_wait_n", int(top["n"]), "transitions", f"Transitions {top['from']} → {top['to']}", ""]]
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids", "confidence"])
        for cid, val, unit, label, sql in rows:
            w.writerow([cid, val, unit, label, "measured", src, sql, file_hash, "",
                        "high" if sql else "medium"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--case")
    ap.add_argument("--activity")
    ap.add_argument("--time")
    ap.add_argument("--resource")
    ap.add_argument("--end-activity", help="activity that closes a case; cases without it are left out of throughput")
    ap.add_argument("--out", default="outputs/process")
    ap.add_argument("--claims", help="append headline figures to this claims.csv")
    ap.add_argument("--min-cases", type=int, default=30, help="flag paths and transitions seen fewer times than this")
    ap.add_argument("--alsace", action="store_true", help="add Good Friday and 26 December (Alsace-Moselle)")
    ap.add_argument("--where", help="keep only rows where COLUMN=VALUE, e.g. workflow_type=CAPITAL_CALL")
    args = ap.parse_args()

    given = {"case": args.case, "activity": args.activity, "time": args.time, "resource": args.resource}
    ev, cols, notes = load_events(args.log, given, args.where)
    if args.where:
        notes.insert(0, f"Only rows where {args.where}.")
    if ev.empty:
        sys.exit("No usable events. " + " ".join(notes))
    holidays = fr_holidays(ev["ts"].min().year, ev["ts"].max().year + 1, args.alsace)
    res = mine(ev, holidays, args.min_cases, args.end_activity)
    h = headline(res)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    file_hash = sha256(args.log)
    ev[["case_id", "activity", "ts", "resource"]].to_csv(out / "events_clean.csv", index=False)
    res["edges"].to_csv(out / "edges.csv", index=False)
    res["activities"].to_csv(out / "activities.csv", index=False)
    res["variants"].to_csv(out / "variants.csv", index=False)
    res["cases"].to_csv(out / "cases.csv", index=False)
    write_summary(out / "summary.md", args.log, file_hash, cols, notes, res, h, args.min_cases, args.end_activity)
    if args.claims:
        write_claims(args.claims, args.log, file_hash, res, h, args.end_activity)
    print(f"{h['cases']:,} cases, {h['events']:,} events. Summary -> {out / 'summary.md'}")
    if len(res["edges"]):
        top = res["edges"].iloc[0]
        print(f"Biggest wait: {top['from']} → {top['to']}, median {top['median_h']:.1f} h over {top['n']} transitions")


if __name__ == "__main__":
    main()
