#!/usr/bin/env python3
"""PreToolUse guard: enforces the hard rules in code, not only in prompts.

Blocks (exit code 2, reason on stderr -> shown to Claude):
  1. Review desk (Google Sheets, the agent's TWO tabs of the team's file, from
     config/settings.yaml → sheets: `tab` = ideas, `calendar_tab` = Content Calendar):
     any call on another spreadsheet, or reading/writing any other tab; any write of the value
     "Approved"; in the ideas tab any write to the human-only columns (Approved by / Approved at /
     Planned publish date), or to Requires owner approval / Status except creating a row with
     Status = New; in the calendar tab any write to Owner / Publish date / Published URL, or a
     Status other than Drafting / Ready for review (never Scheduled / Published); any
     delete/clear/copy; any structural change (formulas, dimensions, batch requests) during a run.
     Notion (kept in case the desk moves back): writes setting Status = Approved or filling
     Approved by / at; tools that delete, move, restore, archive or trash content.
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
SHEETS_RE = re.compile(r"sheet|spreadsheet", re.I)
SHEETS_READ_RE = re.compile(r"^(get|read|list|search|batch_?get|find)", re.I)
SHEETS_DESTRUCTIVE_RE = re.compile(r"(delete|clear|remove|trash|cut|copy|duplicate)", re.I)
SHEETS_VALUES_RE = re.compile(r"(update|append|write|batch_?update)_?values?$", re.I)
# Must match scripts/sheets_rows.py (tests/test_hooks.py checks it). Tab, spreadsheet and sheet ids
# come from config/settings.yaml → sheets (read with a regex: stdlib only).
IDEAS_STATUS_COL = 25        # Z; Y (24) = Requires owner approval
IDEAS_FIRST_GUARDED_COL = 24  # Y..Z writable only when creating a row with Status = New
IDEAS_LAST_COL = 28          # AC; AA..AC are human-only
# Must match scripts/content_rows.py (Content Calendar tab).
CAL_STATUS_COL = 13          # N; written only on create, Drafting / Ready for review
CAL_LAST_COL = 16            # Q; O..Q are human-only
CAL_AGENT_STATUSES = ("Drafting", "Ready for review")
SHEETS_EXEMPT_KEYS = {"datavalidation", "setdatavalidation", "condition", "addconditionalformatrule",
                      "updateconditionalformatrule", "conditionalformats", "booleanrule", "rule"}
A1_RE = re.compile(r"^(?:'?(?P<sheet>[^'!]+)'?!)?(?P<c1>[A-Za-z]{1,3})?(?P<r1>\d+)?"
                   r"(?::(?P<c2>[A-Za-z]{1,3})?(?P<r2>\d+)?)?$")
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


def _col(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _walk_values(value, path=()):
    """Yield (path, string) for every string, skipping validation / formatting rule subtrees."""
    if isinstance(value, str):
        s = value.strip()
        if s[:1] in "{[":
            try:
                yield from _walk_values(json.loads(s), path)
                return
            except ValueError:
                pass
        yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            if str(k).lower() in SHEETS_EXEMPT_KEYS:
                continue
            yield from _walk_values(v, path + (str(k),))
    elif isinstance(value, list):
        for v in value:
            yield from _walk_values(v, path)


def _range_dicts(value):
    """Yield every dict that carries an A1 range (top level or nested batch entries)."""
    if isinstance(value, str) and value.strip()[:1] in "{[":
        try:
            value = json.loads(value)
        except ValueError:
            return
    if isinstance(value, dict):
        if any(k in value for k in ("range", "ranges", "a1_range", "a1Range")):
            yield value
        for v in value.values():
            if isinstance(v, (dict, list, str)):
                yield from _range_dicts(v)
    elif isinstance(value, list):
        for v in value:
            yield from _range_dicts(v)


def sheets_config(project: Path) -> dict:
    """spreadsheet_id / tab / sheet_id / calendar_tab / calendar_sheet_id from `sheets:` in settings."""
    cfg = {"spreadsheet_id": "", "tab": "", "sheet_id": None, "calendar_tab": "", "calendar_sheet_id": None}
    try:
        text = (project / "config" / "settings.yaml").read_text(encoding="utf-8")
    except OSError:
        return cfg
    m = re.search(r"(?ms)^sheets:\s*\n((?:[ \t]+.*\n?|\s*\n)*)", text)
    block_text = m.group(1) if m else ""
    for key in cfg:
        km = re.search(rf"(?m)^[ \t]+{key}:[ \t]*(?:\"([^\"]*)\"|'([^']*)'|([^#\n]*))", block_text)
        if km:
            val = next((g for g in km.groups() if g is not None), "").strip()
            cfg[key] = val
    for key in ("sheet_id", "calendar_sheet_id"):
        sid = str(cfg[key] or "").strip()
        cfg[key] = int(sid) if sid.lstrip("-").isdigit() else None
    return cfg


def _tabs(cfg: dict) -> dict:
    """tab name -> last column index, for the agent's own tabs."""
    tabs = {cfg["tab"]: IDEAS_LAST_COL} if cfg["tab"] else {}
    if cfg.get("calendar_tab"):
        tabs[cfg["calendar_tab"]] = CAL_LAST_COL
    return tabs


