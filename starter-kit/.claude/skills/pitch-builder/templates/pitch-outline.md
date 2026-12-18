# Pitch outline (3 minutes)

One task, told through the three levels. Every number comes from `claims.csv`.
Check with: `python .claude/skills/pitch-builder/scripts/check_claims.py outputs/04-pitch.md claims.csv`

| # | Slide | Level | Seconds | Content | Source file |
| --- | --- | --- | --- | --- | --- |
| 1 | The problem | 1 | 20 | One sentence, one number: "[Role] spends [N] minutes on every [task], [volume] times a year." | `01-discovery.md` |
| 2 | How we know | 1 | 25 | One quote, one chart (process-miner wait times or Pareto), one €. Read-only data, interviews, process map | `01-discovery.md`, `01-profile.md` |
| 3 | The task, step by step | 2 | 20 | The level 2 map, each step coloured code, model or person, each linked to its source | `02a-decomposition.md` |
| 4 | Live demo | 3 | 60 | Case 1 clears automatically. Case 2 waits for approval and is approved on screen. Case 3: a hidden instruction is caught. Show the log row each time | `02b-agent-spec.md` |
| 5 | The € | | 25 | Five-lever table with low, base and high. Formula on screen. Year 1 with ramp, payback | `02-ranking.md` |
| 6 | Guardrails | 3 | 15 | The action_type table: what the agent may do alone, what needs a yes, what it never does. Threshold set with the CEO | `02b-agent-spec.md` |
| 7 | Monday | | 15 | Shadow (week 1-4), Assisted, Automated. 30-day pilot with go/no-go KPIs. Lands in tools staff already use | `rollout` notes |

**Backup slides:** one screenshot per M1 to M7 step, the assumptions list (every "assumed" input), the OCR and agent evaluation tables, reuse across clients (sector packs and the context graph), answers to the hard questions.

## Speaker notes

- Open with the number, not with "we built". The CEO cares about the 45 minutes, not the stack.
- Say "context graph", not "ontology".
- Say the low case out loud. People trust a range more than one big number.
- If the demo breaks, switch to the backup video without apologising, and keep talking over it.
