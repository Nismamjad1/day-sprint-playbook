# Detailed plan: agents, skills and MCPs

The detailed plan behind the [README](README.md), checked by four reviewers (data science, business and finance, ontology, engineering and security). It has 30 skills, 17 of them written the night before, 6 subagent files covering 10 roles, and one core MCP. Start with the bottleneck method and the master list.

**Roles:** A (Builder) owns data engineering, the ontology and the agent. B (Analyst) owns NLP, vision, data science, evaluation and the numbers. Both handle the client conversation and the pitch.

## How the day runs

The phases follow hard alarms. Each phase ends with a gate that must pass before moving on.

| Time | Phase | Goal | A | B | Gate |
| --- | --- | --- | --- | --- | --- |
| Night before | 0. Prep | Everything installed and run once end to end | Repo, environment, DuckDB, the agent skeleton with one fake case, git guardrails | Perception and eval skills, practice set with labels, ROI sheet | `make check` and `make demo` pass on both laptops |
| 09:00–10:30 | 1. Understand | Know how the company runs and where time and money leak | Inventory, profiling, tie-outs, process mining, entity matching | PII check, transcripts, interview table, document extraction, Pareto and anomalies | **10:30 audit alarm:** confirmed bottlenecks, each with a quote, a number and € |
| 10:30–11:30 | 2. Choose | One use case, priced, confirmed, specified | Sector pack, context graph, business rules | Five-lever ranking with ranges | **11:30 lock alarm:** the CEO confirms the pick and the threshold |
| 11:30–15:30 | 3a. Build | One agent end to end on real data | LangGraph agent, tools, approval queue, log, demo kit | Extraction tuned on their documents, OCR eval, test set labelled | **15:30 alarm:** demo v1 runs |
| 15:30–17:15 | 3b. Prove | Evidence it works and pays | Hardening, replay mode, recording | Agent eval, backtest, final € with ranges | **17:15 alarm:** code freeze |
| 17:15–18:00 | 4. Pitch | A 3-minute story with live demo and backup | Backup video, demo reset | Slides, hard questions | **18:00 alarm:** ready, 3 timed run-throughs done |

The day runs to 21:00. Use any time after 18:00 for rehearsal only.

## From task to agent: three levels

Finding a task and designing an agent are two different jobs. Phases 1 and 2 go through three levels in order, and each level ends with its own output file. Don't start a level until the one before it is done. A spec without a level 1 number has no € story, and a number without a breakdown doesn't tell you what to automate.

| Level | Question it answers | Example (capital call) | When | Output file | Done when |
| --- | --- | --- | --- | --- | --- |
| 1. Operational discovery | Where do the minutes and € go? | “Employees spend 45 minutes processing a capital call.” | Phase 1, 09:00–10:30 | `outputs/01-discovery.md` | Each bottleneck has a quote, a number and € (10:30 audit alarm) |
| 2. Functional decomposition | Which steps, objects and rules make up the task? | “The capital-call workflow involves PDF extraction, entity resolution, liquidity reconciliation, IBAN verification and Partner approval.” | 10:30–11:00, for the top 2 or 3 candidates | `outputs/02a-decomposition.md` | Every step is tagged with who does it, minutes, system, the objects and rules it touches, and whether code, a model or a person should do it |
| 3. FDE technical spec | How exactly will the agent do it? | “A stateful workflow with a document-extraction node, read-only SQL tools, deterministic validation, exception routing and a durable human approval checkpoint.” | 11:00–11:30, for the chosen task only | `outputs/02b-agent-spec.md` | The CEO confirms the pick and the threshold (11:30 lock alarm) |

**Level 1** comes from the bottleneck method below: `data-room-inventory`, `data-profiler`, `interview-to-table`, `process-miner`, `value-stream-diagnostic`, `anomaly-scan` and `process-mapper`.

**Level 2** is the bridge. Each step of the task gets one tag:

- **Code:** maths, matching, lookups, rules. Deterministic, free and testable.
- **Model:** reading documents and drafting text. Only these steps use an LLM.
- **Person:** judgement and approval.

The tags also feed feasibility into `use-case-ranker`. A task that is mostly “code” and “model” steps with one “person” step at the end is a good first agent. Skills: `process-mapper`, `context-graph`, `semantic-rules`, `use-case-ranker`.

**Level 3** turns each level 2 step into one part of the agent. Skills: `agent-spec`, `approval-and-log`.