def _a1_parts(rng: str, tabs):
    """(sheet, c1, c2, r1, r2) or None when not A1. A range without a tab name gets sheet None.
    `tabs` maps the agent's tab names to their last column (a bare str = the ideas tab)."""
    if isinstance(tabs, str):
        tabs = {tabs: IDEAS_LAST_COL}
    rng = rng.strip().replace("$", "")
    bare = rng.strip("'").replace("''", "'")
    if "!" not in rng and bare in tabs:
        return bare, 0, tabs[bare], None, None
    m = A1_RE.match(rng)
    if not m:
        return None
    sheet = m.group("sheet").replace("''", "'").strip() if m.group("sheet") else None
    last = tabs.get(sheet, IDEAS_LAST_COL)
    c1 = _col(m.group("c1")) if m.group("c1") else 0
    c2 = _col(m.group("c2")) if m.group("c2") else (c1 if m.group("c1") and ":" not in rng else last)
    r1 = int(m.group("r1")) if m.group("r1") else None
    r2 = int(m.group("r2")) if m.group("r2") else (r1 if ":" not in rng else None)
    return sheet, c1, c2, r1, r2


def _a1_ranges(tool_input):
    """Every A1 range string in the input, with the values that go with it."""
    top_values = tool_input.get("values") if isinstance(tool_input, dict) else None
    for d in _range_dicts(tool_input):
        rngs = d.get("range") or d.get("ranges") or d.get("a1_range") or d.get("a1Range")
        for rng in (rngs if isinstance(rngs, list) else [rngs]):
            if isinstance(rng, str):
                yield rng, d.get("values", top_values)


def _check_calendar_columns(parts, values) -> None:
    _, c1, c2, r1, r2 = parts
    if r1 == 1 and r2 == 1:
        return  # header row (setup)
    if c2 < CAL_STATUS_COL:
        return
    if c2 > CAL_STATUS_COL:
        block("the agent never writes the calendar's human columns (Owner / Publish date / Published URL).")
    if not isinstance(values, list) or not values:
        block("calendar writes reaching the Status column must carry the values "
              "(Drafting / Ready for review, on row creation only).")
    for row in values:
        if not isinstance(row, list):
            continue
        pos = CAL_STATUS_COL - c1
        if 0 <= pos < len(row) and str(row[pos]).strip().lstrip("'") not in CAL_AGENT_STATUSES:
            block("in the Content Calendar the agent may only write Status = Drafting or Ready for review. "
                  "Only a human sets Scheduled / Published, and the agent never posts.")


def _check_columns(parts, values, calendar_tab: str = "") -> None:
    if calendar_tab and parts[0] == calendar_tab:
        _check_calendar_columns(parts, values)
        return
    _, c1, c2, r1, r2 = parts
    if r1 == 1 and r2 == 1:
        return  # header row (setup)
    if c2 < IDEAS_FIRST_GUARDED_COL:
        return
    if c2 > IDEAS_STATUS_COL:
        block("the agent never writes the human-only columns "
              "(Approved by / Approved at / Planned publish date). Only a human approves ideas.")
    if not isinstance(values, list) or not values:
        block("writes reaching the Status column must carry the values (Status = New on row creation only).")
    for row in values:
        if not isinstance(row, list):
            continue
        pos = IDEAS_STATUS_COL - c1
        if 0 <= pos < len(row) and str(row[pos]).strip().lstrip("'") != "New":
            block("the agent may only write Status = New (when creating an idea row). "
                  "Only a human changes Status.")


