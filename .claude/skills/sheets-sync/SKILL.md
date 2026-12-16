---
name: sheets-sync
description: Google Sheets review desk for the Advance Academy agent - two tabs in the team's spreadsheet ("Content AI Agent" ideas, "Content Calendar" content drafts). Read pasted links, upsert ideas idempotently, count pending reviews, read approved ideas, append calendar rows, list content due, and (once) set up the tabs. Use in the daily-run Sheets steps or when setting up the tabs.
---

# Sheets sync

The review desk is **two tabs** in the team's spreadsheet "Tool tracking table (Official)":
`config/settings.yaml → sheets.spreadsheet_id`; ideas tab `sheets.tab` (= `Content AI Agent`,
id `sheets.sheet_id`); Phase 2 calendar tab `sheets.calendar_tab` (= `Content Calendar`, id
`sheets.calendar_sheet_id`). The other tabs belong to the team: **never read or write them** (the
hook blocks any range not prefixed with one of the agent's tabs, any other spreadsheet, and any
other `sheetId`).

**Division of labour.** `python3 -m scripts.sheets_rows …` (ideas) and
`python3 -m scripts.content_rows …` (calendar) build every write (exact ranges and
values, text already protected against formula/number/date parsing). You only read values with
the connector, save them under `data/`, run the script, and pass each op in its output file to
`update_values` unchanged (`spreadsheetId`, `range`, `values`). Never compose row values yourself.

Hard rules (also enforced by `.claude/hooks/guard_rules.py`):
- Never write `Approved` anywhere. Never write `Approved by`, `Approved at`, `Planned publish date`
  (AA–AC). `Requires owner approval` / `Status` (Y–Z) are written only when a row is created
  (Status = `New`); afterwards they belong to humans.
- Never delete or clear rows, columns, ranges or tabs; never copy the tab elsewhere. During a run,
  write cell values only (no formatting, formulas, dimensions or batch requests).
- Content Calendar: the agent only **appends** rows (A–N) with Status `Drafting` or
  `Ready for review`. It never changes a calendar row afterwards, never writes `Scheduled` /
  `Published`, and never writes Owner / Publish date / Published URL (O–Q).
- Always write ranges as `'Content AI Agent'!A1:D` (quoted tab name, as the scripts output them).

## Tools (Google Sheets connector, server `Google_Sheets`)
`get_values` (read a range), `update_values` (write one op), `get_spreadsheet` (metadata: always pass
`fields: ["sheets.properties"]`), `update_spreadsheet` (setup only). `append_values`,
`batch_clear_values`, `copy_sheet_to_another_spreadsheet` are never used.

## Layout (fixed in `scripts/sheets_rows.py`; `python3 -m scripts.sheets_rows setup` prints it)
A Item ID · B Created in run · C Created at · D Title · E Category · F Priority · G Score ·
H–M Audience, Timeliness, Educational, Conversion, Engagement, Ease · N Summary (EN) ·
O Summary (VI) · P Legal status · Q Effective date · R Who is affected · S Client impact ·
T Key quote · U Sources · V Verification status · W Suggested format / platforms · X Analysis ·
Y Requires owner approval · Z Status (New/Later/Rejected/Approved) · AA Approved by (Vi/Admin) ·
AB Approved at · AC Planned publish date.
**Manual links:** a person adds a row with A empty, the URL in U (Sources) and an optional note
in D (Title). The run fills that same row: full idea if analysed; A–D only
("[Not analysed – dropped by triage: …]", no Status) if triage dropped it.
Filter views **Cần duyệt** (Status = New) and **Today** (Created in run = today) on the same tab.

## Procedures

### A. Read pasted links (start of run)
`get_values` `'Content AI Agent'!A1:D` and `'Content AI Agent'!U1:U`; write
`{"ids": <first answer>, "sources": <second answer>}` to `data/sheet_rows.json`, then
`python3 -m scripts.sheets_rows inbox data/sheet_rows.json` (writes `data/raw/manual_inbox.json`).

### B. Upsert ideas (after finalize)
1. Read the same two ranges again (the sheet may have changed) → `data/sheet_rows.json`.
2. `python3 -m scripts.sheets_rows ideas data/sheet_rows.json` → `data/sheets_ops.json`: updates of
   existing ids (`D{r}:X{r}`), new ideas into their pasted-link row or appended after the last
   used row (`A{n}:Z{m}`), dropped links (`A{r}:D{r}`). Covers **every** scored item.