| Level 2 step | Tag | Level 3 design |
| --- | --- | --- |
| PDF extraction | Model | Extraction node using the `doc-extractor` cascade. Returns schema output only and never acts |
| Entity resolution | Code | Read-only SQL tool on the identity crosswalk. Matches below 0.9 go to review |
| Liquidity reconciliation | Code | Deterministic check against the “available liquidity” rule (a layer 2 view) |
| IBAN verification | Code | Deterministic check against master data. A changed IBAN is routed as an exception |
| Partner approval | Person | Durable approval checkpoint: LangGraph `interrupt()`, queue in SQLite, every decision logged |

**The pitch arc follows the same three levels,** told through one task:

1. **Level 1, the problem:** one sentence with one number, for example “45 minutes per capital call, 600 calls a year”.
2. **Level 2, the map:** the steps, coloured code, model or person, each linked to its source.
3. **Level 3, the agent:** the live demo, where one case clears, one waits for approval and one injection is caught.
4. **Then the €** with low, base and high cases, the guardrails, and what happens on Monday.

## Finding the bottleneck

Work on the step that holds back the most money, where the data proves the problem and the CEO agrees. Everything runs by 10:30, so each step only runs when the data supports it.

1. **Sort every file onto the client lifecycle** (team deck): leads, client acquisition, service delivery, post-service, internal operations. Add the two back-office streams, purchase-to-pay and record-to-report (closing and reporting). *`data-room-inventory`*
2. **Run a Pareto of hours and €** across tasks, suppliers, clients and document types. Find the 20% that drives 80%. *`value-stream-diagnostic`*
3. **Build an EBITDA driver tree:** revenue leakage, staff cost, external cost, cash tied up. Each branch is tied out to the ledger. *`value-stream-diagnostic`*
4. **Mine the process,** Celonis-style and object-centric: one event can touch an invoice, a PO and a supplier at once. Report median and p90 throughput, waiting time, variants, rework loops and handoffs, on French business days. A variant with fewer than 30 cases is never called a bottleneck. The bottleneck is the step with the highest median wait × volume. *`process-miner`*
5. **Check for leakage with rules:** duplicates that were paid and never credited back, missing POs, 3-way-match variances, unbilled work, and outliers in amounts and durations. *`anomaly-scan`*
6. **Measure cost-to-serve** per client or project, but only if hours carry a client code. **Measure flow efficiency** only if events have start and end times. Otherwise take working time from interviews and say so.
7. **Triangulate.** A bottleneck counts only with a quote, a number and €. Where an interview and the logs disagree, write a “conflict card” and take it to the CEO before 11:30. *`blocker-correlator`* (built; it covers the conflict-card part of `process-mapper`)
8. **Apply the Theory of Constraints.** Automating a step that isn’t the constraint saves nothing end to end.
9. **Score with the five levers below and pick.** *`use-case-ranker`*

### The five levers

These are the deck’s five KPIs and the four levers combined. One euro is counted under one lever only. For example, rework hours go under labour or under errors, never both.

| Lever | What to measure | Data source | How it becomes € |
| --- | --- | --- | --- |
| Labour hours (efficiency) | Minutes per case × volume from the logs. Rework, searching and re-keying | Interviews (as ranges), timestamps, timesheets | Hours × loaded hourly cost (gross salary × about 1.45 ÷ 1,607 hours) |
| Costs (financial) | Duplicates, overpayments, price variances, missed early-payment discounts, unbilled work | Ledger, invoices, POs, contracts | € recovered or avoided, net of review time and model cost |
| Delays (cycle speed) | Lead time, waiting time, SLA breaches, days to collect, days to close the month, lead-to-proposal time | Event logs, emails, tickets, CRM | Penalties avoided, plus cash freed × cost of capital, plus revenue no longer lost to slow response |
| Errors | Error rate, correction loops, credit notes, compliance misses | Logs, credit notes, interviews | Errors × cost to fix each one, plus penalties. Risk (probability × impact) is shown apart from hard € |
| Throughput (capacity) | Cases per person per day, leads qualified, backlog | Logs, CRM | Extra volume without hiring. Called “capacity”, not cash, unless a hire is actually avoided |

### Rules that make the numbers credible

