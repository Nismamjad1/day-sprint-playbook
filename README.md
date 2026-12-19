# Day Sprint Playbook

A phased plan for a two-person team that has one day (09:00–21:00) to understand a client company's operations, pick one high-value task, build a working AI agent for it on real data, and pitch the result.

> **The rule that wins:** a simple agent on the right problem with a clear € number beats an impressive architecture.

**Detailed plan:** the agents, skills, MCPs, bottleneck method, ontology and evaluation are in [PLAN.md](PLAN.md).

**On the day:** the ready-to-copy skills and subagents are in [starter-kit/](starter-kit/). Follow [PROMPTS.md](starter-kit/PROMPTS.md) step by step; each step says what a good result looks like and how to check it in 2 minutes. Rehearse once on the [practice case](starter-kit/examples/practice-case/) first.

---

## Roles

| Role | Owns |
|---|---|
| **A: Builder** | Data, pipeline, agent, demo |
| **B: Business lead** | Discovery, process map, ROI, transition plan, pitch |

---

## Phase 0: The night before

**A (Builder)**
- Get the repo skeleton ready and tested:
  - pandas / DuckDB for data work
  - a PDF / vision-language extractor with JSON output
  - a Streamlit approval screen with a log table
- Pre-write the data profiler and the ROI helpers.

**B (Business lead)**
- Pick 2 archetype client profiles to rehearse against (for example: construction / accounts payable, and family office / reporting).
- Build the ROI sheet in EBITDA terms.
- Prepare the deck skeleton and the discovery questions.

**Both**
- Sleep. Don't do a big build the night before.

---

## Phase 1: Understand (09:00–10:45)

**Both, first 20 minutes**
- List every file provided and sort it into: systems of record, logs, or unstructured documents.

**A (Builder)**
- Profile the data: keys, nulls, timestamps.
- If there are case IDs, run process mining (pm4py) or SQL to find bottlenecks.

**B (Business lead)**
- Interview the client's leadership and staff.
- Map the current process.
- Note hours spent and hourly costs.

---

## Phase 2: Choose (10:45–11:30)

**Together**
- Rank 2–3 candidate tasks by:
  1. € saved
  2. Feasibility in about 6 hours
  3. Blast radius if it goes wrong
- Pick one, ideally confirmed with the client's leadership.
- Write a one-page agent spec covering inputs, outputs, approval threshold and log format.

---

## Phase 3: Build (11:30–17:30)

**A (Builder)**
- Build one use case end to end on the client's real data.
- Deterministic code handles maths and matching; the LLM only does parsing and drafting.
- A human approves anything above the threshold, and everything is logged.
- Keep a working demo committed at all times.

**B (Business lead)**
- Firm up the ROI using the client's own numbers.
- Write the before/after workflow.
- Write the rollout plan: **Shadow → Assisted → Automated**.
- Test A's demo as the client would.
- Add the moat story (context graph, owned models, security).

**14:30 checkpoint (both):** review progress and cut scope if needed.

---

## Phase 4: Freeze and pitch (17:30–21:00)

- **17:30 feature freeze.** After this, A only polishes and records a backup video of the demo.
- B builds the slides.
- Rehearse at least 3 times, and swap roles once.

### Pitch structure

1. Their problem, with one number
2. Live demo
3. € saved, with the formula shown
4. Guardrails
5. What happens on Monday

---

## Out of scope for the day

Big-architecture ideas (microservices, custom model training, strict accuracy contracts) are pitch-slide material for the roadmap, not things to build in 12 hours.
