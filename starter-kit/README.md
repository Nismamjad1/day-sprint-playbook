# Starter kit

Files to copy into the project folder the night before.

## How to use

1. Copy `starter-kit/.claude/` and `requirements.txt` into the folder you'll work in (steps under [Install](#install)).
2. Open Claude Code in that folder. It finds the skills on its own.
3. Ask in plain words, for example "profile the files in data/", "where do cases wait in the event log?" or "rank these use cases by €". Claude picks the matching skill. You can also name one: "use process-miner on data/events.csv".
4. Every skill writes to `outputs/` and adds the numbers it measures to `claims.csv`, so each number on a slide can be traced back.

```
.claude/
  settings.json                     ask and deny rules, bypass mode off, hook registration
  hooks/git-guard.py                catches git and GitHub commands the rules miss
  skills/
    git-guardrails/                 how Claude asks before changing the codebase
    data-profiler/                  profiles every table read-only, ledger tie-out, join coverage
    transcribe-interviews/          French audio to timestamped transcripts, locally
    interview-to-table/             transcripts to role, task, minutes, frequency, pain, exact quote
    process-miner/                  waits, rework, handoffs and paths from an event log
    value-stream-diagnostic/        hours Pareto, load per role, the constraint, EBITDA tree from the ledger
    blocker-correlator/             each stated rule checked against the data, and which blockers add delay
    anomaly-scan/                   duplicates, outliers, changed IBANs, weekend payments, Benford
    doc-extractor/                  document cost cascade with code checks after every tier
    ocr-eval/                       extraction accuracy with 95% intervals, false acceptances, cost per page
    use-case-ranker/                prices candidates on the five levers, low/base/high, payback
    agent-spec/                     the three levels + action_type guardrail table, with a checker
    pitch-builder/                  3-minute outline, checks every slide number against claims.csv
requirements.txt                    Python packages for the skills
BOTTLENECK_RUNBOOK.md               09:00-11:30, the order of skills and queries to find the bottleneck
EDGE_CHECKLIST.md                   8 things that set a team apart, how to do each, which skill
examples/practice-case/             fictional data room + answer key to rehearse the runbook (bash run_dry_run.sh)
```

**Rehearse first:** `cd examples/practice-case && bash run_dry_run.sh` runs the whole runbook on fictional data in about a minute. Compare with its [answer key](examples/practice-case/README.md).

| Skill | When | Tested with |
| --- | --- | --- |
| `data-profiler` | 09:00, first thing | French ledger (`;`, comma decimals, one unbalanced entry), Latin-1 invoices with a duplicate, Excel supplier master |
| `transcribe-interviews` | 09:00, if there is audio | `selftest.py`: subtitle and text import, output format (no speech model needed) |
| `interview-to-table` | 09:20 | `selftest.py`: French durations and frequencies, invented quotes dropped |
| `process-miner` | 09:30 | `selftest.py`: 60-case French invoice log with a known approval wait, a loop, bad rows; claims SQL re-run in DuckDB |
| `value-stream-diagnostic` | 09:50 | `selftest.py`: 4 tasks with known ABC classes, a constraint from a process-miner folder, a balanced FEC (EBITDA €240k) |
| `blocker-correlator` | 10:05 | `selftest.py`: 12 wires, 4 above the limit signed by the wrong role (€320,000), a KYC blocker adding 152 h vs 43 h |
| `anomaly-scan` | 10:15 | `selftest.py`: planted duplicate, same reference twice, outlier, weekend payment, changed IBAN, bad IBAN checksum |
| `doc-extractor` | 09:00-10:30 and the build | `selftest.py`: 6 documents (digital, bad totals, hidden instruction, Factur-X, scan, changed IBAN) |
| `ocr-eval` | After a first extraction run | `selftest.py`: 10 fake documents with known errors, an accepted injection, cost log |
| `use-case-ranker` | 10:30-11:00 | Two example candidates, base case checked by hand |
| `agent-spec` | 11:00-11:30 | The capital call example passes; a broken spec gives 5 errors |
| `pitch-builder` | 17:15 | `selftest.py`: rounding, % as share, units must agree ("1 document" never matches a 0.92 share), no-claim lines |

Run every self-test in one go:

```bash
for t in .claude/skills/*/scripts/selftest.py; do python "$t" | tail -1; done
```

## Install

```bash
cp -R starter-kit/.claude /path/to/project/
cp starter-kit/requirements.txt /path/to/project/
chmod +x /path/to/project/.claude/hooks/git-guard.py
cd /path/to/project && uv venv && uv pip install -r requirements.txt
python .claude/skills/doc-extractor/scripts/selftest.py     # should print "all passed"
```

Then open Claude Code in the project and run `/permissions` to check the rules loaded.

## MCP servers (3 tonight)

Run these in the project folder. They are saved for this folder on your laptop only (the default `local` scope), so each teammate runs them once.

**1. DuckDB, read-only.** Claude queries the client tables with SQL. Needs `uv`.

```bash
mkdir -p work && python -c "import duckdb; duckdb.connect('work/sprint.duckdb').close()"
claude mcp add duckdb --transport stdio -- uvx mcp-server-motherduck --db-path "$(pwd)/work/sprint.duckdb"
```

A local file is opened read-only unless you add `--read-write`, so don't. The path must be absolute. Your scripts load data into `work/sprint.duckdb`, and the MCP only reads it. Read-only still lets DuckDB read files on the laptop, which is what you want for `read_csv('data/...')`.

**2. GitHub.** Commits, pull requests and issues. Make a fine-grained personal access token for this one repo only, then:

```bash
claude mcp add --transport http github https://api.githubcopilot.com/mcp/ -H "Authorization: Bearer $GITHUB_PAT"
```

Set `GITHUB_PAT` in your terminal first. Don't write the token in a file in the repo. For read-only access use `https://api.githubcopilot.com/mcp/readonly` instead. The git guardrails still ask before commits and merges.

**3. Playwright.** Clicks through the demo app to test it, takes screenshots, records a backup video.

```bash
claude mcp add playwright -- npx @playwright/mcp@latest --caps=devtools --output-dir outputs/playwright
```

`--caps=devtools` turns on the video tools. Needs Node.js.

**Check they work:** run `claude mcp list` in the terminal, or type `/mcp` inside Claude Code. All three should show as connected. Then ask "list the tables in DuckDB" as a quick test.

The agent's own safe actions (`ops_mcp`) are built on the day, in the build phase.

## What it does

| Action | Result |
| --- | --- |
| `git status`, `diff`, `log`, `show`, `blame`, `fetch`, `add`, `gh pr view` | Runs without asking |
| Commit, merge, rebase, push, pull, reset, restore, checkout, switch, stash, tag, cherry-pick, branch delete or rename | Asks first, even in auto mode |
| Resolving merge conflicts | Shows both sides per file and waits for a yes |
| Pull requests: create, merge, review, comment, close | Asks first. Reviews report findings only |
| `rm`, `uv add`, `pip install`, editing `.github/` | Asks first |
| Force push, `reset --hard`, `git clean`, `--no-verify`, deleting a remote branch | Blocked. Run it yourself if you really need it |
| Reading `.env`, editing `data/`, `curl`, `wget`, WebFetch | Blocked |
| Editing `.claude/settings.json` or the hook | Blocked |

The hook also catches other forms, like `git -C repo commit` or `sh -c "git push"`.

The `curl`, `wget` and WebFetch blocks keep client data from leaving the laptop. If you need to install something with `curl`, run it yourself in the terminal, or remove those lines while setting up.
