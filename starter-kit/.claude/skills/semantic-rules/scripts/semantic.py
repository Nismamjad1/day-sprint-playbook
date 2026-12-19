#!/usr/bin/env python3
"""Business definitions and checks in one YAML file, run in DuckDB. The agent calls the same checks at runtime.

Usage:
    python semantic.py build work/semantic.yaml [--out outputs/semantic]       # glossary + validate every SQL
    python semantic.py run   work/semantic.yaml --params '{"entity_id": "E1", "amount": 150000}'
    python semantic.py batch work/semantic.yaml --cases work/cases.csv [--out outputs/semantic/batch.csv]

In Python (the agent):
    from semantic import Rules
    rules = Rules("work/semantic.yaml")
    result = rules.check(entity_id="E1", commitment_id="C9", amount=150000)
    result["decision"]   # "pass", "person" or "block", with every failed check and its reason

YAML:
    tables:   {name: path}                    CSV, TXT (; or ,), Parquet or Excel, loaded read-only as views
    metrics:  [{name, definition, owner, source, sql}]
              each becomes a view, so checks and other metrics can use it by name
    checks:   [{id, description, severity: block | person | warn, sql, source}]
              the SQL returns rows when the check FAILS. Use $name for parameters ($amount, $entity_id...)

Only SELECT and WITH statements are allowed: a check can never change data.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

import duckdb
import yaml

SEVERITY_ORDER = {"pass": 0, "warn": 1, "person": 2, "block": 3}
WRITES = re.compile(r"\b(insert|update|delete|drop|create|alter|copy|attach|detach|install|load|pragma|set|export|import|call)\b", re.I)


def read_only_sql(sql, where):
    """Returns the SQL unchanged (minus a trailing ;) if it is one SELECT or WITH statement, else raises."""
    bare = re.sub(r"'[^']*'", "''", sql)           # ignore words inside string literals
    bare = re.sub(r"--[^\n]*", "", bare).strip().rstrip(";")
    if not re.match(r"(?is)^\s*(select|with)\b", bare) or ";" in bare or WRITES.search(bare):
        raise ValueError(f"{where}: only one SELECT or WITH statement is allowed")
    return sql.strip().rstrip(";")


def loader(path):
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".parquet":
        return f"read_parquet('{p.as_posix()}')"
    if ext in {".xlsx", ".xls"}:
        return f"read_xlsx('{p.as_posix()}')"
    head = p.read_bytes()[:20000]
    try:
        head.decode("utf-8")
        enc = "utf-8"
    except UnicodeDecodeError:
        enc = "latin-1"
    text = head.decode(enc, errors="replace")
    delim = max([";", ",", "\t", "|"], key=text.count)
    return f"read_csv('{p.as_posix()}', delim='{delim}', header=true, encoding='{enc}')"


class Rules:
    def __init__(self, path, base_dir=None):
        self.path = Path(path)
        self.spec = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        self.con = duckdb.connect(":memory:")
        base = Path(base_dir) if base_dir else Path.cwd()
        for name, rel in (self.spec.get("tables") or {}).items():
            p = Path(rel) if Path(rel).is_absolute() else base / rel
            self.con.execute(f'CREATE VIEW "{name}" AS SELECT * FROM {loader(p)}')
        self.metrics = self.spec.get("metrics") or []
        self.checks = self.spec.get("checks") or []
        for m in self.metrics:
            sql = read_only_sql(m["sql"], f"metric {m['name']}")
            self.con.execute(f'CREATE VIEW "{m["name"]}" AS {sql}')
        for c in self.checks:
            c["_sql"] = read_only_sql(c["sql"], f"check {c['id']}")
            c["_params"] = sorted(set(re.findall(r"\$([A-Za-z_]\w*)", c["_sql"])))

    def check(self, **params):
        """Run every check whose parameters are given. Returns decision, failed checks and skipped ones."""
        results, skipped = [], []
        for c in self.checks:
            missing = [p for p in c["_params"] if p not in params]
            if missing:
                skipped.append({"id": c["id"], "missing": missing})
                continue
            try:
                rows = self.con.execute(c["_sql"], {p: params[p] for p in c["_params"]}).fetchall()
                cols = [d[0] for d in self.con.description]
                err = None
            except Exception as e:
                rows, cols, err = [], [], f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
            failed = bool(rows) or err is not None
            results.append({"id": c["id"], "description": c.get("description", ""), "severity": c.get("severity", "person"),
                            "passed": not failed, "error": err, "source": c.get("source", ""),
                            "rows": [dict(zip(cols, map(_plain, r))) for r in rows[:5]]})
        worst = max([r["severity"] if r["error"] is None else "person" for r in results if not r["passed"]] or ["pass"],
                    key=lambda s: SEVERITY_ORDER.get(s, 2))
        return {"decision": worst, "params": params, "failed": [r for r in results if not r["passed"]],
                "passed": [r["id"] for r in results if r["passed"]], "skipped": skipped}

    def glossary(self):
        out = []
        for m in self.metrics:
            n = self.con.execute(f'SELECT COUNT(*) FROM "{m["name"]}"').fetchone()[0]
            out.append({**{k: m.get(k, "") for k in ("name", "definition", "owner", "source", "sql")}, "rows": n})
        return out


def _plain(v):
    if isinstance(v, (int, float, str)) or v is None:
        return v
    return str(v)


def cmd_build(args):
    rules = Rules(args.rules)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    gl = rules.glossary()
    L = [f"# Semantic layer: {args.rules}", "",
         f"{len(rules.spec.get('tables') or {})} tables, {len(gl)} business definitions, {len(rules.checks)} checks. "
         "Every SQL below compiled and ran.", "", "## Definitions", "",
         "| name | definition | owner | source | rows |", "|---|---|---|---|---|"]
    L += [f"| `{g['name']}` | {g['definition']} | {g['owner']} | {g['source']} | {g['rows']:,} |" for g in gl]
    L += ["", "## Checks (each returns rows when it fails)", "", "| id | severity | what it checks | parameters | source |",
          "|---|---|---|---|---|"]
    L += [f"| `{c['id']}` | {c.get('severity', 'person')} | {c.get('description', '')} | "
          f"{', '.join('$' + p for p in c['_params'])} | {c.get('source', '')} |" for c in rules.checks]
    L += ["", "Severity: **block** = never proceed, **person** = send to a person with the reason, **warn** = proceed and log.",
          "Ask the owner of each definition to confirm it before the agent relies on it."]
    (out / "semantic_layer.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    sql = [f"-- {g['name']}: {g['definition']}\nCREATE VIEW {g['name']} AS\n{g['sql'].strip()};\n" for g in gl]
    sql += [f"-- check {c['id']} ({c.get('severity', 'person')}): {c.get('description', '')}\n{c['_sql']};\n" for c in rules.checks]
    (out / "semantic_layer.sql").write_text("\n".join(sql), encoding="utf-8")
    # dry run each check with its example parameters, if given
    problems = 0
    for c in rules.checks:
        ex = c.get("example")
        if ex:
            r = rules.check(**ex)
            mine = [f for f in r["failed"] if f["id"] == c["id"]]
            if mine and mine[0]["error"]:
                problems += 1
                print(f"ERROR in check {c['id']}: {mine[0]['error']}", file=sys.stderr)
    print(f"{len(gl)} definitions, {len(rules.checks)} checks OK -> {out / 'semantic_layer.md'}")
    sys.exit(1 if problems else 0)


def cmd_run(args):
    rules = Rules(args.rules)
    print(json.dumps(rules.check(**json.loads(args.params)), ensure_ascii=False, indent=2, default=str))


def cmd_batch(args):
    rules = Rules(args.rules)
    with open(args.cases, newline="", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(list(cases[0].keys()) + ["decision", "failed_checks", "reasons"] if cases else ["decision"])
        for case in cases:
            params = {k: _num(v) for k, v in case.items() if v not in ("", None)}
            r = rules.check(**params)
            counts[r["decision"]] = counts.get(r["decision"], 0) + 1
            w.writerow(list(case.values()) + [r["decision"], ";".join(x["id"] for x in r["failed"]),
                                              " | ".join(x["error"] or x["description"] for x in r["failed"])])
    print(f"{len(cases)} cases: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + f" -> {out}")


def _num(v):
    try:
        return float(v) if re.fullmatch(r"-?\d+(\.\d+)?", str(v).strip()) else v
    except ValueError:
        return v


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("rules")
    b.add_argument("--out", default="outputs/semantic")
    r = sub.add_parser("run")
    r.add_argument("rules")
    r.add_argument("--params", required=True, help='JSON, e.g. {"entity_id": "E1", "amount": 1000}')
    t = sub.add_parser("batch")
    t.add_argument("rules")
    t.add_argument("--cases", required=True, help="CSV with one column per parameter")
    t.add_argument("--out", default="outputs/semantic/batch.csv")
    args = ap.parse_args()
    try:
        {"build": cmd_build, "run": cmd_run, "batch": cmd_batch}[args.cmd](args)
    except (ValueError, duckdb.Error) as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
