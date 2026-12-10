---
name: notion-sync
description: Notion schema and procedures for the Advance Academy agent - read the Link Inbox, upsert Ideas idempotently, count pending reviews, write the Agent Log row, and (once) create the databases. Use in the daily-run Notion steps or when setting up Notion.
---

# Notion sync

All Notion work happens inside the container page in `config/settings.yaml → notion.parent_page`.
Data source URLs (`collection://…`) are in `notion.*_data_source`. If one is empty, `notion-fetch`
the parent page, find the database by name, and tell the user to save its id.
The connector reaches **one workspace** (the one chosen when connecting). Check with
`notion-get-self` if a page returns `object_not_found`.

Hard rules (also enforced by `.claude/hooks/guard_rules.py`):
- Never set `Status` to `Approved`; never write `Approved by` / `Approved at`.
- On an existing page never change `Status`, `Approved by`, `Approved at`, `Planned publish date`
  — those belong to humans. Create pages with `Status = New` only.
- Never delete, move, archive or restore pages (delete/move tools are denied; never pass
  `allow_deleting_content`).

## Tools (Notion MCP connector, server `Notion`)
- `notion-fetch` — page, database or `collection://` URL → schema (`<sqlite-table>`) and data source URL.
- `notion-query-data-sources` — reads. Everything goes inside `data`. Prefer `mode: "rows"` with a
  structured `filter`, e.g. Ideas by Item ID:
  `{"data":{"mode":"rows","data_source_url":"<ideas>","filter":{"type":"group","operator":"and","filters":[{"type":"property","property":"Item ID","propertyType":"text","operator":"string_is","value":{"type":"exact","value":"<id>"}}]},"limit":1,"filter_properties":["Item ID","Status"]}}`.
  SQL mode may be quota-limited on non-Business plans; rows mode is not.
- `notion-create-pages` — `parent: {"data_source_id": "<ideas collection id>"}`, up to 10 pages per
  call; set `allow_async: false` so the result confirms creation.
- `notion-update-page` — `command: "update_properties"`, `properties: {...}`.
- Property value formats: text/select as strings; numbers as numbers; multi-select as an array of
  option names; checkbox `"__YES__"`/`"__NO__"`; dates split into `"date:Effective date:start"`
  (+ optional `:end`, `:is_datetime` 0/1); properties literally named `URL`/`id` need the prefix
  `userDefined:` (so the Link Inbox title is `"URL"`… use `"userDefined:URL"`).
- Page body: Notion-flavored Markdown (spec: fetch `notion://docs/notion-flavored-markdown-spec` once).
Property names below are exact.

## Databases

### Ideas
| Property | Type | Notes |
|---|---|---|
| Title | title | analysis `title` |
| Summary | text | `summary_en` + blank line + `summary_vi` |
| Category | select | Immigration / Job Market / Content Idea |
| Priority | select | Critical / High / Medium / Low (from score.py) |
| Score | number | total 0–100 (from score.py) |
| Audience, Timeliness, Educational, Conversion, Engagement, Ease | number ×6 | sub-scores 0–10 |
| Sources | url | first source; all sources listed in page body |
| Key quote | text | verbatim `key_quote.text` |
| Verification status | select | Verified / Needs verification |
| Effective date | date | `immigration.effective_date` (empty if null) |
| Suggested format | text | |
| Suggested platforms | multi-select | FB Personal (VI), FB Page (VI), FB Group (VI), Instagram (EN), Threads (VI), TikTok (EN), TikTok (VI), YouTube Shorts (EN) |
| Status | select | New / Approved / Rejected / Later — agent writes **New only, on create** |
| Requires owner approval | checkbox | true for Category = Immigration |
| Approved by | person | humans only |
| Approved at | date | humans only |
| Planned publish date | date | humans only |
| Created by agent run | text | run id, e.g. `2026-12-10` |
| Item ID | text | **idempotency key** = analysis `id` |

Page body (markdown): `## Analysis` with every `immigration` / `job_market` field as a labelled
line; `## Claims` (statement — quote — link); `## Sources` (all URLs); `## Scoring rationale`;
`## Verification` (status, rounds, issues, quote checks).

### Agent Log
| Property | Type |
|---|---|
| Run ID | title (`YYYY-MM-DD`, reruns `YYYY-MM-DD-rerunN`) |
| Run date | date |
| Status | select: Success / Partial / Failed |
| Items fetched / Items new / Items written | number ×3 |
| Failed sources | multi-select (source ids) |
| Errors | text |
| Duration (s) | number |
| Brief | text (first ~1,800 chars of data/brief.md) |

### Link Inbox
| Property | Type |
|---|---|
| Link | title (paste the URL here) |
| Note | text |
| Added by | created by |
| Processed | checkbox |
| Processed in run | text |