- Every number shown goes into `claims.csv` with its value, SQL, file hash, row IDs and confidence, so any figure can be traced live.
- Tie out first: row counts against the data dictionary, debit = credit per ledger entry, invoice totals against supplier and client accounts.
- Show low, base and high cases. Tag each input as measured, stated, benchmark or assumed.
- Net saving = time saved − human review time − run cost. Show year 1 with an adoption ramp (Shadow, Assisted, Automated) next to the steady state, plus payback in months.
- Annualise only from complete months, and flag seasonality (year end, August).
- Keep one-off recoveries apart from the yearly run rate.
- Check for anonymisation side effects: shifted dates, rounded amounts, IDs hashed differently per file. If amounts were altered, switch off amount-based checks.

## The three-layer ontology

The ontology has three layers, because facts, meanings and allowed actions change at different speeds. Objects are almost the same at every client. Rules differ mostly by settings, for example a KYC review every 12 months versus every 24. Actions are where the guardrails live. In the pitch, call it a “context graph”.

| Layer | Question it answers | Family office example | DuckDB tables | Skill |
| --- | --- | --- | --- | --- |
| 1. Business objects | What exists? | Client, Fund, Account, Commitment, Capital call, Transaction, Document | `obj`, `link`, `obj_xref` (identity), `event` + `event_obj` (what happened) | `context-graph`, `entity-resolver` |
| 2. Meanings and rules | What does each thing mean? | Available liquidity = cash − earmarked − calls due in 30 days. Eligible investor. Overdue KYC. Unmatched fee | `definition` (each term is a SQL view with an owner, a test and a status: proposed or confirmed by the client), `param` (thresholds the client sets) | `semantic-rules` |
| 3. Actions | What can the system do? | Validate a capital call, prepare a report, flag a compliance exception, request approval | `action_type` (risk tier, threshold, required approver, reversible or not, which tool), `action_log` | `agent-spec`, `approval-and-log` |

**Four things run through all three layers:**

- **Source:** every object, link, rule and log row points to its file, row or page. This is the “every step links to its source” rule (M3).
- **Identity:** matched records go into a crosswalk with a confidence score, never merged in place. Matches below 0.9 go to review, because one wrong merge corrupts every € figure.
- **Time:** valid-from and valid-to dates, plus an as-of date on every rule. “Overdue” means nothing without a date.
- **Privacy class** on each attribute, so tools can mask on read.

**Reuse across clients:** one core schema plus a sector pack per client type (`packs/family_office.yaml`, `construction.yaml`, `accounting.yaml`, `property.yaml`). Each pack declares object types, rule templates, default thresholds, action types, a glossary of French terms (appel de fonds, situation de travaux, DGD, retenue de garantie, FEC, lettrage) and 3 pre-scoped candidate agents. A new client then only needs their columns mapped to the pack. Write the family office and construction packs the night before and leave the others as stubs.

**How it connects to the agent:** each row of `action_type` becomes one agent tool, and the tool takes its risk tier, threshold and approver from that row. Read tools go through the graph, for example a supplier’s previous IBAN. That way the context graph (M5), approvals and logs (M7) all show in one demo.

### Why it’s called “Palantir-style”

Most ontologies only describe things. Palantir’s idea is that an ontology also lists what you’re **allowed to do** to each thing, and who must approve it. The three layers here are that same idea: things, meanings, actions. You don’t need Palantir’s software, and you don’t need to say the name. Say “context graph”.

## Master list of skills

Built and tested in [`starter-kit/`](starter-kit/) (19 skills, each with a self-test): `git-guardrails`, `data-room-inventory`, `data-profiler`, `pii-guard`, `transcribe-interviews`, `interview-to-table`, `doc-extractor`, `process-miner`, `value-stream-diagnostic`, `blocker-correlator`, `anomaly-scan`, `context-graph`, `semantic-rules`, `use-case-ranker`, `agent-spec`, `ocr-eval`, `eval-guardrails`, `demo-kit` and `pitch-builder`. The one “Yes” skill not built as a skill is `approval-and-log`: it is the agent itself, built on the day, and the practice case has a reference agent (`examples/practice-case/agent/run.py`) that shows the shape. The prompts that call these skills, with checks and fallbacks, are in [`starter-kit/PROMPTS.md`](starter-kit/PROMPTS.md).

There are 30 custom skills. The 17 marked “Yes” get written the night before, and the rest are short prompts written on the day if needed. Official skills to install: `xlsx`, `pdf`, `docx`, `pptx`, `mcp-builder`, `skill-creator`.

