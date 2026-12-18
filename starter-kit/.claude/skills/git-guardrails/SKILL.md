---
name: git-guardrails
description: Use before any action that changes the codebase or its history - commit, merge, rebase, push, pull, reset, stash, tag, branch delete, cherry-pick, resolving merge conflicts, opening, reviewing or merging a pull request, deleting files, or changing dependencies. Shows the exact plan and waits for an explicit yes.
---

# Git guardrails

Nothing that changes the codebase or its history happens without the user's explicit "yes" for that exact action. The rules in `.claude/settings.json` and the hook in `.claude/hooks/git-guard.py` enforce this. This skill is how to ask well.

## Needs a "yes" first

- `git commit`, `merge`, `rebase`, `cherry-pick`, `revert`, `push`, `pull`, `reset`, `restore`, `checkout`, `switch`, `stash`, `tag`, `rm`, `mv`, `am`, `apply`
- Deleting or renaming a branch (`git branch -d`, `-D`, `-m`)
- Resolving merge conflicts (see below)
- Pull requests: create, merge, review, comment, close, edit
- Deleting files, adding or removing dependencies (`uv add`, `pip install`), editing CI config

## Never (the user runs these themselves if they really want them)

- Force push (`--force`, `-f`, `--force-with-lease`, `+branch`), `git reset --hard`, `git clean`
- `--no-verify`, or turning hooks off
- Rewriting history on a shared branch, deleting a remote branch
- Editing `.claude/settings.json` or `.claude/hooks/` to weaken these rules
- Running a refused command another way (another git syntax, `sh -c`, Python `subprocess`). If something is refused, stop and ask.

## Fine without asking (read-only)

`git status`, `diff`, `log`, `show`, `blame`, `fetch`, `branch` (list), `git add`, and `gh pr view`, `gh pr diff`, `gh pr list`.

## How to ask

Run `git status --short` and `git diff --stat` first, then show this and wait:

```
About to: git commit
Branch:   feature/approval-threshold
Files:    3 changed (+40 -12)
  M src/agent.py
  M src/tools.py
  A tests/test_threshold.py
Message:  "Add approval threshold check"
Undo:     git reset --soft HEAD~1 (local only, nothing pushed)
Go ahead? (yes / no / change something)
```

- One yes covers one action. A yes for the commit does not cover the push. Ask again for the push.
- Say plainly what cannot be undone, for example "a push is visible to the whole team".
- If the user says "change something", change it and show the plan again.

## Merge conflicts

Never pick a side silently, and never use `--ours`, `--theirs`, `-X ours` or `-X theirs` on the whole tree.

1. List every conflicted file (`git diff --name-only --diff-filter=U`).
2. For each file, show both sides in a few lines and say what each side was trying to do.
3. Suggest a resolution with one line of reasoning.
4. Wait for a yes per file, or one clear "apply all".
5. After resolving, run the tests and show the result before asking to commit.

## Code reviews

A review reports findings only. Do not edit files, push fixes, post comments, approve or request changes unless asked.

Report each finding as: file:line, severity (bug / risk / style), what's wrong, and a suggested fix. Then ask which ones to fix.
