---
name: sheets-sync
description: Google Sheets review desk for the Advance Academy agent - one tab ("Content AI Agent") in the team's spreadsheet. Read pasted links, upsert ideas idempotently, count pending reviews, and (once) set up the tab. Use in the daily-run Sheets steps or when setting up the tab.
---

# Sheets sync

The review desk is **one tab** in the team's spreadsheet "Tool tracking table (Official)":
`config/settings.yaml → sheets.spreadsheet_id`, `sheets.tab` (= `Content AI Agent`),
`sheets.sheet_id` (numeric id of that tab). The other tabs belong to the team: **never read or
write them** (the hook blocks any range not prefixed with the agent's tab, any other spreadsheet,
and any `sheetId` other than `sheets.sheet_id`).

**Division of labour.** `python3 -m scripts.sheets_rows …` builds every write (exact ranges and
values, text already protected against formula/number/date parsing). You only read values with
the connector, save them under `data/`, run the script, and pass each op in its output file to
`update_values` unchanged (`spreadsheetId`, `range`, `values`). Never compose row values yourself.

Hard rules (also enforced by `.claude/hooks/guard_rules.py`):
- Never write `Approved` anywhere. Never write `Approved by`, `Approved at`, `Planned publish date`
  (AA–AC). `Requires owner approval` / `Status` (Y–Z) are written only when a row is created
  (Status = `New`); afterwards they belong to humans.
- Never delete or clear rows, columns, ranges or tabs; never copy the tab elsewhere. During a run,
  write cell values only (no formatting, formulas, dimensions or batch requests).
- Always write ranges as `'Content AI Agent'!A1:D` (quoted tab name, as the script outputs them).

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
