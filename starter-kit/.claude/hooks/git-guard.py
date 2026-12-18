#!/usr/bin/env python3
"""PreToolUse hook for Bash: asks before git and GitHub write actions, blocks
destructive ones. Catches forms the settings rules miss, such as
`git -C repo commit`, `git -c k=v push` and `sh -c "git push"`."""
import json
import re
import sys

GIT = r"\bgit(?:\s+(?:-C\s+\S+|-c\s+\S+|--[\w-]+(?:=\S+)?))*\s+"

BLOCK = [
    (GIT + r"push\b[^;&|\n]*(?:\s--force\b|\s--force-with-lease\b|\s-f\b|\s\+\S)", "force push"),
    (GIT + r"reset\b[^;&|\n]*\s--hard\b", "git reset --hard"),
    (GIT + r"clean\b", "git clean"),
    (GIT + r"push\b[^;&|\n]*\s(?:--delete\b|-d\b|:\S)", "deleting a remote branch"),
    (GIT + r"filter-branch\b", "rewriting history"),
    (r"\bgit\b[^;&|\n]*\s--no-verify\b", "--no-verify"),
]

ASK = [
    (GIT + r"(commit|merge|rebase|cherry-pick|revert|push|pull|reset|restore|checkout|switch"
           r"|stash|tag|rm|mv|am|apply|mergetool|update-ref)\b", "git {0}"),
    (GIT + r"branch\s+(?:-d|-D|-m|-M|--delete|--move)\b", "deleting or renaming a branch"),
    (r"\bgh\s+pr\s+(create|merge|review|comment|close|edit|ready)\b", "gh pr {0}"),
    (r"\bgh\s+issue\s+(comment|close|edit|create)\b", "gh issue {0}"),
    (r"\bgh\s+api\b", "a GitHub API call"),
]


def decide(cmd):
    for pattern, label in BLOCK:
        if re.search(pattern, cmd):
            return "deny", f"Blocked by git-guardrails: {label}. Ask the user to run it themselves."
    for pattern, label in ASK:
        m = re.search(pattern, cmd)
        if m:
            what = label.format(*m.groups()) if m.groups() else label
            return "ask", f"git-guardrails: {what} needs the user's yes."
    return None, None


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    if data.get("tool_name") != "Bash":
        return 0
    cmd = (data.get("tool_input") or {}).get("command") or ""
    decision, reason = decide(cmd)
    if decision:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
