# Starter kit

Files to copy into the project repo the night before.

```
.claude/
  settings.json                     ask and deny rules, bypass mode off, hook registration
  hooks/git-guard.py                catches git and GitHub commands the rules miss
  skills/git-guardrails/SKILL.md    how Claude asks before changing the codebase
```

## Install

```bash
cp -R starter-kit/.claude /path/to/project/
chmod +x /path/to/project/.claude/hooks/git-guard.py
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
