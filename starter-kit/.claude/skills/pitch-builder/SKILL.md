---
name: pitch-builder
description: Use from 17:15 to build the 3-minute pitch. Tells one task through the three levels (problem with one number, step map, live demo), then the €, guardrails and the Monday plan, and checks that every number on the slides is traced to claims.csv.
---

# Pitch builder

The pitch follows the same three levels as the work. One task, start to finish.

1. **Level 1, the problem:** one sentence with one number.
2. **Level 2, the map:** the steps, coloured code, model or person.
3. **Level 3, the agent:** the live demo with 3 cases.
4. **Then the €** with low, base and high cases, the guardrails, and Monday.

## Steps

1. Copy `templates/pitch-outline.md` to `outputs/04-pitch.md` and fill each slide from the output files it names.
2. Check every number against `claims.csv`:

```bash
python .claude/skills/pitch-builder/scripts/check_claims.py outputs/04-pitch.md claims.csv
```

   It also reads a `.pptx`, notes and tables included. Any `UNTRACED` number gets added to `claims.csv` with its source, or comes off the slide. Mark a line with `<!-- no-claim -->` only for times and labels, never for €.

3. Build the slides with the `pptx` skill from `outputs/04-pitch.md`. Use one idea per slide and big numbers.
4. Rehearse 3 times with a timer, and swap roles once. Record the demo as a backup video before the 17:15 freeze.

## claims.csv

Every number shown anywhere goes here first. `data-profiler` and `use-case-ranker` append their figures automatically.

| Column | Meaning |
| --- | --- |
| id | Short unique name, e.g. `net_base_capital_call` |
| value | The number, unrounded |
| unit | eur, eur_per_year, minutes, cases, share, months... |
| label | What it is, in words |
| source_type | measured, stated, benchmark, assumed or computed |
| source | File, interview row or skill that produced it |
| sql | Query that reproduces it, if any |
| file_hash | sha256 of the source file |
| row_ids | Rows behind it, if few |
| confidence | high, medium or low |

The checker accepts a rounded number when it agrees to the precision shown: `€15k` matches 14,639, but `€14,100` doesn't.

## Rules

- Lead with the client's number, not with the technology.
- Show the formula next to every €. Say the low case out loud.
- Label "assumed" inputs on the slide.
- One screenshot per M1 to M7 step goes in the backup slides.
- Never show a number the checker can't trace.