def check_sheets(tool: str, tool_input, project: Path) -> None:
    action = tool.split("__")[-1]
    if not isinstance(tool_input, dict):
        tool_input = {}
    if SHEETS_DESTRUCTIVE_RE.search(action):
        block(f"'{action}' would delete, clear or copy spreadsheet content; ask a human to do it in Google Sheets.")
    for k, v in _walk(tool_input):
        if isinstance(k, str) and re.match(r"^(delete|clear|cut|duplicate|updatespreadsheetproperties)", k, re.I):
            block(f"'{k}' is not allowed on the team's spreadsheet; ask a human to do it.")
        if isinstance(k, str) and k.lower() == "allsheets" and v is True:
            block("requests across all tabs are not allowed; the agent works only in its own tab.")

    cfg = sheets_config(project)
    tab = cfg["tab"]
    tabs = _tabs(cfg)
    own_ids = {i for i in (cfg["sheet_id"], cfg["calendar_sheet_id"]) if i is not None}
    if not cfg["spreadsheet_id"] or not tab:
        block("config/settings.yaml → sheets.spreadsheet_id / tab is not set; set it before using Google Sheets.")
    for k, v in _walk(tool_input):
        if isinstance(k, str) and k.lower() in ("spreadsheetid", "spreadsheet_id", "destinationspreadsheetid") \
                and isinstance(v, str) and v.strip() != cfg["spreadsheet_id"]:
            block(f"only the configured spreadsheet ({cfg['spreadsheet_id']}) may be used.")

    names = " / ".join(f"'{t}'" for t in tabs)
    for rng, values in _a1_ranges(tool_input):
        parts = _a1_parts(rng, tabs)
        if parts is None or parts[0] is None or parts[0] not in tabs:
            block(f"range '{rng}' is outside the agent's tabs ({names}). The agent never reads or writes other "
                  f"tabs of the team's spreadsheet; always prefix ranges with the tab name and !.")
    if tool_input.get("includeGridData") and not tool_input.get("ranges"):
        block(f"includeGridData needs explicit ranges on {names} (other tabs are off limits).")

    for k, v in _walk(tool_input):
        if isinstance(k, str) and k.lower() in ("sheetid", "sourcesheetid") and isinstance(v, int) \
                and not isinstance(v, bool) and v not in own_ids:
            if cfg["sheet_id"] is None and k.lower() == "sheetid":
                continue  # allowed only inside addSheet (checked below) before the id is known
            block(f"sheetId {v} is not one of the agent's tabs ({names}; ids {sorted(own_ids)}).")
    for k, v in _walk(tool_input):
        if isinstance(k, str) and k.lower() == "addsheet" and isinstance(v, dict):
            title = ((v.get("properties") or {}).get("title") or "").strip()
            if title not in tabs:
                block(f"the agent may only add its own tabs ({names}).")
    if cfg["sheet_id"] is None and isinstance(tool_input.get("requests"), (list, str)):
        reqs = tool_input["requests"]
        if isinstance(reqs, str):
            try:
                reqs = json.loads(reqs)
            except ValueError:
                reqs = []
        for req in reqs if isinstance(reqs, list) else []:
            if isinstance(req, dict) and set(req) - {"addSheet"}:
                block("set sheets.sheet_id in config/settings.yaml (after adding the tab) before other "
                      "spreadsheet requests.")

    if SHEETS_READ_RE.search(action):
        return
    if (project / "data" / ".run_active").exists() and not SHEETS_VALUES_RE.search(action):
        block(f"'{action}' changes the spreadsheet's structure; during a run only cell values are written "
              "(update_values). Do structural changes in a setup session (sheets-sync procedure E).")
    for _, v in _walk_values(tool_input):
        t = v.strip().lstrip("'").strip().lower()
        if t == "approved" or re.fullmatch(r'=\s*"approved"\s*', t):
            block("the agent must never write 'Approved'. Only a human approves ideas.")
    for rng, values in _a1_ranges(tool_input):
        _check_columns(_a1_parts(rng, tabs), values, cfg["calendar_tab"])


def check_mcp(tool: str, tool_input, project: Path = Path(".")) -> None:
    parts = tool.split("__")
    server = parts[1] if len(parts) > 1 else tool
    action = parts[-1]
    if NOTION_RE.search(server):
        check_notion(tool, tool_input)
        return
    if SHEETS_RE.search(server) or SHEETS_RE.search(action):
        check_sheets(tool, tool_input, project)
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
        check_mcp(tool, tool_input, project)
    elif tool == "Bash":
        check_bash(str(tool_input.get("command", "")), project)
    elif tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        check_write(tool_input, project)
    sys.exit(0)


if __name__ == "__main__":
    main()