3. For each op: `update_values`. After each success add the op's `ids` to
   `data/ideas_written.json` → `{"written": [ids]}` (create it if missing). A failed op's ids stay
   out, so they are retried tomorrow. Never re-run step 2 after a partial failure in the same run.
Then `python3 -m scripts.state_io mark ideas_written`. If Sheets is unreachable:
`python3 -m scripts.state_io mark sheets_failed --note "<error>"` and say so at the top of the brief.

### C. Review status (for the brief)
`get_values` `'Content AI Agent'!A2:F` and `'Content AI Agent'!Y2:AB`; write
`{"left": <first>, "right": <second>}` to `data/sheet_review.json`;
`python3 -m scripts.sheets_rows review data/sheet_review.json`. Report `awaiting_review`, `stale`,
and `immigration_approved_by_non_owner` ("approved by non-owner, please confirm with Vi").

The run log (status, counts, errors) is written by `state_io commit` to `run_log.jsonl` on the
`state` branch; nothing to do in the Sheet.

### D. Approved ideas → content (Phase 2, after C)
Skip if `config/settings.yaml → content.enabled` is false or `sheets.calendar_sheet_id` is null
(say "Content Calendar not set up" in the brief).
1. `get_values` `'Content AI Agent'!A1:AC` and `'Content Calendar'!A1:M`; write
   `{"ideas": <first>, "calendar": <second>}` to `data/content_sheet.json`.
2. `python3 -m scripts.content_rows approved data/content_sheet.json` → `data/approved_ideas.json`
   (Status = Approved, no calendar row yet, Immigration only if approved by the Owner, capped by
   `content.max_packages_per_run`). Its stdout lists `ideas`, `deferred`, `skipped` (for the brief).
3. The daily-run skill launches the `content-writer` agents and runs `content_rows check`.

### F. Write calendar rows (Phase 2) *[live only]*
1. Read `'Content Calendar'!A1:M` again → `{"calendar": <values>}` in `data/content_sheet.json`.
2. `python3 -m scripts.content_rows calendar data/content_sheet.json` → `data/calendar_ops.json`
   (one op per idea; ideas that already have rows are skipped, so re-running is safe).
3. For each op: `update_values` unchanged. After each success add the op's `ids` to
   `data/calendar_written.json` → `{"written": [ids]}`. A failed op's idea gets no rows and is
   retried next run. If Sheets fails: `python3 -m scripts.state_io mark calendar_failed --note "<error>"`.

### G. Content due (for the brief)
`get_values` `'Content Calendar'!A1:Q` → `{"calendar": <values>}` in `data/calendar_values.json`;
`python3 -m scripts.content_rows due data/calendar_values.json` → `data/content_due.json`
(items due within `content.due_soon_days` that are not Published, overdue flagged).

### E. One-time setup (only when asked, in an interactive session)
1. `python3 -m scripts.sheets_rows setup` → header, dropdowns, checkbox, dates, filter views.
2. `get_spreadsheet` with `fields: ["sheets.properties"]`. If the tab is missing,
   `update_spreadsheet` with only `addSheet {"properties": {"title": "Content AI Agent"}}`; put the
   returned `sheetId` into `config/settings.yaml → sheets.sheet_id` and commit (the hook refuses
   other requests until then).
3. `update_values` the header row; then one `update_spreadsheet` batch on that `sheetId` only:
   bold header + freeze row 1, column widths (X narrow, clip), dropdowns (Z, AA), checkbox (Y),
   date format (AB, AC), Status colours (conditional format), the two filter views.
4. Verify with `get_values` `'Content AI Agent'!A1:AC2`.
5. **Content Calendar** (Phase 2): `python3 -m scripts.content_rows setup` → header, dropdowns,
   dates, filter views. If the tab is missing, `update_spreadsheet` with only
   `addSheet {"properties": {"title": "Content Calendar"}}`; put the returned `sheetId` into
   `config/settings.yaml → sheets.calendar_sheet_id` and commit. Then `update_values` the header
   (`'Content Calendar'!A1:Q1`) and one `update_spreadsheet` batch on that `sheetId` only: bold
   header + freeze row 1, wrap column H, dropdowns (E Platform, G Format, N Status, O Owner), date
   format (P), Status colours, the two filter views. Verify with `get_values` `'Content Calendar'!A1:Q2`.