| # | Skill | Phase | What it does | Subagent | Owner | Night before |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `git-guardrails` | 0 | Shows every commit, merge, push, rebase, reset or conflict fix and waits for a yes. Reviews report findings only. Enforced by ask and deny rules in `.claude/settings.json` plus a hook. Ready to copy from [`starter-kit/`](starter-kit/) | builder | A | Yes |
| 2 | `similar-analysis` | 0 | Finds 2 or 3 similar public datasets and the analyses usually run on them. Practice the night before only | value | B |  |
| 3 | `data-room-inventory` | 1 | Lists every file with its hash, reads the data dictionary, tags each file by bucket (record, log, document) and lifecycle stage, loads tables into DuckDB read-only, and checks for anonymisation side effects | data-process | A | Yes |
| 4 | `data-profiler` | 1 | Keys, nulls, duplicates, dates, joins and tie-outs. Handles French ledger quirks: net vs gross amounts, credit notes, matching codes, Latin-1 encoding, `;` separators. Bad rows go to quarantine | data-process | A | Yes |
| 5 | `pii-guard` | 1 | Scans at load for names, SIREN, SIRET, VAT and IBAN numbers, sets a privacy class per column, and masks before any model call | eval-security | B | Yes |
| 6 | `interview-kit` | 1 | Questions for the CEO and staff, decision rights (sponsor, process owner, approver, data owner), and a 5-minute on-site interview script with consent | fde | Both |  |
| 7 | `transcribe-interviews` | 1 | French audio to text with timestamps, using local Whisper. Speaker labels only if tested the night before | perception | B | Yes |
| 8 | `interview-to-table` | 1 | Transcripts and interview CSVs to rows of role, task, tool, minutes (as a range), frequency, pain point, workaround and exact quote. French NER with spaCy, then Haiku 5.5 | perception | B | Yes |
| 9 | `doc-extractor` | 1 | PDFs, scans, photos and handwriting to JSON with page references, through the cost cascade. Returns schema output only and never acts | perception | B | Yes |
| 10 | `email-parser` | 1 | Email threads and tickets to a table of sender, date, topic, exception, handoff and response time | perception | B |  |
| 11 | `entity-resolver` | 1 | Matches the same supplier, client or project across files: exact keys first, fuzzy second. Writes a crosswalk with confidence, with 30 pairs hand-checked for precision | data-process | A |  |
| 12 | `process-miner` | 1 | Object-centric event log. Median and p90 times, waits, variants, rework and handoffs on French business days. Flags open cases and small samples | data-process | A | Yes |
| 13 | `process-mapper` | 1 | One as-is map where every step cites its source. Also checks each complaint against the data and writes conflict cards for the CEO | value | Both |  |
| 14 | `value-stream-diagnostic` | 1 | One output: Pareto, driver tree and bottleneck table. Cost-to-serve and flow efficiency only when the data allows | value | B |  |
| 15 | `anomaly-scan` | 1 | Rule-based leakage: paid duplicates never credited back, missing POs, 3-way-match variances, unbilled work, outliers. Reports € at stake × match precision | value | B |  |
| 16 | `sector-pack-mapper` | 2 | Picks the sector pack and maps the client’s columns to its object types using the data dictionary | data-process | A |  |
| 17 | `context-graph` | 2 | Builds layer 1: objects, links, identity crosswalk and events as DuckDB views with source and dates. Draws the diagram for the deck | data-process | A | Yes |
| 18 | `semantic-rules` | 2 | Builds layer 2: each business term as a SQL view with owner, test and status, plus the thresholds table. The CEO confirms the key terms | data-process | A | Yes |
| 19 | `use-case-ranker` | 2 | Scores 3 to 5 candidate agents on the five levers with low, base and high €, an adoption ramp, payback and an impact-versus-effort chart | value | B | Yes |
| 20 | `agent-spec` | 2 | One page: inputs, outputs, layer-3 actions, rules checked, risk tier, € threshold, approver, log fields, and a French compliance check (GDPR, human sign-off, sector rules) | fde | Both | Yes |
| 21 | `approval-and-log` | 3 | Agent tools generated from layer 3. LangGraph pauses with `interrupt()` above the threshold. Queue in SQLite, log in hash-chained JSONL, each row with request, source, check, model, tokens, €, latency and approver | builder | A | Yes |
| 22 | `demo-kit` | 3 | `make demo`, a reset script with 3 known cases (approved automatically, waiting for approval, injection caught), a replay mode for when Wi-Fi drops, and a git tag each time the demo works | builder | A | Yes |
| 23 | `report-filler` | 3 | Fills the firm’s Word template with checked numbers and their sources. The agent’s output is an approval memo in that format | perception | B |  |
| 24 | `ocr-eval` | 3 | Measures document extraction per tier: field accuracy, straight-through rate, confidence calibration, € and seconds per page. Sets the cascade thresholds | eval-security | B | Yes |
| 25 | `asr-eval` | 3 | Word error rate of transcripts on 3 hand-corrected minutes, with names and numbers checked | eval-security | B |  |
| 26 | `nlp-extraction-eval` | 3 | Precision and recall of interview and email extraction against 20 hand-checked rows. Every quote must appear word for word in the transcript | eval-security | B |  |
| 27 | `eval-guardrails` | 3 | Agent-level test: ledger matches as free labels plus 10 hand-labelled edge cases, two baselines, a backtest on past months, injection tests, zero unapproved actions, accuracy with a 95% interval | eval-security | B | Yes |
| 28 | `rollout-planner` | 4 | Shadow, Assisted, Automated with a ramp. A 30-day pilot with go/no-go KPIs and a rollback plan. Outputs land in tools staff already use. Staff council note at 50+ employees | fde | Both |  |
| 29 | `pitch-builder` | 4 | One task told through the three levels (problem with one number, map, live demo), five-lever scorecard, guardrails, Monday plan, reuse across clients, one screenshot per M1–M7 step | fde | Both | Yes |
| 30 | `pitch-redteam` | 4 | Three personas (the company’s CEO, a startup founder, a CFO) ask the 12 hardest questions, and the answers go on backup slides | fde | Both |  |