### Views
- Ideas → **Cần duyệt** (table): `FILTER "Status" = "New"; SORT BY "Requires owner approval" DESC; SORT BY "Score" DESC`
- Ideas → **Today's Brief** (table): `FILTER "Created" = "today"` if the DSL allows relative dates, else sort `"Created" DESC`; `SORT BY "Score" DESC`
- Ideas → **By Category** (board): `GROUP BY "Category"`
- Agent Log → **Agent Log** (table): `SORT BY "Run date" DESC`
- Link Inbox → **To process** (table): `FILTER "Processed" = false`
Read `notion://docs/view-dsl-spec` before writing view configs; fix syntax from it, don't guess.

## Procedures

### A. Read Link Inbox (start of run)
Query Link Inbox where `Processed` is unchecked. Write `data/raw/manual_inbox.json`:
`[{"url": ..., "note": ..., "notion_page_id": ...}]` (empty list if none). Do not mark them yet.

### B. Upsert Ideas (after finalize)
Input: `data/scored.json` (all analysed items, with `total`, `priority`) — write **every** scored
item, not only those in the brief. For each:
1. Query Ideas where `Item ID` = id. If found → `notion-update-page` with analysis fields only
   (Summary, scores, Score, Priority, Sources, Key quote, Verification status, Effective date,
   Suggested format/platforms) — never Status/approval fields. If not found →
   `notion-create-pages` (batch up to 10 per call) with `Status = New`.
2. Append the id to `data/notion_written.json` → `{"written": [ids]}` **after** the call succeeds.
   Only ids in that file are marked processed in state; failures are retried tomorrow.
3. Mark the Link Inbox rows whose URLs were analysed or dropped: `Processed = true`,
   `Processed in run = <run id>`.
Then `python3 -m scripts.state_io mark notion_written`.

### C. Review status (for the brief)
Query Ideas: count `Status = New` older than 3 days (awaiting review), and list Immigration ideas
with `Status = Approved` whose `Approved by` is not the Owner (`notion.owner_name`) — report these
in the brief as "approved by non-owner, please confirm". Read only; change nothing.

### D. Agent Log (end of run)
Query Agent Log for `Run ID` = run id. Update if present, else create. Status: `Failed` if the run
hit the failure path, `Partial` if any source failed or any Notion write failed, else `Success`.
Then `python3 -m scripts.state_io mark agent_log_written`. If Notion is unreachable, put the error at
the top of the final message and run `python3 -m scripts.state_io mark agent_log_failed --note "<error>"`.

### E. One-time setup (only when asked, in an interactive session)
1. `notion-get-self` → confirm the workspace; `notion-fetch` the container page (`notion.parent_page`).
2. Fetch the existing children first: never create a database that already exists (match by title).
3. `notion-create-database` with `parent: {"page_id": ...}`, `is_inline: true`, `title`, and a
   `schema` (SQL DDL), e.g. Ideas:
   ```
   CREATE TABLE ("Title" TITLE, "Summary" RICH_TEXT,
     "Category" SELECT('Immigration':red, 'Job Market':blue, 'Content Idea':purple),
     "Priority" SELECT('Critical':red, 'High':orange, 'Medium':yellow, 'Low':gray),
     "Score" NUMBER, "Audience" NUMBER, "Timeliness" NUMBER, "Educational" NUMBER,
     "Conversion" NUMBER, "Engagement" NUMBER, "Ease" NUMBER,
     "Sources" URL, "Key quote" RICH_TEXT,
     "Verification status" SELECT('Verified':green, 'Needs verification':orange),
     "Effective date" DATE, "Suggested format" RICH_TEXT,
     "Suggested platforms" MULTI_SELECT('FB Personal (VI)':blue, 'FB Page (VI)':blue, 'FB Group (VI)':blue,
       'Instagram (EN)':pink, 'Threads (VI)':gray, 'TikTok (EN)':default, 'TikTok (VI)':default, 'YouTube Shorts (EN)':red),
     "Status" SELECT('New':gray, 'Later':yellow, 'Rejected':red, 'Approved':green),
     "Requires owner approval" CHECKBOX, "Approved by" PEOPLE, "Approved at" DATE,
     "Planned publish date" DATE, "Created by agent run" RICH_TEXT, "Item ID" RICH_TEXT,
     "Created" CREATED_TIME)
   ```
   Agent Log and Link Inbox likewise from the tables above.
4. Create the views with `notion-create-view` (`database_id` + `data_source_id`).
5. Print the three `collection://` URLs, the parent page URL and the Owner's name/id
   (`notion-get-users`) for `config/settings.yaml → notion`.
