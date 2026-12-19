#!/usr/bin/env python3
"""The client's business objects and how they link: propose, build and query a small context graph.

Usage:
    python graph.py propose data/ --out work/ontology.yaml          # first draft from key columns, edit it by hand
    python graph.py build work/ontology.yaml [--out outputs/context-graph] [--claims claims.csv]
    python graph.py show  work/ontology.yaml Entity ENT-04-S1 [--depth 2]

ontology.yaml:
    objects:                      # one per business object: where its rows are, its key, a readable label
      Entity:     {table: data/entities.csv, key: entity_id, label: entity_name}
      Commitment: {table: data/commitments.csv, key: commitment_id, label: fund_name}
    links:                        # a column of one object that holds the key of another
      - {name: belongs_to, from: Commitment, column: entity_id, to: Entity}

build  writes nodes.csv, edges.csv and graph.md: objects with counts, each link with the share of values that
       resolve, orphans with examples, and a Mermaid diagram. Low resolution means the data doesn't join as people think.
show   prints everything linked to one object, in both directions, up to --depth hops: the context an agent
       (or a person) needs about one case, entity or supplier.
"""
import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

import duckdb
import yaml

TABLE_EXT = {".csv", ".tsv", ".txt", ".parquet", ".xlsx", ".jsonl"}
KEYISH = re.compile(r"(^id$|_id$|^id_|ref$|_ref$|code$|_code$|num$|_num$|siret|siren)", re.I)


def read(path):
    p = Path(path)
    ext = p.suffix.lower()
    con = duckdb.connect()
    if ext == ".parquet":
        df = con.execute(f"SELECT * FROM read_parquet('{p.as_posix()}')").df()
    elif ext == ".jsonl":
        df = con.execute(f"SELECT * FROM read_json_auto('{p.as_posix()}', format='newline_delimited')").df()
    elif ext in {".xlsx", ".xls"}:
        import pandas as pd
        df = pd.read_excel(p, dtype=str)
    else:
        raw = p.read_bytes()[:20000]
        try:
            raw.decode("utf-8")
            enc = "utf-8"
        except UnicodeDecodeError:
            enc = "latin-1"
        text = raw.decode(enc, errors="replace")
        delim = max([";", ",", "\t", "|"], key=text.count)
        df = con.execute(f"SELECT * FROM read_csv('{p.as_posix()}', delim='{delim}', header=true, all_varchar=true, "
                         f"encoding='{enc}')").df()
    return df.astype("string")


def object_name(path):
    stem = re.sub(r"^[\d_\-]+", "", Path(path).stem)
    words = [w for w in re.split(r"[_\-\s]+", stem) if w]
    return "".join(w[:1].upper() + w[1:] for w in words) or "Table"


