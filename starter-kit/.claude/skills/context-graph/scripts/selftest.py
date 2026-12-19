#!/usr/bin/env python3
"""Self-test for graph.py: propose objects and links, build with orphans, show one object's context.

Run:  python .claude/skills/context-graph/scripts/selftest.py
"""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
FAILED = 0


def check(name, ok, detail=""):
    global FAILED
    print(f"{'OK  ' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    FAILED += not ok


def run(*args, cwd):
    return subprocess.run([sys.executable, str(HERE / "graph.py"), *args], capture_output=True, text=True, cwd=cwd)


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    data = d / "data"
    data.mkdir()
    (data / "01_entities.csv").write_text(
        "entity_id;entity_name;parent_entity_id\nE1;Famille Un;\nE2;Holding Un;E1\nE3;Famille Deux;\nE4;SCI Deux;E3\n", encoding="utf-8")
    (data / "02_commitments.csv").write_text(
        "commitment_id,entity_id,fund_name,unfunded_eur\nC1,E2,Fonds Alpha,1000\nC2,E2,Fonds Beta,0\nC3,E4,Fonds Alpha,500\n",
        encoding="utf-8")
    (data / "03_wires.csv").write_text(
        "case_id,commitment_id,amount_eur\nW1,C1,100\nW2,C1,200\nW3,C3,50\nW4,C2,10\nW5,C9,999\n", encoding="utf-8")
    (data / "04_events.csv").write_text("case_id,step\nW1,start\nW1,end\nW2,start\n", encoding="utf-8")

    r = run("propose", "data", "--out", "work/ontology.yaml", cwd=d)
    check("propose runs", r.returncode == 0, r.stderr[-300:])
    onto = yaml.safe_load((d / "work" / "ontology.yaml").read_text(encoding="utf-8")) if r.returncode == 0 else {}
    objs = onto.get("objects", {})
    check("3 objects with a clean key (the event log has none)", set(objs) == {"Entities", "Commitments", "Wires"}, objs)
    check("label column found", objs.get("Entities", {}).get("label") == "entity_name", objs)
    links = {(l["from"], l["column"], l["to"]) for l in onto.get("links", [])}
    check("commitments -> entities", ("Commitments", "entity_id", "Entities") in links, links)
    check("parent entity -> entity (self link)", ("Entities", "parent_entity_id", "Entities") in links, links)
    check("wires -> commitments (3 of 4 distinct values found, above the 70% draft threshold)", ("Wires", "commitment_id", "Commitments") in links, links)

    onto_text = """
objects:
  Entity: {table: data/01_entities.csv, key: entity_id, label: entity_name}
  Commitment: {table: data/02_commitments.csv, key: commitment_id, label: fund_name}
  Wire: {table: data/03_wires.csv, key: case_id}
links:
  - {name: owned_by, from: Entity, column: parent_entity_id, to: Entity}
  - {name: belongs_to, from: Commitment, column: entity_id, to: Entity}
  - {name: pays, from: Wire, column: commitment_id, to: Commitment}
"""
    (d / "work" / "onto.yaml").write_text(onto_text, encoding="utf-8")
    b = run("build", "work/onto.yaml", "--out", "out", "--claims", "claims.csv", cwd=d)
    check("build runs", b.returncode == 0, b.stderr[-300:])
    edges = list(csv.DictReader(open(d / "out" / "edges.csv", encoding="utf-8"))) if b.returncode == 0 else []
    nodes = list(csv.DictReader(open(d / "out" / "nodes.csv", encoding="utf-8"))) if b.returncode == 0 else []
    md = (d / "out" / "graph.md").read_text(encoding="utf-8") if b.returncode == 0 else ""
    check("12 nodes (4 entities, 3 commitments, 5 wires)", len(nodes) == 12, len(nodes))
    check("10 edges (2 parents, 3 commitments, 5 wires)", len(edges) == 10, len(edges))
    check("orphan wire W5 -> C9 found", "W5 -> C9" in md, md)
    check("weak link flagged (pays at 80%)", "Links below 95%" in md and "pays" in md.split("Links below 95%")[1], md)
    check("mermaid diagram", "```mermaid" in md and "Wire -- pays --> Commitment" in md, md)
    check("claims written per link", "graph_pays_resolved,0.8" in (d / "claims.csv").read_text(encoding="utf-8"))

    s = run("show", "work/onto.yaml", "Entity", "E2", "--depth", "2", cwd=d)
    out = s.stdout
    check("show: the entity, its parent and its commitments", s.returncode == 0 and "owned_by -> Entity E1 (Famille Un)" in out
          and "<- belongs_to Commitment C1 (Fonds Alpha)" in out, out + s.stderr)
    check("show depth 2 reaches the wires", "<- pays Wire W1" in out and "<- pays Wire W2" in out, out)
    s1 = run("show", "work/onto.yaml", "Entity", "E2", "--depth", "1", cwd=d)
    check("depth 1 stops before the wires", "Wire" not in s1.stdout, s1.stdout)
    w5 = run("show", "work/onto.yaml", "Wire", "W5", cwd=d)
    check("show marks a link that doesn't resolve", "[NOT FOUND]" in w5.stdout, w5.stdout)
    (d / "work" / "bad.yaml").write_text(onto_text.replace("column: entity_id", "column: entity"), encoding="utf-8")
    bad = run("build", "work/bad.yaml", cwd=d)
    check("a wrong column name is a clear error", bad.returncode != 0 and "column entity not in" in bad.stderr, bad.stderr)

print("selftest: all passed" if not FAILED else f"selftest: {FAILED} failed")
sys.exit(1 if FAILED else 0)
