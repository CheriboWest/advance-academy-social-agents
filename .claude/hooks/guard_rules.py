#!/usr/bin/env python3
"""PreToolUse guard: enforces the hard rules in code, not only in prompts.

Blocks (exit code 2, reason on stderr -> shown to Claude):
  1. Any Notion *write* that sets Status = Approved, or fills "Approved by" / "Approved at";
     any Notion tool that deletes, moves, restores, archives or trashes content.
  2. Any tool from a social-media / publishing server, any "publish/schedule post" style tool,
     and Bash commands that call social-media APIs.
  3. `git push` to main/master, force pushes and branch deletion, always; and any `git push`
     from Bash while a run is active (state is pushed only by scripts/state_io.py).
  4. While a daily run is active (data/.run_active exists): Edit/Write outside data/.

Stdlib only. Reads the hook payload (JSON) from stdin.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

NOTION_RE = re.compile(r"notion", re.I)
NOTION_READ_RE = re.compile(r"(search|fetch|query|get|list|retrieve|read)", re.I)
NOTION_DESTRUCTIVE_RE = re.compile(r"(delete|move|restore|trash|archive)", re.I)
SOCIAL_SERVER_RE = re.compile(
    r"(facebook|instagram|threads|tiktok|youtube|buffer|linkedin|twitter|x_com|manychat|hootsuite|"
    r"meta_graph|metaapi|pinterest|bluesky|mastodon|later_com|sprout)", re.I)
PUBLISH_TOOL_RE = re.compile(r"(publish|schedule|create|send|upload)[_-]?(post|reel|video|tweet|story|media|status)", re.I)
SOCIAL_HOSTS_RE = re.compile(
    r"(graph\.facebook\.com|graph\.instagram\.com|open\.tiktokapis\.com|open-api\.tiktok\.com|"
    r"googleapis\.com/(upload/)?youtube|api\.buffer\.com|api\.linkedin\.com|api\.twitter\.com|api\.x\.com|"
    r"graph\.threads\.net|api\.manychat\.com)", re.I)
GIT_PUSH_RE = re.compile(r"\bgit\b(\s+-\S+(\s+\S+)?)*\s+push\b(?P<args>[^;&|\n]*)")
PROTECTED_PUSH_RE = re.compile(
    r"(\s|:|/)(main|master)\b|\s(-f|--force|--force-with-lease|--mirror|--delete|-d)\b|\s\+\S")
APPROVED_TEXT_RE = re.compile(r"\bstatus\b[\"'\s:=]{1,8}approved\b", re.I)
# Notion MCP writes dates as "date:<Property>:start" / ":end" / ":is_datetime"
APPROVAL_FIELD_RE = re.compile(r"^(date:)?approved[ _-]?(by|at)(:[a-z_]+)?$", re.I)


def block(reason: str) -> None:
    print(f"BLOCKED by .claude/hooks/guard_rules.py: {reason}", file=sys.stderr)
    sys.exit(2)


def _walk(value, key=None):
    """Yield (key, value) pairs recursively; JSON strings are parsed and walked too."""
    if isinstance(value, str):
        s = value.strip()
        if s[:1] in "{[":
            try:
                yield from _walk(json.loads(s), key)
                return
            except ValueError:
                pass
        yield key, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield k, v
            yield from _walk(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v, key)


def _is_approved(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() == "approved"
    if isinstance(value, dict):
        for k in ("name", "value", "status", "select"):
            if k in value and _is_approved(value[k]):
                return True
    if isinstance(value, list):
        return any(_is_approved(v) for v in value)
    return False


def check_notion(tool: str, tool_input) -> None:
    action = tool.split("__")[-1]
    if NOTION_DESTRUCTIVE_RE.search(action):
        block(f"'{action}' would delete, move or restore Notion content; the agent never does that. "
              "Ask a human to do it in Notion.")
    if isinstance(tool_input, dict) and tool_input.get("allow_deleting_content") is True:
        block("this Notion edit would delete child pages or databases; ask a human to do it in Notion.")
    for k, v in _walk(tool_input):
        if isinstance(k, str) and k.lower() in ("archived", "in_trash", "is_archived") and v is True:
            block("archiving/trashing Notion pages is not allowed; ask a human to do it in Notion.")
    if NOTION_READ_RE.search(action):
        return  # reads may filter on Status = Approved
    for k, v in _walk(tool_input):
        if isinstance(k, str) and k.strip().lower() == "status" and _is_approved(v):
            block("the agent must never set a Notion Status to Approved. Only a human approves ideas.")
        if isinstance(k, str) and APPROVAL_FIELD_RE.match(k.strip()) and v not in (None, "", [], {}):
            block("the agent must never fill 'Approved by' / 'Approved at'. Only a human approves ideas.")
    if APPROVED_TEXT_RE.search(json.dumps(tool_input, ensure_ascii=False)):
        block("this Notion write appears to set Status to Approved. Only a human approves ideas.")


def check_mcp(tool: str, tool_input) -> None:
    parts = tool.split("__")
    server = parts[1] if len(parts) > 1 else tool
    action = parts[-1]
    if NOTION_RE.search(server):
        check_notion(tool, tool_input)
        return
    if SOCIAL_SERVER_RE.search(server):
        block(f"tools from '{server}' are not allowed: the agent never posts to social media.")
    if PUBLISH_TOOL_RE.search(action):
        block(f"'{action}' looks like publishing content; the agent never posts to social media.")


def check_bash(command: str, project: Path) -> None:
    if SOCIAL_HOSTS_RE.search(command):
        block("calling social-media APIs is not allowed; the agent never posts to social media.")
    for m in GIT_PUSH_RE.finditer(command):
        if (project / "data" / ".run_active").exists():
            block("no git push during a run. State is pushed only by "
                  "`python3 -m scripts.state_io commit` (to the state branch).")
        if PROTECTED_PUSH_RE.search(" " + m.group("args")):
            block("pushing to main/master, force-pushing or deleting branches is not allowed. "
                  "Push a feature branch and open a pull request.")


def check_write(tool_input: dict, project: Path) -> None:
    if not (project / "data" / ".run_active").exists():
        return
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    target = Path(path)
    if not target.is_absolute():
        target = project / target
    try:
        target.resolve().relative_to((project / "data").resolve())
    except ValueError:
        block(f"during a daily run only files under data/ may be written (tried: {path}).")


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        sys.exit(0)  # malformed payload: let Claude Code's own handling decide
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {}) or {}
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".")

    if tool.startswith("mcp__"):
        check_mcp(tool, tool_input)
    elif tool == "Bash":
        check_bash(str(tool_input.get("command", "")), project)
    elif tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        check_write(tool_input, project)
    sys.exit(0)


if __name__ == "__main__":
    main()
