# Google Sheets – review desk setup

Free (no Notion block limit). One spreadsheet holds everything; the agent writes ideas, humans
approve. Easiest path: ask Claude in an interactive session *"Use the sheets-sync skill,
procedure E"*. This page is the manual fallback. The column order is fixed in
`scripts/sheets_rows.py` (the guard hook relies on it): do not insert, move or rename columns in
the **Ideas** tab. `python3 -m scripts.sheets_rows setup` prints every header and formula below.

## 1. File and sharing
1. Google Drive → New → Google Sheets → name it **Advance Academy – Content AI Agent**.
2. Share → the boss (Vi) as **Editor**. Anyone else who reviews: Editor.
3. Connect the **Google Sheets** connector in Claude (claude.ai → Settings → Connectors) with an
   account that can edit this file.
4. Copy the URL and the id (the part between `/d/` and `/edit`) into
   `config/settings.yaml → sheets.spreadsheet_url / spreadsheet_id`, commit.

## 2. Tabs (exact names)
`Ideas`, `Cần duyệt`, `Today`, `Agent Log`, `Link Inbox`. Freeze row 1 on each.

### Ideas – row 1 headers, columns A → AC
| Col | Header | Written by |
|---|---|---|
| A | Item ID | agent (create) – idempotency key |
| B | Created in run | agent (create) |
| C | Created at | agent (create) |
| D | Title | agent |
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
| U | Sources | agent – one URL per line |
| V | Verification status | agent – Verified / Needs verification |
| W | Suggested format / platforms | agent |
| X | Analysis | agent – full analysis, claims, scoring rationale, verification |
| Y | Requires owner approval | agent on create (checkbox), then humans |
| Z | Status | agent writes `New` on create; humans: New / Later / Rejected / Approved |
| AA | Approved by | **humans only** – dropdown Vi / Admin |
| AB | Approved at | **humans only** – date |
| AC | Planned publish date | **humans only** – date |

Formatting:
- Z: Data → Data validation → Dropdown: New, Later, Rejected, Approved (colours grey, yellow, red, green).
- AA: Dropdown: Vi, Admin. Y: Insert → Checkbox. AB, AC: Format → Number → Date.
- Column X: narrow, text clipping (the analysis is long; open the cell to read it).
- Optional: Data → Protect range `Y:AC` → "Show a warning" (humans can still edit).

**Rule:** an idea with *Requires owner approval* ticked (all Immigration) is approved only by Vi.
The morning brief flags Immigration ideas approved by anyone else.

### Cần duyệt (to review) – headers in row 1, formula in A2
Headers: `Item ID, Created in run, Created at, Title, Category, Priority, Score, Summary (VI),
Effective date, Sources, Verification status, Requires owner approval, Status`
```
=IFERROR(SORT(FILTER({Ideas!A2:A, Ideas!B2:B, Ideas!C2:C, Ideas!D2:D, Ideas!E2:E, Ideas!F2:F, Ideas!G2:G, Ideas!O2:O, Ideas!Q2:Q, Ideas!U2:U, Ideas!V2:V, Ideas!Y2:Y, Ideas!Z2:Z}, Ideas!Z2:Z="New", Ideas!A2:A<>""), 12, FALSE, 7, FALSE), "")
```
(Immigration / owner-approval ideas first, then by score. If the sheet shows a parse error, your
locale uses `;` — replace the `,` separators.) To approve, change Status **in the Ideas tab**
(this tab is a read-only view).

### Today – same headers, formula in A2
```
=IFERROR(SORT(FILTER({…same array as above…}, LEFT(Ideas!B2:B, 10)=TEXT(TODAY(), "yyyy-mm-dd")), 7, FALSE), "")
```

### Agent Log – row 1 headers
`Run ID, Run date, Mode, Status, Items fetched, Items new, Items analysed, Items written,
Failed sources, Errors, Duration (s), Brief`

### Link Inbox – row 1 headers
`Link, Note, Added by, Processed, Processed in run` — D is a checkbox. Paste a URL in A (and
optionally a note in B, your name in C). The next run fetches it and ticks Processed.

## 3. Check
Run the dry-run skill: it reads the Link Inbox and prints a sample brief without writing.
Then one live run: new rows appear in Ideas with Status `New`; a second run the same day updates
those rows instead of adding new ones.
