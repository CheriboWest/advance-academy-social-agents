---
name: daily-run
description: The daily unattended run of the Advance Academy content agent (collect → triage → analyse → fact-check → score → Google Sheets → content for approved ideas → morning brief → save state). Use when the scheduled task says "Run the daily-run skill", or when asked to run today's pipeline for real. For a test without side effects use the dry-run skill.
---

# Daily run

**Mode**: `live`, unless you arrived here from the `dry-run` skill (then `dry-run`: skip every step
marked *[live only]*, use the `--dry-run` flags, print the brief).

Hard rules: never write Approved (or the approval columns) in the review sheet; never post to social media; immigration claims
from official sources only, with link + verbatim quote; uncertain → "Needs verification".
**Never end silently**: any failure → *Failure path* below. Settings: `config/settings.yaml`.

## Steps

1. **Start.** `python3 -m scripts.state_io pull` (dry-run: `pull --dry-run`). Note `run_id` and
   `first_run`. If this fails → Failure path (fatal: no state, so do not collect).

2. **Manual links** *[live and dry-run]*. Load the `sheets-sync` skill, do procedure A (read the
   links pasted in the 'Content AI Agent' tab → `data/raw/manual_inbox.json`). If Sheets fails, write `[]` to that file,
   remember the error, and continue.

3. **Collect.** `python3 -m scripts.run_pipeline collect`. Its stdout is the only summary you need
   (counts, failed_sources, alerts, notes). Never open `data/raw/*`. If the command itself crashes →
   Failure path. If `counts.new` is 0 → go to step 8 (brief says "no new items").

4. **Triage.** One `triage` agent call: "Triage data/new_items.json". It writes `data/triage.json`.

5. **Analyse.** From `data/triage.json` keep-list, take at most `max_items_per_run` ids in the order
   they appear in `data/new_items.json` (already Immigration-first). Launch analysts **in parallel,
   at most 5 per message**: category `Immigration` → `immigration-analyst`, otherwise
   `job-market-analyst`. Prompt: "Analyse item <id>." Each writes `data/analysis/<id>.json` and
   returns ≤3 lines. Do not read the analysis files yourself. Items beyond the cap are simply not
   analysed (they stay new for tomorrow) — mention the number in the brief.

6. **Verify (at most `fact_check_rounds` rounds per item, from settings; default 1).**
   - `python3 -m scripts.verify_quotes` (automatic verbatim check, updates the analysis files).
   - For each analysed id, in parallel batches of ≤5: get `python3 -m scripts.run_pipeline claims <id>`
     and give **only that JSON** to a `fact-checker` agent. Never pass the analyst's reasoning.
   - `pass: true` → `python3 -m scripts.run_pipeline set-verification <id> Verified --rounds <n>`.
   - `pass: false`, round < `fact_check_rounds` → send the issues to the same analyst type: "Revise item <id>.
     Fact-checker issues: <issues JSON>", re-run verify_quotes, then fact-check again.
   - Still failing in the last round → `set-verification <id> "Needs verification" --rounds <n> --issue "<short>"`.
     Keep the item; it still goes to the review sheet and may appear in the brief with that label.

7. **Finalize.** `python3 -m scripts.run_pipeline finalize` → `data/scored.json`,
   `data/brief_input.json`. If it reports scoring_errors for an id, ask that analyst once to fix the
   `scores` field, then re-run finalize; otherwise leave it out and mention it.

8. **Google Sheets** *[live only]*. With `sheets-sync`: procedure B (upsert ideas incl. pasted-link
   rows, write `data/ideas_written.json`), then procedure C (review status counts;
   dry-run may also run C, it only reads). A failure here is not fatal: note it and continue.

8b. **Content for approved ideas (Phase 2)** *[live and dry-run, except the write]*. Runs even when
   `counts.new` was 0. With `sheets-sync`: procedure D → `data/approved_ideas.json`. For each idea id
   in it, launch `content-writer` agents **in parallel, at most 5 per message**: "Write content for
   idea <id>." Then for each id `python3 -m scripts.content_rows check <id>`; if `ok` is false, send
   the errors once to a content-writer: "Revise content for idea <id>. Check errors: <errors JSON>",
   then check again. Still failing → keep it (the row is written as Drafting with the errors in
   Notes). Then procedure F *[live only]* and procedure G (reads only; dry-run too). Do not read the
   content files yourself. Any failure here is not fatal: note it and continue.

9. **Brief.** Read `data/brief_input.json` (and, if they exist, `data/approved_ideas.json`,
   `data/calendar_ops.json`, `data/calendar_written.json`, `data/content_due.json`) and write the
   brief using `prompts/daily_brief.md`, in
   `brief_language`. If `critical` is non-empty, also write the urgent alert from
   `prompts/urgent_alert.md`. Save both to `data/brief.md` (alert first). If
   `settings.delivery.slack.enabled` / `gmail_draft.enabled` is true and the connector is
   available *[live only]*, also send/draft it there; a delivery failure is noted, not fatal.

10. **Run log.** Nothing to do: `state_io commit` (next step) appends the run's status, counts and
    errors to `run_log.jsonl` on the `state` branch.

11. **Save state.** `python3 -m scripts.state_io commit` (dry-run: `commit --dry-run`). If the push
    reports `warnings` (e.g. fallback branch used), put them in the final message. If commit fails →
    Failure path.

12. **Final message** = contents of `data/brief.md` (urgent alert on top, if any). This is what the
    scheduled task notifies. In dry-run, start it with `[DRY RUN – nothing written]`.

## Failure path
1. Write `data/brief.md` from `prompts/error_report.md`: which step failed, the error text, what
   was skipped, what was still done (e.g. Ideas written but state not saved).
2. `python3 -m scripts.state_io mark failed` (the run log will say Failed).
3. If state was pulled: `python3 -m scripts.state_io commit --health-only` (records source health,
   does not mark items processed, so they are retried tomorrow). If that fails too, say so.
4. Final message starts with `⚠️ Agent run failed` followed by `data/brief.md`.
The Stop hook will refuse to end the session while `data/.run_active` exists (state not
committed) — resolve it instead of retrying blindly.

## Budget rules
- Read only: command stdout, `data/triage.json`, `data/brief_input.json`. Never `data/raw/*`,
  `data/new_items.json` in full, or analysis files.
- Subagents return ≤3 lines; details stay in `data/`.
- One triage call per run; at most `max_items_per_run` analyses; at most `fact_check_rounds` fact-check rounds.
- Do not edit code, config, prompts or `.claude/` during a run (hook-enforced).