def cmd_propose(args):
    files = sorted(p for p in Path(args.data_dir).rglob("*") if p.is_file() and p.suffix.lower() in TABLE_EXT)
    tables, objects = {}, {}
    for p in files:
        try:
            df = read(p)
        except Exception:
            print(f"not a table, skipped: {p}", file=sys.stderr)
            continue
        if len(df.columns) < 2 or len(df) == 0:
            continue
        tables[p] = df
        key = next((c for c in df.columns if KEYISH.search(c) and df[c].notna().all() and df[c].is_unique), None)
        if key:
            label = next((c for c in df.columns if c != key and
                          re.search(r"(^|_)(name|nom|label|libell\w*|raison_sociale|title|titre)$", c, re.I)), None)
            objects[object_name(p)] = {"table": str(p), "key": key, **({"label": label} if label else {})}
    # A table keyed on another object's key (one KYC row per entity) is an extension of that object:
    # link it to its base only, so every other table links to the base, not to both.
    extension_of = {}
    for o, spec in objects.items():
        base = next((b for b, bs in objects.items() if b != o and bs["key"] == spec["key"] and b not in extension_of
                     and list(objects).index(b) < list(objects).index(o)), None)
        if base:
            extension_of[o] = base
    links = []
    for obj, spec in objects.items():
        target_vals = set(tables[Path(spec["table"])][spec["key"]].dropna())
        for p, df in tables.items():
            src = next((o for o, s in objects.items() if Path(s["table"]) == p), None)
            if src is None:
                continue
            for c in df.columns:
                if (p == Path(spec["table"]) and c == spec["key"]) or not KEYISH.search(c):
                    continue
                if obj in extension_of and src != obj:
                    continue
                if src in extension_of and extension_of[src] != obj and c == objects[src]["key"]:
                    continue
                vals = set(df[c].dropna())
                if len(vals) < 2:
                    continue
                share = len(vals & target_vals) / len(vals)
                if share >= 0.7:                # a draft: build flags anything below 95%
                    links.append({"name": c, "from": src, "column": c, "to": obj, "_share": round(share, 3)})
    names = [l["name"] for l in links]
    for l in links:
        if names.count(l["name"]) > 1:
            l["name"] = f"{l['from'][:1].lower() + l['from'][1:]}_{l['column']}"
    out = {"objects": objects, "links": [{k: v for k, v in l.items() if not k.startswith("_")} for l in links]}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    head = ("# Proposed from key columns and value overlap. Edit names, drop wrong links, add objects without a clean key.\n"
            "# Tables without a unique ID column (event logs, ledgers) are not objects: link them by hand if needed.\n")
    Path(args.out).write_text(head + yaml.safe_dump(out, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"{len(objects)} objects, {len(links)} links proposed -> {args.out}")
    for l in links:
        print(f"  {l['from']}.{l['column']} -> {l['to']} ({l['_share']:.0%} of values found)")


class Graph:
    def __init__(self, path):
        spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        self.objects, self.links = spec.get("objects") or {}, spec.get("links") or []
        self.frames = {o: read(s["table"]) for o, s in self.objects.items()}
        for o, s in self.objects.items():
            if s["key"] not in self.frames[o].columns:
                raise ValueError(f"object {o}: key column {s['key']} not in {s['table']}")
        for l in self.links:
            for side in ("from", "to"):
                if l[side] not in self.objects:
                    raise ValueError(f"link {l.get('name')}: unknown object {l[side]}")
            if l["column"] not in self.frames[l["from"]].columns:
                raise ValueError(f"link {l.get('name')}: column {l['column']} not in {self.objects[l['from']]['table']}")
        self.index = {o: {str(k): r for k, r in zip(df[self.objects[o]["key"]], df.to_dict("records"))}
                      for o, df in self.frames.items()}

    def label(self, obj, key):
        row = self.index[obj].get(str(key))
        lab = self.objects[obj].get("label")
        return f"{key} ({row[lab]})" if row is not None and lab and row.get(lab) is not None else str(key)

    def edges(self):
        for l in self.links:
            key_col = self.objects[l["from"]]["key"]
            for r in self.frames[l["from"]].to_dict("records"):
                if r.get(l["column"]) is not None and str(r[l["column"]]) not in ("", "<NA>", "nan"):
                    yield l, str(r[key_col]), str(r[l["column"]])

    def neighbours(self, obj, key):
        out = []
        for l, src, dst in self.edges():
            if l["from"] == obj and src == key:
                out.append((f"{l['name']} ->", l["to"], dst))
            if l["to"] == obj and dst == key:
                out.append((f"<- {l['name']}", l["from"], src))
        return out


def cmd_build(args):
    g = Graph(args.ontology)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "nodes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["object", "key", "label"])
        for o in g.objects:
            for k in g.index[o]:
                w.writerow([o, k, g.label(o, k)])
    stats = defaultdict(lambda: {"total": 0, "resolved": 0, "orphans": []})
    with open(out / "edges.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["from_object", "from_key", "link", "to_object", "to_key", "resolved"])
        for l, src, dst in g.edges():
            ok = dst in g.index[l["to"]]
            s = stats[(l["from"], l["column"], l["to"])]
            s["total"] += 1
            s["resolved"] += ok
            if not ok and len(s["orphans"]) < 5:
                s["orphans"].append(f"{src} -> {dst}")
            w.writerow([l["from"], src, l["name"], l["to"], dst, ok])
    L = [f"# Context graph: {args.ontology}", "", "## Objects", "", "| object | table | key | rows |", "|---|---|---|---|"]
    L += [f"| {o} | `{s['table']}` | {s['key']} | {len(g.index[o]):,} |" for o, s in g.objects.items()]
    dupes = {o: len(g.frames[o]) - len(g.index[o]) for o in g.objects if len(g.frames[o]) != len(g.index[o])}
    if dupes:
        L += ["", "**Duplicate keys:** " + ", ".join(f"{o} has {n} rows sharing a key" for o, n in dupes.items())
              + ". Fix the key before trusting links."]
    L += ["", "## Links", "", "| link | from | column | to | values | resolved | orphans (examples) |", "|---|---|---|---|---|---|---|"]
    low = []
    for l in g.links:
        s = stats[(l["from"], l["column"], l["to"])]
        share = s["resolved"] / s["total"] if s["total"] else 0
        if share < 0.95:
            low.append(l["name"])
        L.append(f"| {l['name']} | {l['from']} | {l['column']} | {l['to']} | {s['total']:,} | {share:.0%} | "
                 f"{'; '.join(s['orphans'])} |")
    if low:
        L += ["", f"**Links below 95%:** {', '.join(low)}. Ask why: another period, open items, or IDs changed during anonymisation."]
    L += ["", "## Diagram", "", "```mermaid", "graph LR"]
    L += [f'  {o}["{o} ({len(g.index[o]):,})"]' for o in g.objects]
    L += [f"  {l['from']} -- {l['name']} --> {l['to']}" for l in g.links]
    L += ["```"]
    (out / "graph.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    if args.claims:
        new = not Path(args.claims).exists()
        with open(args.claims, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["id", "value", "unit", "label", "source_type", "source", "sql", "file_hash", "row_ids", "confidence"])
            for l in g.links:
                s = stats[(l["from"], l["column"], l["to"])]
                w.writerow([f"graph_{l['name']}_resolved", round(s["resolved"] / s["total"], 3) if s["total"] else 0, "share",
                            f"Share of {l['from']}.{l['column']} found in {l['to']}", "measured", str(out / "edges.csv"), "", "",
                            ";".join(s["orphans"]), "high"])
    n_edges = sum(s["total"] for s in stats.values())
    print(f"{sum(len(i) for i in g.index.values()):,} nodes, {n_edges:,} edges, {len(low)} weak link(s) -> {out / 'graph.md'}")


def cmd_show(args):
    g = Graph(args.ontology)
    if args.object not in g.objects:
        sys.exit(f"Unknown object {args.object}. Objects: {', '.join(g.objects)}")
    if args.key not in g.index[args.object]:
        sys.exit(f"{args.object} {args.key} not found")
    seen = {(args.object, args.key)}
    print(f"{args.object} {g.label(args.object, args.key)}")
    row = g.index[args.object][args.key]
    for k, v in list(row.items())[:12]:
        print(f"    {k}: {v}")

    def walk(obj, key, depth, indent):
        if depth == 0:
            return
        for rel, o2, k2 in g.neighbours(obj, key):
            if (o2, k2) in seen:
                continue
            seen.add((o2, k2))
            print(f"{indent}{rel} {o2} {g.label(o2, k2)}" + ("" if k2 in g.index[o2] else "  [NOT FOUND]"))
            walk(o2, k2, depth - 1, indent + "    ")
    walk(args.object, args.key, args.depth, "  ")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("propose")
    p.add_argument("data_dir")
    p.add_argument("--out", default="work/ontology.yaml")
    b = sub.add_parser("build")
    b.add_argument("ontology")
    b.add_argument("--out", default="outputs/context-graph")
    b.add_argument("--claims")
    s = sub.add_parser("show")
    s.add_argument("ontology")
    s.add_argument("object")
    s.add_argument("key")
    s.add_argument("--depth", type=int, default=2)
    args = ap.parse_args()
    try:
        {"propose": cmd_propose, "build": cmd_build, "show": cmd_show}[args.cmd](args)
    except ValueError as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
