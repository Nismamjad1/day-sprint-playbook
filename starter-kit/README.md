# Starter kit

Files to copy into the project repo the night before.

```
.claude/
  settings.json                     ask and deny rules, bypass mode off, hook registration
  hooks/git-guard.py                catches git and GitHub commands the rules miss
  skills/
    git-guardrails/                 how Claude asks before changing the codebase
    data-profiler/                  profiles every table read-only, ledger tie-out, join coverage
    use-case-ranker/                prices candidates on the five levers, low/base/high, payback
    agent-spec/                     the three levels + action_type guardrail table, with a checker
    doc-extractor/                  document cost cascade with code checks after every tier
    pitch-builder/                  3-minute outline, checks every slide number against claims.csv
requirements.txt                    Python packages for the skills
```

| Skill | When | Tested with |
| --- | --- | --- |
| `data-profiler` | 09:00, first thing | French ledger (`;`, comma decimals, one unbalanced entry), Latin-1 invoices with a duplicate, Excel supplier master |
| `use-case-ranker` | 10:30-11:00 | Two example candidates, base case checked by hand |
| `agent-spec` | 11:00-11:30 | The capital call example passes; a broken spec gives 5 errors |
| `doc-extractor` | 09:00-10:30 and the build | `selftest.py`: 6 documents (digital, bad totals, hidden instruction, Factur-X, scan, changed IBAN) |
| `pitch-builder` | 17:15 | A Markdown pitch and a .pptx, with untraced numbers caught |

## Install

```bash
cp -R starter-kit/.claude /path/to/project/
cp starter-kit/requirements.txt /path/to/project/
chmod +x /path/to/project/.claude/hooks/git-guard.py
cd /path/to/project && uv venv && uv pip install -r requirements.txt
python .claude/skills/doc-extractor/scripts/selftest.py     # should print "all passed"
```

Then open Claude Code in the project and run `/permissions` to check the rules loaded.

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