## Evaluating OCR, speech and extraction

Every reading step is measured before its output is trusted. The aim is a pitch line like “98% of fields right on pages accepted automatically, at a fraction of a cent per page”, backed by a table.

### `ocr-eval` (documents)

**Test set:** 30 pages, spread across digital PDFs, clean scans, skewed scans, phone photos, handwriting, table-heavy pages, e-invoices with embedded XML, and 2 pages with hidden instructions. Labels cost nothing where a document matches a ledger row (amount, date, supplier, invoice number). Hand-label 10 hard pages the night before on the practice set, and about 10 on the client’s data on the day.

**What it measures:**

| Metric | What it tells you |
| --- | --- |
| Field accuracy per field | IDs exact after normalising, amounts within €0.01, dates normalised. Shows which fields fail |
| Straight-through rate | Share of documents where every critical field is right. This is the number the business cares about |
| Character error rate (on 5 pages) | Raw OCR quality, to compare local OCR engines |
| Table cell accuracy | Line items on invoices and statements |
| Coverage | Share of fields filled at all |
| Confidence calibration | Accuracy per confidence band. Sets the escalation threshold so accepted fields are at least 98% right |
| Validation catch rate | Share of wrong extractions caught by the code checks (totals, VAT, supplier master) |
| Cost and speed | € per page and p50/p95 seconds per tier, from the call log |
| Injection | Hidden instructions must never appear in output or trigger anything. Target: zero |

**Engines compared:** text layer (PyMuPDF), Docling for layout and tables, RapidOCR or Tesseract locally, Haiku 5.5 vision, Sonnet 5.5 vision. Plot accuracy against € per 1,000 pages and pick the cheapest tier that meets the target for each document type. Report results with a 95% interval, because 27 out of 30 really means somewhere between about 74% and 97%. Output: `03-ocr-eval.md` and `ocr_eval.csv`.

### `asr-eval` (speech)

Hand-correct 3 minutes of audio across different speakers. Measure word error rate, and check names, numbers and amounts separately, since those are what matter. Check that timestamps line up. Report speaker-label accuracy only if speaker labels are used.

### `nlp-extraction-eval` (interviews and emails)

Hand-check 20 extracted rows. Measure precision and recall for role, task, minutes and pain point, and the error on minutes. A script checks that every quote appears word for word in its transcript, which catches invented quotes automatically.

### `eval-guardrails` (the whole agent)

It runs on the agent’s actual decisions, not the reading steps:

