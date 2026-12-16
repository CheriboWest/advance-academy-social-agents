---
name: dry-run
description: Test the whole daily pipeline without side effects - no Google Sheets writes, no state push - and print a sample morning brief. Use when developing or tuning prompts ("dry run", "test the pipeline", "show me a sample brief").
---

# Dry run

Run the `daily-run` skill in **dry-run mode**:

- Start with `python3 -m scripts.state_io pull --dry-run` (reads real state, so dedupe is realistic).
- Skip every step marked *[live only]*: no Google Sheets writes, no
  Slack/Gmail delivery. Reading the agent's tabs (pasted links, review counts, approved ideas,
  calendar) is allowed. Content packages are written to `data/content/` and the calendar rows are
  built (`data/calendar_ops.json`) but not written; show their count in the brief.
- End with `python3 -m scripts.state_io commit --dry-run` (prints what would be saved; pushes nothing).
- Print `data/brief.md` as the final message, prefixed with `[DRY RUN – nothing written]`.

Cheaper variants (say which one you used):
- **Offline**: `python3 -m scripts.run_pipeline collect --offline --now 2026-12-10T06:45:00Z`
  uses `tests/fixtures/` instead of the network.
- **Small**: analyse at most 3 items (tell the analysts nothing different; just launch fewer).

Everything else — triage, analysts, fact-check loop, finalize, brief template — is identical to the
live run, so the brief you print is what the team would receive.
