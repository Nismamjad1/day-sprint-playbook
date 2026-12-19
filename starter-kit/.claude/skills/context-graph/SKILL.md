---
name: context-graph
description: Use to map the client's business objects (entity, supplier, invoice, commitment, wire, email...) and how they link, before building an agent. Proposes a first ontology from key columns, builds nodes and edges with the share of links that resolve and the orphans, draws the schema, and prints everything linked to one object (the context an agent or a person needs about one case).
---

# Context graph

Layer 1 of the three-layer ontology: the objects and their links. Layer 2 is `semantic-rules` (definitions and checks), layer 3 is the `action_types` in `agent-spec` (what the agent may do).

## 1. Propose (09:45)

```bash
python .claude/skills/context-graph/scripts/graph.py propose data/ --out work/ontology.yaml
```

Each table with a unique ID column becomes an object. A column whose values are 70%+ found in another object's key becomes a link. A table keyed on another object's key (one KYC row per entity) is treated as an extension and linked to its base only. Event logs and ledgers have no unique key, so they are not objects.

**Then edit it by hand:** give objects and links business names (`Commitment`, `invests`), drop wrong links, add links between columns with different names (`case_id_hint` → `case_id`).

## 2. Build

```bash
python .claude/skills/context-graph/scripts/graph.py build work/ontology.yaml --out outputs/context-graph --claims claims.csv
```

`graph.md` shows objects with row counts, duplicate keys, each link with the share of values that resolve and example orphans, and a Mermaid diagram. `nodes.csv` and `edges.csv` load into anything. Links below 95% are flagged: another period, open items, or IDs changed during anonymisation. Ask before joining on them.

## 3. Show one object's context

```bash
python .claude/skills/context-graph/scripts/graph.py show work/ontology.yaml Entity ENT-04-S1 --depth 2
```

Prints the object's fields, then everything linked to it in both directions, hop by hop. Use it to explain a case to the CEO, to check a conflict card by hand, or as the context the agent loads for one case. A link that doesn't resolve is marked `[NOT FOUND]`.

## Practice case

`examples/practice-case/work/ontology.yaml`: 6 objects, 6 links, 657 nodes, 579 edges. Every link resolves except emails to wires (96%): the 8 emails without a wire are the cases still open.

## Checked by `selftest.py`

Propose finds 3 objects (not the event log), the label column, a self link (parent entity) and a 75% link. Build counts nodes and edges, finds the orphan, flags the weak link, draws the diagram and writes claims. Show walks 1 and 2 hops and marks a missing link. A wrong column name is a clear error.
