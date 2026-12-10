# SETUP – run the agent from a (new) Claude account in ~15 minutes

Everything the agent needs is in this repo except five things that live in Claude / Notion / GitHub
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
Manual links (Notion Link Inbox) are fetched from whatever domain you paste; add a domain here if
you paste from it often (e.g. `luminate.prospects.ac.uk`, `targetjobs.co.uk`, `ise.org.uk`,
`www.ukcisa.org.uk`). If a domain is not allowed, the item is still created from your note.
GitHub is reachable by default.

**Setup script:**
```bash
if [ -d advance-academy-social-agents ]; then (cd advance-academy-social-agents && pip install -r requirements.txt); fi
```
**Environment variables / secrets:** none.

## 3. Notion (5 min)
1. In the boss's workspace create a page (or teamspace) **Content AI Agent**.
2. claude.ai → Settings → Connectors (https://claude.ai/customize/connectors) → connect **Notion**,
   and give it access **only** to that page.
3. Create the three databases (Ideas, Agent Log, Link Inbox) and four views. Either:
   - open an interactive cloud session on this repo and say *"Use the notion-sync skill, procedure E,
     to create the databases"*, or
   - follow `docs/notion-setup.md` by hand.
4. Put the database ids/URLs and the Owner's Notion name into `config/settings.yaml → notion`, commit.
5. Check the Notion tool names. `.claude/settings.json` allows `mcp__Notion__notion-search`,
   `-fetch`, `-get-self`, `-get-users`, `-query-data-sources`, `-create-pages`, `-update-page`
   (verified 2026-12-10) and denies the delete/move/restore tools. If a future connector version
   renames them, edit those lines (the safety hook does not depend on exact names).

**One workspace per connection.** The Notion connector reaches only the workspace chosen when you
clicked Connect. If Claude gets `object_not_found` for a page you can open, ask it to run
`notion-get-self`: if the workspace is wrong, Disconnect → Connect and pick the right one.

Optional: Slack connector + `delivery.slack.enabled: true` and a channel in `config/settings.yaml`
(also add an allow rule for the Slack send tool). Not needed for Phase 1.

## 4. Test once by hand (3 min + run time)
Open a new cloud session on this repo in the environment above, permission mode **Auto** if offered
(otherwise Accept edits), and type:
```
Run the dry-run skill.
```
Expect: a brief prefixed `[DRY RUN – nothing written]`, no Notion changes, no new commit on `state`.
Then run `Run the daily-run skill.` once for real and check: Ideas has new rows with Status = New,
Agent Log has one row, branch `state` has a commit, and **no permission prompt appeared**. If one
did, add that exact tool to `permissions.allow` in `.claude/settings.json` (keep it narrow), commit.

## 5. Scheduled task (1 min)
claude.ai/code → Scheduled (Routines) → New:
- Repository: this repo · Environment: the one from step 2 · New session each run
- Schedule: `CRON_TZ=Europe/London 45 6 * * *` (06:45 UK time, daily, DST-safe)
- Prompt: `Run the daily-run skill.`
- Connectors: Notion (+ Slack if used) · Notifications: push on
- Permission mode: Auto if available

Do **not** use `/loop` for the daily job: it lives inside one session and dies with it.

## Why no prompts appear (permissions)
`.claude/settings.json` pre-allows exactly what a run needs: `python3 -m scripts.*`, `pytest`,
read-only git, Read anywhere in the repo, Write/Edit under `data/`, WebFetch to official domains,
the four agents, the skills, and the Notion tools above. It denies pushes to main / force pushes,
`rm -rf`, curl/wget and reading secrets. Hard rules are enforced by hooks
(`.claude/hooks/guard_rules.py`, `check_run_complete.py`) regardless of permission mode.
Cloud sessions ignore `defaultMode` in settings files; the mode is chosen in the UI.

## Moving to another account – checklist
- [ ] GitHub connected + Claude GitHub App on the repo (write)
- [ ] Environment with allowed domains + setup script
- [ ] Notion connector connected, scoped to "Content AI Agent"
- [ ] `config/settings.yaml → notion` ids correct (unchanged if same workspace)
- [ ] Dry run OK, one live run OK without prompts
- [ ] Scheduled task created (old account's task disabled, to avoid two runs per day)
