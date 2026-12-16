# Topic mode – design sketch (NOT built)

**Problem.** The daily run is a *monitor*: it decides what to look at, analyses at most
`max_items_per_run` items, and the team cannot steer it. What the team asks for is the opposite
workflow: *"Here is a topic (e.g. 'UK rules affecting international students in 2027'). Research it
from official sources, separate what is confirmed from what is only proposed, find angles for our
audience, give me ideas and a calendar."* Topic mode adds that workflow, reusing Phase 1 and Phase 2
parts. The daily run stays, but its job becomes **alerts and new material**, not the main way to
plan content.

```
topic request ─► discover (Python: official search APIs → candidate URLs)
   ─► select (topic-triage, haiku: relevance to the topic, dedupe)
   ─► analysts in parallel (existing immigration-/job-market-analyst, one URL each)
   ─► verify_quotes (Python) ─► fact-checker (existing, claims only)
   ─► topic-strategist (sonnet): status table, angles, idea set, series plan
   ─► score (Python) ─► Sheets: idea rows (Status = New) + topic brief
   ─► humans approve ─► Phase 2 content-writer ─► Content Calendar (series dates kept)
```

## 1. Entry points
- **Interactive (main).** Skill `topic-research`: *"Research topic: UK rules affecting
  international students in 2027"*, optional seed URLs, optional `--depth small|normal|deep`
  (5 / 10 / 20 sources analysed). Runs in a normal Claude Code session in about 10–20 minutes. The
  person can watch, interrupt and ask follow-ups.
- **From the Sheet (later).** A *Topic* row in the agent's tab (Item ID empty, `Title` starts with
  `TOPIC:`). The next daily run picks it up and runs topic mode with depth `small`. Needs no new tab.

## 2. Discovery (code, deterministic) – `scripts/topic_search.py`
Turns a topic into search terms (Claude supplies 3–6 query strings plus a date window). The script
calls only official, keyless endpoints that are already allowed in the environment:
| Endpoint | Use |
|---|---|
| `www.gov.uk/api/search.json?q=…&filter_organisations=uk-visas-and-immigration,home-office` (+ `filter_content_purpose_supergroup=guidance_and_regulation,news_and_communications`) | guidance, Statements of Changes, announcements |
| GOV.UK Content API `/api/content/guidance/immigration-rules` change notes | what is already in force, with dates |
| `bills-api.parliament.uk` search, `questions-statements-api.parliament.uk` written statements | bills and ministerial statements (proposed / announced) |
| `www.legislation.gov.uk` (Atom search) | Statutory instruments (in force / made) |
| `www.ons.gov.uk` search | job-market numbers when the topic needs them |

Output: `data/topic/<slug>/candidates.json` in the normal item format (`source = "topic:<slug>"`,
`category` set by endpoint), deduped against `state/seen_items.json` and against each other. Seed
URLs from the request are added first. No scraping of news sites. Third-party links pasted by the
person are allowed only as *leads*: the analyst must find the official page behind them.

## 3. Selection – agent `topic-triage` (haiku)
The same rules as `triage`, plus relevance to the topic and coverage: prefer the most official
document per change (the Statement of Changes over the press release), keep both sides when a rule
is proposed *and* later laid, and keep at most `depth` items.

## 4. Analysis and fact-check – reused unchanged
The existing analysts write `data/analysis/<id>.json`. `verify_quotes` and `fact-checker` work
exactly as in the daily run. `legal_status` (`in_force` / `laid_before_parliament` /
`policy_announced` / `proposed`) is the confirmed-vs-proposed split the team asked for. Items that
fail stay, labelled **Needs verification**.

## 5. Synthesis – new agent `topic-strategist` (sonnet, Read/Write only, no web)
Input: the verified analysis files only, so it cannot add unsourced facts. Output:
`data/topic/<slug>/brief.json`:
- **Status table**: one row per rule change: what, status, effective date, who, source + quote.
  Grouped into *In force*, *Coming (laid, date set)*, *Announced (no rules yet)*,
  *Proposed / consultation*, and *Needs verification*.
- **Audience angles**: by segment (applying for 2027 entry; current students graduating 2027;
  Graduate-route holders; dependants; job seekers needing sponsorship). Each angle carries the
  question that segment asks and the change that answers it.
- **Idea set** (6–12): title, angle, segment, format, platforms, the analysis ids and claims it
  relies on, and why now. Scored with the `score-idea` rubric. Ideas about a `proposed` change must
  say "proposal" in the title (existing rubric rule).
- **Series plan**: a suggested order and spacing, e.g. an overview first, then deep dives,
  "what is NOT confirmed yet" last, re-posted when the status changes.

## 6. Output for the team
- Each idea becomes a normal idea row in the agent's tab. The `Item ID` is `topic-<slug>-<n>`,
  `Created in run` is `topic:<slug>`, and `Analysis` lists the source analyses and claims.
  Approval rules are unchanged: Status = New, Immigration ideas Owner-only.
- The topic brief (the status table, angles and series plan) is written to `data/topic/<slug>/brief.md`
  and shown in the session. It can also be published as a Claude doc for the team.
- After approval, Phase 2 writes the content packages and calendar rows. If the series plan gives
  dates, `sheets_rows` writes them as *suggested* dates in a new column `Suggested publish date`
  next to `Planned publish date`, and the person copies them across. The agent never fills
  `Planned publish date` itself.

## 7. Watching a topic
`state/topics.json` keeps each topic's analysed ids and statuses. The daily run checks new items
against active topics (cheap keyword match in code). When an item changes a topic rule's status
(proposed → laid → in force), the brief flags *"Topic '2027 student rules': Graduate route change
now laid, effective 2027-01-01"*. This is where the daily monitor keeps its value.

## 8. Cost and limits
`depth` caps the analysts (5/10/20). The fact-checker runs on every analysed item, one round by
default. Discovery is code, so it costs no tokens. A `normal` topic costs roughly 2–3 daily runs.

## 9. Changes to the daily run (recommended with topic mode)
- Fix or disable the three Parliament sources that have failed every run since 2026-12-11, or
  replace them with the topic-mode search endpoints.
- Make the daily run alert-first: analyse Critical/High items in full, and list the rest as titles
  for the team to promote to a topic or link.

## 10. Open questions
1. Topic requests: interactive only, or also from the Sheet (`TOPIC:` row)?
2. Should topic briefs be stored somewhere permanent (a Claude doc / Notion page) or only in the
   Sheet rows?
3. Depth default and monthly budget.
4. Is a `Suggested publish date` column acceptable in the agent's tab (column AD, agent-written)?

## Demo script for the 2027 student-rules example
1. `topic-research "UK immigration rules affecting international students in 2027"`.
2. Show `candidates.json`: only gov.uk / parliament.uk / legislation.gov.uk URLs.
3. Show one analysis: `legal_status`, effective date, verbatim quote.
4. Show one fact-checker result: pass, or the issues it found.
5. Show the status table: confirmed vs proposed.
6. Show angles by segment and the idea rows in the Sheet (Status = New).
7. Approve two ideas (Owner), then show the next run's content packages in the Content Calendar.
