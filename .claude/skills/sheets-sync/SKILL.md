---
name: sheets-sync
description: Google Sheets review desk for the Advance Academy agent - read the Link Inbox, upsert Ideas idempotently, count pending reviews, write the Agent Log row, and (once) set up the spreadsheet. Use in the daily-run Sheets steps or when setting up the spreadsheet.
---

# Sheets sync

The review desk is one Google Sheet: `config/settings.yaml → sheets.spreadsheet_id` (URL in
`sheets.spreadsheet_url`). If the id is empty, stop the Sheets steps, note "spreadsheet not
configured" for the brief, and continue the run.

**Division of labour.** `python3 -m scripts.sheets_rows …` builds every write (exact ranges and
values). You only read values with the connector, save them under `data/`, run the script, and
pass each op in its output file to `update_values` unchanged. Never compose row values yourself.

Hard rules (also enforced by `.claude/hooks/guard_rules.py`):
- Never write `Approved` anywhere. Never write the Ideas columns `Approved by`, `Approved at`,
  `Planned publish date` (AA–AC). `Requires owner approval` / `Status` (Y–Z) are written only
  when a row is created (Status = `New`); afterwards they belong to humans.
- Never delete or clear rows, columns, ranges or tabs. During a run, write cell values only
  (no formulas, dimensions or batch requests).
- Always prefix ranges with the tab name (`Ideas!D2:X2`, `'Link Inbox'!D5:E5`).

## Tools (Google Sheets connector)
- `get_values` — read a range. Save the connector's answer as-is (a 2-D `values` list, or the
  object containing it) with the Write tool to the file named in each procedure.
- `update_values` — write one op: `range` and `values` from the op, value input option **RAW**
  (`value_input_option`/`valueInputOption`, whichever the tool takes). RAW stops scraped text from
  becoming formulas.
- `get_spreadsheet` — tab names/ids (setup and troubleshooting).
- `update_spreadsheet`, `update_formulas`, `insert_dimension` — setup only (procedure E).
Exact tool names depend on the connector; if they differ, use the equivalent and tell the user
to update `.claude/settings.json` (allow list).

## Layout (fixed in `scripts/sheets_rows.py`, run `python3 -m scripts.sheets_rows setup` to print)
**Ideas** — row 1 header, one row per idea, key = `Item ID` (column A).
A Item ID · B Created in run · C Created at · D Title · E Category · F Priority · G Score ·
H–M Audience, Timeliness, Educational, Conversion, Engagement, Ease · N Summary (EN) ·
O Summary (VI) · P Legal status · Q Effective date · R Who is affected · S Client impact ·
T Key quote · U Sources · V Verification status · W Suggested format / platforms · X Analysis ·
Y Requires owner approval · Z Status (New/Later/Rejected/Approved) · AA Approved by (Vi/Admin) ·
AB Approved at · AC Planned publish date.
Agent writes: A–Z on create, D–X on update. Humans: Y–AC.
**Cần duyệt** / **Today** — formula views (read-only). **Agent Log** — one row per run, A–L.
**Link Inbox** — A Link · B Note · C Added by · D Processed (checkbox) · E Processed in run.

## Procedures

### A. Read Link Inbox (start of run)
`get_values` range `'Link Inbox'!A1:E` → `data/sheet_inbox.json`, then
`python3 -m scripts.sheets_rows inbox data/sheet_inbox.json` (writes `data/raw/manual_inbox.json`).
Do not mark rows yet.

### B. Upsert Ideas (after finalize)
1. `get_values` range `Ideas!A1:A` → `data/sheet_ids.json`.
2. `python3 -m scripts.sheets_rows ideas data/sheet_ids.json` → `data/sheets_ops.json`
   (updates of existing ids as `Ideas!D{r}:X{r}`, new ids as one block `Ideas!A{n}:Z{m}`).
   It covers **every** scored item, not only those in the brief.
3. For each op: `update_values`. After each success add the op's `ids` to
   `data/ideas_written.json` → `{"written": [ids]}` (create the file if missing). A failed op's
   ids stay out of the file, so they are retried tomorrow. Never re-run step 2 after a partial
   failure in the same run (row numbers would shift); report it instead.
4. Mark Link Inbox rows: `python3 -m scripts.sheets_rows inbox-mark data/sheet_inbox.json` →
   `data/sheets_inbox_ops.json`; `update_values` each op.
Then `python3 -m scripts.state_io mark ideas_written`.

### C. Review status (for the brief)
`get_values` `Ideas!A2:F` and `Ideas!Y2:AB`; write `{"left": <first values>, "right": <second values>}`
to `data/sheet_review.json`; `python3 -m scripts.sheets_rows review data/sheet_review.json`.
Use its `awaiting_review`, `stale` and `immigration_approved_by_non_owner` (report the last as
"approved by non-owner, please confirm with Vi"). Read only; change nothing.

### D. Agent Log (end of run, after data/brief.md exists)
`get_values` `'Agent Log'!A1:A` → `data/sheet_log_ids.json`;
`python3 -m scripts.sheets_rows agent-log data/sheet_log_ids.json` → `data/sheets_log_ops.json`;
`update_values` its single op (it updates the row for this run id, or appends one). Status is
computed: Failed (run marked failed) / Partial (source failed or not every scored idea written) /
Success. Then `python3 -m scripts.state_io mark agent_log_written`. If Sheets is unreachable, put
the error at the top of the final message and run
`python3 -m scripts.state_io mark agent_log_failed --note "<error>"`.
On the failure path run `python3 -m scripts.state_io mark failed` first so the row says Failed.

### E. One-time setup (only when asked, in an interactive session)
Read the `anthropic-skills:google-workspace` skill first if it is available.
1. `python3 -m scripts.sheets_rows setup` → headers, formulas, dropdowns, checkboxes.
2. `get_spreadsheet`: create the missing tabs (Ideas, Cần duyệt, Today, Agent Log, Link Inbox);
   never delete or rename existing ones.
3. Write each header row (`<tab>!A1:…1`) with `update_values`.
4. Formulas: put each `formulas` entry in its cell (`update_formulas`). If it shows a parse error,
   the locale needs `;` separators: swap and retry once.
5. Data validation: Status and Approved by dropdowns, checkboxes for Requires owner approval and
   Processed, date format for Approved at / Planned publish date; conditional colours for Status;
   freeze row 1 on every tab; wrap text off and column X narrow (long analysis text).
6. Optional: protect Ideas!Y:AC with a warning-only protection ("Humans only").
7. Print the spreadsheet URL and id for `config/settings.yaml → sheets`.
