# Advance Academy – Social Media Content Agent

Daily agent that collects UK immigration and graduate job-market news, analyses it for
Advance Academy (career coaching for international, mostly Vietnamese, students in the UK),
writes ideas into one tab ('Content AI Agent') of the team's Google Sheet for human approval, drafts
multi-platform content for approved ideas into a second tab ('Content Calendar'), and sends a morning brief.

- **Daily automated run:** use the `daily-run` skill (the scheduled task prompt is just
  "Run the daily-run skill."). **Testing without side effects:** `dry-run` skill.
- Code does the deterministic work (`scripts/`); Claude does judgement (triage, analysis,
  scoring, writing). Don't do in a prompt what a script already does.
- Config lives in `config/`. Add sources in `config/sources.yaml` (see the `add-source` skill).
- Phase 1 (research → ideas) and Phase 2 (approved idea → content package → Content Calendar,
  `docs/phase2-design.md`) are built. Topic mode is only designed (`docs/topic-mode-design.md`):
  do not build it unless asked.

## Hard rules (also enforced by `.claude/hooks/guard_rules.py`)
1. Never write `Approved` in the review sheet; never fill `Approved by` / `Approved at`; only
   `scripts/sheets_rows.py` and `scripts/content_rows.py` decide which ranges are written
   (sheets-sync skill). In 'Content Calendar' only append rows with Status Drafting / Ready for
   review; never Scheduled / Published, never Owner / Publish date / Published URL. Never read or
   write any tab other than these two, or any other spreadsheet.
2. Never publish or schedule posts on any social platform.
3. Immigration analysis: official sources only (gov.uk, legislation.gov.uk, parliament.uk); every
   claim has a source URL and a verbatim quote. Unsure → "Needs verification" (keep the item).
4. Immigration ideas are approved by the Owner only (`Requires owner approval` column); content is
   written for an Immigration idea only if `Approved by` is the Owner.
5. State is pushed only by `python3 -m scripts.state_io commit`, to the `state` branch. Never push
   to main.
6. During a run (`data/.run_active` exists) write only under `data/`; don't edit code, config,
   prompts or `.claude/`.
7. Never end a run silently: on any failure follow the Failure path in `daily-run`.

## Layout
- `scripts/` pipeline (`run_pipeline.py` CLI, fetchers, `score.py`, `state_io.py`)
- `config/` sources, scoring weights, settings · `prompts/` output templates
- `.claude/` skills, agents (triage / immigration-analyst / job-market-analyst / fact-checker /
  content-writer), hooks
- `state/` = clone of branch `state` (gitignored) · `data/` = per-run scratch (gitignored)
- `docs/` Google Sheets manual setup, Phase 2 design, topic-mode design

## Dev
```
python3 -m pytest                      # offline fixtures only, no network
python3 -m scripts.run_pipeline collect --offline --now 2026-12-10T06:45:00Z
```
For a real collect in a dev session without touching the repo's data/state, set
`AA_DATA_DIR` and `AA_STATE_DIR` to a scratch folder.
Code, comments and docs in English.