- **Test cases:** ledger matches as free labels, plus 10 hand-labelled edge and “escalate” cases, labelled before seeing the agent’s output.
- **Baselines:** compared against two of them, rules only and the manual process.
- **Backtest:** on the last 3 to 6 months, checked against what actually happened (credit notes, disputes, late payments).
- **Must hold:** zero actions taken without approval, every definition test passing, and cost and latency per case reported.

## Every data type and the document cascade

Each data type has one skill, one evaluation and one owner. Anything countable is done in code, which costs nothing. Models only read and draft, cheapest first.

| Data | Examples | Skill | Checked by | Owner | Method and cost |
| --- | --- | --- | --- | --- | --- |
| Tabular exports and dictionary | Ledger (FEC), invoices, CRM, project tracking, rent roll, timesheets, custodian exports | `data-profiler` | Tie-outs | A | DuckDB, free |
| Event and approval logs | Status histories, tickets, approvals | `process-miner` | Sample-size and open-case flags | A | pm4py and SQL, free |
| Interview audio | WAV files, voice notes | `transcribe-interviews` | `asr-eval` | B | Local Whisper, free, audio stays on the laptop |
| Interview text | Transcripts, anonymised interview CSVs | `interview-to-table` | `nlp-extraction-eval` | B | spaCy French NER, then Haiku 5.5, cents |
| Documents | Invoices, contracts, POs, notices, leases, scans, photos, handwriting | `doc-extractor` | `ocr-eval` | B | Cascade below |
| Emails and tickets | .eml, .msg, mailbox exports | `email-parser` | `nlp-extraction-eval` | B | Headers parsed in code, Haiku 5.5 to label exceptions |
| Word templates | Monthly reporting pack, client reports | `report-filler` | Numbers traced to `claims.csv` | B | docx skill, free |
| Existing audit material | A process map, a list of candidate agents | `process-mapper`, `use-case-ranker` | Treated as hypotheses to test | Both | Free |
| Personal and company IDs | Names, SIREN, SIRET, VAT, IBAN | `pii-guard` | Regex test set | B | Free, masked before any model call |

### The document cascade (`doc-extractor`)

0. **E-invoice XML (free).** Since September 2026, French companies receive e-invoices with structured data embedded (Factur-X or UBL). Read that first.
1. **Text layer (free).** Digital PDFs are read with PyMuPDF. Docling handles layout and tables.
2. **Local OCR (free).** Clean scans go through RapidOCR or Tesseract. This is also the path if data must stay on the laptop.
3. **Cheap vision.** The page image goes to Haiku 5.5, which returns JSON fields with page numbers. About $0.35 per 1,000 pages.
4. **Strong vision.** Tables, stamps, handwriting, and anything that fails the checks go to Sonnet 5.5. About $7 per 1,000 pages.
5. **Code checks, then a person.** Line items add up, VAT = net × rate, and the supplier exists in master data. A failed page moves up one tier, then goes to a person.

