# Google Sheets – review desk setup (one tab)

The agent works in **one tab, `Content AI Agent`,** of the team's spreadsheet
"Tool tracking table (Official)". It never reads or writes the other tabs, never touches another
spreadsheet, and never deletes anything (`.claude/hooks/guard_rules.py`, configured from
`config/settings.yaml → sheets`). Easiest path: ask Claude in an interactive session *"Use the
sheets-sync skill, procedure E"*. This page is the manual fallback.

The column order is fixed in `scripts/sheets_rows.py` (the hook relies on it): do not insert,
move or rename columns in this tab. Adding rows, sorting with a filter view, and colours are fine.

## 1. Tab
1. Add a tab named exactly **Content AI Agent**.
2. Its numeric id is the number after `#gid=` in the URL when the tab is open: put it in
   `config/settings.yaml → sheets.sheet_id`, commit.

## 2. Row 1 headers, columns A → AC
| Col | Header | Written by |
|---|---|---|
| A | Item ID | agent (create) – idempotency key; **empty = a pasted link to analyse** |
| B | Created in run | agent (create) |
| C | Created at | agent (create) |
| D | Title | agent (people: optional note on a pasted link) |
| E | Category | agent – Immigration / Job Market / Content Idea |
| F | Priority | agent – Critical / High / Medium / Low |
| G | Score | agent – 0–100 |
| H–M | Audience, Timeliness, Educational, Conversion, Engagement, Ease | agent – 0–10 |
| N | Summary (EN) | agent |
| O | Summary (VI) | agent |
| P | Legal status | agent |
| Q | Effective date | agent |
| R | Who is affected | agent |
| S | Client impact | agent |
| T | Key quote | agent – verbatim quote + link |
| U | Sources | agent – one URL per line (people: paste a link here) |
| V | Verification status | agent – Verified / Needs verification |
| W | Suggested format / platforms | agent |
| X | Analysis | agent – full analysis, claims, scoring rationale, verification |
| Y | Requires owner approval | agent on create (checkbox), then humans |
| Z | Status | agent writes `New` on create; humans: New / Later / Rejected / Approved |
| AA | Approved by | **humans only** – dropdown Vi / Admin |
| AB | Approved at | **humans only** – date |
| AC | Planned publish date | **humans only** – date |

Formatting: freeze row 1; Z dropdown New, Later, Rejected, Approved (grey, yellow, red, green);
AA dropdown Vi, Admin; Y checkbox; AB, AC date format; column X narrow with clipping.

**Rule:** an idea with *Requires owner approval* ticked (all Immigration) is approved only by Vi.
The morning brief flags Immigration ideas approved by anyone else.

## 3. Filter views (Data → Filter views → Create)
- **Cần duyệt**: Status (Z) = `New`; sort Requires owner approval (Y) Z→A, then Score (G) Z→A.
- **Today**: Created in run (B), custom formula `=LEFT($B2,10)=TEXT(TODAY(),"yyyy-mm-dd")`;
  sort Score Z→A.

## 4. Pasting a link for the agent
New row → leave **Item ID empty** → URL in **Sources (U)** → optional note in **Title (D)**.
Next morning the agent fills the same row (or marks it "[Not analysed – dropped by triage: …]").

## 5. Run log
Not in the Sheet: each run appends one line (status, counts, failed sources, errors) to
`run_log.jsonl` on the `state` branch. The morning brief is the daily summary.
