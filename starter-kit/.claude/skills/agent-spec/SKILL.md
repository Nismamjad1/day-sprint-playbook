---
name: agent-spec
description: Use at 11:00-11:30 once one task is chosen. Writes the one-page agent spec through the three levels (operational discovery, functional decomposition, FDE technical spec) plus the action_type guardrail table, and checks it against the guardrail rules before anything is built.
---

# Agent spec

Finding a task and designing an agent are two different jobs. This skill takes one chosen task through three levels, in order, and refuses to pass a spec that skips one.

| Level | Question | Example |
| --- | --- | --- |
| 1. Operational discovery | Where do the minutes and € go? | "Employees spend 45 minutes processing a capital call." |
| 2. Functional decomposition | Which steps, objects and rules make up the task? | "PDF extraction, entity resolution, liquidity reconciliation, IBAN verification and Partner approval." |
| 3. FDE technical spec | How exactly will the agent do it? | "A stateful workflow with a document-extraction node, read-only SQL tools, deterministic validation, exception routing and a durable human approval checkpoint." |

## Run

1. Copy `templates/agent-spec.yaml` to `work/agent-spec.yaml`. It is filled in with a capital call example. Replace it with the client's task.
2. Fill level 1 from `outputs/01-discovery.md` and `outputs/02-ranking.md`.
3. Fill level 2 from `outputs/02a-decomposition.md`. Tag every step:
   - **code**: maths, matching, lookups, rules. Deterministic, free, testable.
   - **model**: reading documents, drafting text. The only steps that use an LLM.
   - **person**: judgement and approval.
4. Fill level 3 and the `action_types` table. Each action type becomes one agent tool, named `ops_<verb>_<noun>`.
5. Check and render:

```bash
python .claude/skills/agent-spec/scripts/check_spec.py work/agent-spec.yaml \
  --md outputs/02b-agent-spec.md --sql work/action_type.sql
```

Needs `pyyaml`. The SQL loads the `action_type` table into DuckDB (layer 3 of the ontology).

## Guardrail rules the checker enforces

- Level 1 has a statement, volume, minutes per case and evidence.
- Every level 2 step has a tag and is done by a level 3 node or action type. At least one step is a person.
- A warning appears if more than half the steps use a model.
- The approval has a numeric € threshold (0 = every case) and a named approver.
- The log has at least: case_id, action, source_refs, decision, approver, timestamp, cost_eur.
- Compliance covers GDPR and human sign-off.
- There are at least 3 test cases, and one of them is a prompt injection.
- **Action types:**
  - Read tools need no approver.
  - Medium and high risk need an approver. High risk means threshold 0.
  - Anything that can't be undone is `prepare_only`: the agent prepares, a person executes.
  - Tools whose verb is pay, send, transfer, email, delete, execute, submit, post or wire must be `prepare_only`.

## Before 11:30

Show `outputs/02b-agent-spec.md` to the CEO. Confirm the pick, the € threshold and the approver, then write their answers into the spec. That's the 11:30 lock alarm.