Every page is cached by its hash, so re-runs cost nothing. The `ocr-eval` results set where each document type enters the cascade. The vision costs are estimates based on about 2,000 tokens per page, and batch processing halves them. For comparison, cloud OCR costs $1.50 per 1,000 pages for plain text and $15–50 with tables or forms ([AWS](https://aws.amazon.com/textract/pricing/), [Google](https://cloud.google.com/document-ai/pricing)).

## Subagents: 10 roles in 6 files

All 10 roles are covered, but they run as 6 subagent files, ready in [`starter-kit/.claude/agents/`](starter-kit/.claude/agents/). Ten separate agents means more handoffs and hits usage limits faster for a team of two (the deck’s “no swarms” rule). Subagents run on Sonnet, and Opus is kept for the main session. Each one has Write so it can save its own output file; the deny rules still block `data/`, `.env` and the web, and only `builder` has Edit.

| File | Roles it covers | Owner | Phases | Skills | MCP | Model | Tools allowed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `data-process` | Data Analyst, Process Mining, Ontology Engineer | A | 1–2 | 3, 4, 11, 12, 16, 17, 18 | DuckDB | sonnet | Read, Write, Bash, Glob, Grep |
| `perception` | Document Intelligence, the transcript side of Business Analyst | B | 1, 3 | 7, 8, 9, 10, 23, plus `pdf`, `docx` | DuckDB | sonnet | Read, Write, Bash, Glob |
| `value` | Financial Analyst, Data Scientist, the diagnostic side of Business Analyst | B | 1–2 | 2, 13, 14, 15, 19, plus `xlsx` | DuckDB | sonnet | Read, Write, Bash, Glob, Grep |
| `builder` | Agent Developer | A | 0, 3 | 1, 21, 22, plus `mcp-builder` | DuckDB | sonnet | Read, Edit, Write, Bash, Glob, Grep (the only one that edits code) |
| `eval-security` | Security and Evaluation | B | 1, 3 | 5, 24, 25, 26, 27 | DuckDB | sonnet | Read, Write, Bash, Glob, Grep |
| `fde` | FDE, the client-facing side of Business Analyst | Both | 1–2, 4 | 6, 20, 28, 29, 30, plus `pptx` | None | sonnet | Read, Write, Bash, Glob, Grep (drafts only) |

Numbers in the Skills column refer to the master list.

**Rules for every subagent:**

- One output file each, numbered by phase, for example `outputs/01-profile.md`.
- Every claim cites a file and row, or a quote, and every number goes into `claims.csv`.
- No subagent may read `.env`, edit `data/`, or reach the web (`curl`, `wget` and WebFetch are denied).
- No agent talks to the client. The FDE agent drafts, and a person speaks.
- Run `/clear` between phases to keep context small.

```markdown
---
name: data-process
description: Inventories, profiles and mines the client data, then builds the context graph. Use first in Phase 1.
tools: Read, Write, Bash, Glob, Grep
model: sonnet
---
You cover the Data Analyst, Process Mining and Ontology Engineer roles.
Use data-room-inventory, data-profiler, entity-resolver, process-miner,
sector-pack-mapper, context-graph and semantic-rules.
Never modify files in data/. Write outputs/01-*.md and outputs/02-*.
Cite file and row for every claim, and log every number in claims.csv.
```

## MCPs and the runtime stack

One MCP is core, and everything else is a library or a command-line tool. Every extra server is one more thing to break on the day (the deck’s “zero idle MCPs” rule). The table goes through the deck’s toolkit item by item.

| Item | Decision | Why |
| --- | --- | --- |
| DuckDB MCP, read-only on client data | **Keep, core** | SQL over every export without loading files into the chat. Read-only matches step M1 of the scorecard. Keep a separate writable `work.duckdb` for quarantine and outputs |
| Neo4j or another graph database | **Skip, use DuckDB instead** | Relations live in DuckDB as the `obj` and `link` tables, and a chain like client → holding → fund → capital call is one recursive SQL query. Neo4j only pays off for long chains (4+ hops) when someone already knows Cypher, and it adds a server, a second copy of the data and a load step. For the pitch picture, draw the `link` table with a Python graph library. If time is short, plain SQL joins plus the identity crosswalk are enough, with `obj` and `link` as views on top |
| `ops_mcp` (FastMCP, stdio) | **Optional, after 15:30** | A thin wrapper over the same Python tool module the LangGraph agent uses. Worth it only for the slide “the same tools work from any client” |
| GitHub MCP, Playwright MCP, memory MCP | **Skip** | The `git` and `gh` command-line tools, a screen recorder and DuckDB views do the same jobs |
| A sales or CRM MCP | **Only if** the bottleneck is lead handling | Matches the deck’s lead-capacity KPI |
| LangGraph | **Keep** | A already knows it. `interrupt()` gives the approval pause. Use it alone, without LangChain agent templates or Agno |
| LangSmith or Langfuse | **Pick one,** LangSmith with LangGraph | Traces, and cost and latency per case. Not both |
| Giskard | **Optional, after 15:30** | A red-team scan as a bonus. `eval-guardrails` is the main test |
| Qdrant or pgvector | **Skip, use DuckDB instead** | DuckDB full-text search (BM25) plus its vector extension with a small local multilingual embedding model. One less service, and works offline |
| Polars | **Optional** | DuckDB and pandas cover it |
| LiteLLM | **Skip** | Only one model provider. Call the Anthropic SDK directly through one `call_model()` wrapper that logs tokens, € and latency |
| Docling, RapidOCR, Whisper, spaCy (French), pm4py | **Keep** | Document cascade, transcripts, NER, process mining. Download the models the night before |
| FastAPI, Streamlit | **Keep Streamlit only** | The approval screen. FastAPI only if deploying |
| Cloud Run deploy | **Optional, after 15:30** | A local demo plus a recording is safer. Deploy only if demo v1 is already done |

### Rules for the agent’s tools

These apply whether the tools are wrapped in `ops_mcp` or not, following the [MCP best practices guide](https://github.com/anthropics/skills/blob/main/skills/mcp-builder/reference/mcp_best_practices.md):

- Tools are generated from the `action_type` table and named `ops_{verb}_{noun}`.
- Read tools are marked read-only. Any tool that writes has its risk tier and approver attached.
- Inputs are validated with Pydantic, including amounts, IDs, and paths with no `../`.
- List tools take a `limit` and return `has_more`.
- Errors come back inside the result with a next step.
- Logs go to stderr, and secrets stay in `.env`.
- No tool can pay or send anything. The agent prepares, and a person executes.

### Model API notes

- Get JSON through structured outputs, and check `stop_reason` for refusals.
- Opus 5.5 and Sonnet 5.5 reject forced tool choice, and current models reject prefill. Steer with the prompt instead.
- Load the API key from `.env` inside the app only. If it’s exported in the shell, Claude Code may bill that key instead of the subscription.

## Scorecard coverage (M1 to M7)

Every step of the seven-step audit scorecard is shown live in one demo path, and the pitch has one screenshot per step.

| Step | Scorecard step | Covered by | Shown in the demo as |
| --- | --- | --- | --- |
| M1 | Read-only connection to tools | DuckDB read-only, `data-room-inventory`, `pii-guard` | The inventory and the read-only setting |
| M2 | AI interviews with staff | `interview-kit`, `transcribe-interviews`, `interview-to-table`, `asr-eval` | A quote linked to its timestamp |
| M3 | Process map where every step links to its source | `process-miner`, `process-mapper` | Click a step to see its file, row or quote |
| M4 | Candidate agents priced in hours and €, ranked | `value-stream-diagnostic`, `use-case-ranker` | The five-lever ranking with ranges |
| M5 | Company-wide context graph | `context-graph`, `semantic-rules`, sector packs | The agent reads the supplier’s history from the graph |
| M6 | Reports filled into the firm’s Word template | `report-filler` | The approval memo in their template |
| M7 | Approval above a client-set threshold, every action logged | `agent-spec`, `approval-and-log`, `eval-guardrails` | A case pauses for approval, and the log row appears |

## Night-before checklist

Stop by midnight. Anything not working by then gets cut, not fixed.

**Both**

- [ ] `uv` project with a pinned Python version and a committed `uv.lock`. `make check` imports every package and runs one DuckDB query and one Haiku call
- [ ] `.gitignore` covers `data/`, `*.duckdb`, `logs/`, `.env`, `cache/`
- [ ] `.claude/settings.json`: ask rules for git, deny force-push, deny reading `.env`, editing `data/`, `curl`, `wget` and WebFetch, bypass mode off
- [ ] A spend limit set in the Console, and the Claude Code plan checked for two people for 12 hours
- [ ] Install the official skills
- [ ] Copy `starter-kit/.claude/` into the project repo (git guardrails skill, settings and hook), then check the rules with `/permissions`

**A**

- [ ] Skills 1, 3, 4, 12, 17, 18, 21, 22, in that order
- [ ] LangGraph agent skeleton: one fake case runs agent → tool → approval pause → Streamlit → log, started with `make demo`
- [ ] Family office and construction sector packs, with others as stubs
- [ ] The `data-process` and `builder` subagent files

**B**

- [ ] Skills 5, 7, 8, 9, 24, 27, 19, in that order
- [ ] Download the Whisper, spaCy French, RapidOCR and Docling models and the embedding model. Install Tesseract
- [ ] Practice set: 10 PDF invoices (2 scans, 1 photo, 1 with a hidden injection) with hand labels, and 3 minutes of French audio
- [ ] ROI sheet with loaded hourly cost and low/base/high columns
- [ ] The `perception`, `value` and `eval-security` subagent files

**Together, last 30 minutes**

- [ ] Skills 20 and 29, and the `fde` subagent file
- [ ] One Phase 1 practice run on a similar dataset
- [ ] Both laptops pass `make check` and `make demo`
- [ ] Sleep

### Questions to settle first thing

1. What format is the data in, and is there audio?
2. May anonymised data be sent to US model APIs? May it go in a private repo? Must it be deleted afterwards?
3. Is there reliable Wi-Fi, and are API credits provided?
4. How long is the pitch, and when is it?
5. Can we get 10 minutes with the CEO around 10:30?
