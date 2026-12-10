# SETUP – run the agent from a (new) Claude account in ~15 minutes

Everything the agent needs is in this repo except five things that live in Claude / Google / GitHub
settings. Do them in order.

## 1. GitHub access (2 min)
- The Claude account must have GitHub connected and the **Claude GitHub App** installed on this
  repository, with write access (the run pushes the `state` branch).
- Nothing to create: the first run creates the `state` branch itself. If the platform refuses pushes
  to `state` (some setups only allow `claude/*` branches), `scripts/state_io.py` automatically falls
  back to `claude/state` and the brief says so; then set `state_branch: claude/state` in
  `config/settings.yaml`.
- Do **not** delete the `state` branch: it holds processed items, source health and yesterday's
  sponsor-register snapshot. Deleting it = next run starts fresh (baseline, last 7 days re-analysed).

## 2. Cloud environment (4 min)
claude.ai/code → environment menu → create (or edit) an environment, e.g. `advance-academy`:

**Network access: Limited**, keep **Allow package managers** ticked (pip), keep MCP servers allowed,
and add these **Allowed domains** (all verified on 2026-12-09):
```
www.gov.uk
assets.publishing.service.gov.uk
www.legislation.gov.uk
questions-statements-api.parliament.uk
questions-statements.parliament.uk
bills-api.parliament.uk
bills.parliament.uk
committees-api.parliament.uk
committees.parliament.uk
publications.parliament.uk
www.ons.gov.uk
```
Manual links (pasted in the agent's tab) are fetched from whatever domain you paste; add a domain here if
you paste from it often (e.g. `luminate.prospects.ac.uk`, `targetjobs.co.uk`, `ise.org.uk`,
`www.ukcisa.org.uk`). If a domain is not allowed, the item is still created from your note.
GitHub is reachable by default.

**Setup script:**
```bash
if [ -d advance-academy-social-agents ]; then (cd advance-academy-social-agents && pip install -r requirements.txt); fi
```
**Environment variables / secrets:** none.

## 3. Google Sheets review desk (5 min, free)
The agent uses **one tab, `Content AI Agent`,** in the team's spreadsheet
"Tool tracking table (Official)" and never touches the other tabs (hook-enforced).
1. claude.ai → Settings → Connectors (https://claude.ai/customize/connectors) → connect
   **Google Sheets** with an account that can edit that file.
2. `config/settings.yaml → sheets`: `spreadsheet_id` (between `/d/` and `/edit`), `tab`, and
   `sheet_id` (numeric id of the tab, filled in when the tab is created). Same file for a new
   account: nothing to change.
3. Create the tab, header, dropdowns and filter views. Either:
   - open an interactive cloud session on this repo and say *"Use the sheets-sync skill, procedure E"*, or
   - follow `docs/sheets-setup.md` by hand.
4. Check the connector's tool names. `.claude/settings.json` allows
   `mcp__Google_Sheets__get_spreadsheet`, `__get_values`, `__update_values`. If the session shows
   different names (e.g. another server prefix), edit those three lines. The safety hook matches
   any server/tool name containing "sheet", so it does not depend on exact names.

Column order in the agent's tab is fixed (`scripts/sheets_rows.py`): never insert or move
columns there. Humans edit only *Status*, *Approved by*, *Approved at*, *Planned publish date*
(and may untick *Requires owner approval*). Immigration ideas: only Vi approves.
To have a link analysed: add a row with Item ID empty, the URL in *Sources*, a note in *Title*.

Optional: Slack connector + `delivery.slack.enabled: true` and a channel in `config/settings.yaml`
(also add an allow rule for the Slack send tool). Not needed for Phase 1.

## 4. Test once by hand (3 min + run time)
Open a new cloud session on this repo in the environment above, permission mode **Auto** if offered
(otherwise Accept edits), and type:
```
Run the dry-run skill.
```
Expect: a brief prefixed `[DRY RUN – nothing written]`, no sheet changes, no new commit on `state`.
Then run `Run the daily-run skill.` once for real and check: the tab has new rows with Status = New,
branch `state` has a commit (with a `run_log.jsonl` line), and **no permission prompt appeared**. If one
did, add that exact tool to `permissions.allow` in `.claude/settings.json` (keep it narrow), commit.

## 5. Scheduled task (1 min)
claude.ai/code → Scheduled (Routines) → New:
- Repository: this repo · Environment: the one from step 2 · New session each run
- Schedule: `CRON_TZ=Europe/London 45 6 * * 1-5` (06:45 UK time, Monday–Friday, DST-safe; Monday
  also picks up weekend items thanks to the 7-day window)
- Model: **Sonnet** (the main session only orchestrates and writes the brief; subagent models are
  fixed in `.claude/agents/`: triage, analysts = Haiku, fact-checker = Sonnet)
- Prompt: `Run the daily-run skill.`
- Connectors: Google Sheets (+ Slack if used) · Notifications: push on
- Permission mode: Auto if available

Do **not** use `/loop` for the daily job: it lives inside one session and dies with it.

## Why no prompts appear (permissions)
`.claude/settings.json` pre-allows exactly what a run needs: `python3 -m scripts.*`, `pytest`,
read-only git, Read anywhere in the repo, Write/Edit under `data/`, WebFetch to official domains,
the four agents, the skills, and the three Google Sheets tools above. It denies pushes to main / force pushes,
`rm -rf`, curl/wget and reading secrets. Hard rules are enforced by hooks
(`.claude/hooks/guard_rules.py`, `check_run_complete.py`) regardless of permission mode.
Cloud sessions ignore `defaultMode` in settings files; the mode is chosen in the UI.

## Moving to another account – checklist
- [ ] GitHub connected + Claude GitHub App on the repo (write)
- [ ] Environment with allowed domains + setup script
- [ ] Google Sheets connector connected with an account that can edit the review sheet
- [ ] `config/settings.yaml → sheets` id correct (unchanged if the same file is shared with the new account)
- [ ] Dry run OK, one live run OK without prompts
- [ ] Scheduled task created (old account's task disabled, to avoid two runs per day)
