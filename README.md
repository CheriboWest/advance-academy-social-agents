# Advance Academy – AI Social Media Content Agent (Phase 1 + 2)

Every morning at ~06:45 UK time a Claude Code **scheduled task** starts a fresh cloud session on
this repo and runs the `daily-run` skill:

```
state_io pull ─► collect (Python: fetch → normalize → prefilter → dedupe)
   ─► triage (haiku) ─► analysts in parallel (haiku; max 4 items/run)
   ─► verify_quotes (Python) ─► fact-checker (sonnet, claims only) ⟲ fact_check_rounds (1)
   ─► finalize (Python: weighted score, priority, top 5–8)
   ─► Google Sheets, one tab 'Content AI Agent' in the team file: ideas (Status = New), pasted links
   ─► Phase 2: ideas a human Approved ─► content-writer (sonnet, max 2/run) ─► content_rows check
       ─► tab 'Content Calendar': one row per platform post (Drafting / Ready for review)
   ─► morning brief (+ urgent alert if Critical) ─► state_io commit (push branch `state`)
```
Humans review in that tab (filter view **Cần duyệt**) and set Approved / Rejected / Later. The agent never
approves and never posts to social media — enforced by hooks, not only by prompts.

Setup for a new account: **[SETUP.md](SETUP.md)**. Rules for Claude: **[CLAUDE.md](CLAUDE.md)**.

## Sources (checked live 2026-12-09)
| Source | Access | Priority |
|---|---|---|
| Immigration Rules change notes | GOV.UK Content API `/api/content/guidance/immigration-rules` | Critical |
| Statements of Changes | Content API collection (its Atom feed 404s) | Critical |
| Home Office | Atom `/government/organisations/home-office.atom` (+ keyword filter) | Critical |
| UK Visas and Immigration | Search API `filter_organisations=uk-visas-and-immigration` | Critical |
| Register of Licensed Sponsors (workers) | Content API → daily CSV (≈11 MB, 142k rows) → diff vs snapshot | High |
| Migration Advisory Committee | Atom | High |
| Parliament: Home Office written statements, immigration bills, committee publications | Parliament APIs | High/Medium |
| ONS labour market | Release calendar RSS (+ keyword filter) | Medium |
| UKCISA, Prospects/Luminate, targetjobs, ISE, Gradcracker, Bright Network, CIPD | **manual** – no feed, or 403 to bots. Paste links into the agent's tab (Item ID empty, URL in Sources) | — |

LinkedIn and employer career pages are never scraped.

**Sponsor register snapshot**: stored on `state` as a sorted, *uncompressed* TSV
(`org, town, route, rating`). Git compresses it (~1.7 MB) and stores daily deltas, so history grows
by KBs per day; a gzip file would add ~1.7 MB per day. The diff (added / removed / rating changed,
e.g. A→B) becomes one summary item per day. The CSV is published ~10:00, so the 06:45 run compares
yesterday's file (one-day lag).

## Repo map
| Path | What |
|---|---|
| `config/sources.yaml` | all sources; add/disable without code changes |
| `config/scoring.yaml` | 6 weights (25/20/20/15/10/10) + priority rules |
| `config/settings.yaml` | language (en), caps, delivery, alert thresholds, spreadsheet id, state branch, content-mix placeholder |
| `scripts/run_pipeline.py` | CLI: `collect`, `claims`, `set-verification`, `finalize`, `status` |
| `scripts/fetch_*.py`, `fetchers.py` | fetchers by endpoint type + registry |
| `scripts/normalize.py`, `dedupe.py` | cleaning, keyword prefilter, dedupe (seen ids, 7-day window, cross-source) |
| `scripts/score.py`, `select_brief.py` | weighted total, priority, brief selection |
| `scripts/verify_quotes.py` | checks quotes appear verbatim on official pages |
| `scripts/state_io.py` | `pull` / `commit` / `mark` – state on branch `state` (fallback `claude/state`) |
| `prompts/` | brief, urgent alert, error report templates |
| `.claude/skills/` | `daily-run`, `dry-run`, `score-idea`, `sheets-sync`, `add-source` |
| `.claude/agents/` | `triage`, `immigration-analyst`, `job-market-analyst`, `fact-checker` |
| `.claude/hooks/` | `guard_rules.py` (PreToolUse), `check_run_complete.py` (Stop) |
| `scripts/sheets_rows.py` | builds every Google Sheets write (fixed columns, idempotent upsert by Item ID) |
| `scripts/content_rows.py` | Phase 2: approved ideas, package checks, calendar rows (append-only), suggested dates, library check, content due |
| `docs/` | Google Sheets manual setup, Phase 2 design, topic-mode design (not built) |

## Normalized item
`id, source, title, url, published_at, fetched_at, category, raw_excerpt` (+ `default_priority`,
`extra`). `id = sha1(source | canonical url | version)[:16]`; `version` changes when the content
changes (new change note, new bill stage, new CSV), so updates of the same page become new items.

## State (branch `state`)
`seen_items.json` (processed ids, pruned after 120 days) · `source_health.json` (consecutive
failures per source) · `sponsors/workers.tsv` + `meta.json` · `last_run.json`.
An item is marked processed only when triage dropped it or it was written to the review sheet, so failures
are retried the next day. Items beyond the per-run caps also stay new.

## Errors
Each source is fetched in isolation with retry + exponential backoff (3 tries). A failing source
makes the run `Partial`, is listed in the brief and the run log (`run_log.jsonl` on `state`), and triggers an alert when ≥3 sources
fail in one run or one source fails 3 runs in a row (`config/settings.yaml → alerts`). Fatal errors
follow the Failure path in `daily-run`; the Stop hook prevents a run from ending silently.

## Development
```bash
pip install -r requirements-dev.txt
```
```bash
python3 -m pytest
```
```bash
python3 -m scripts.run_pipeline collect --offline --now 2026-12-10T06:45:00Z
```
Tests never touch the network (fixtures in `tests/fixtures/`, a socket guard fails any real call).
Real collect without touching the repo: `AA_DATA_DIR=/tmp/aa/data AA_STATE_DIR=/tmp/aa/state python3 -m scripts.run_pipeline collect`.

In Claude Code: "Run the dry-run skill" runs everything except Google Sheets writes and the state push.

### `/loop` while tuning prompts
`/loop` is for development only (it dies with the session). Useful patterns:
- `/loop 15m Run the dry-run skill with the offline collect, analyse at most 3 items, and compare the brief with the previous one` — iterate on agent prompts / `score-idea` examples and watch the brief change.
- `/loop python3 -m pytest` (self-paced) while refactoring.

## Phase 2 – content for approved ideas
Built: see [docs/phase2-design.md](docs/phase2-design.md). Needs the 'Content Calendar' tab set up
once (`sheets-sync` procedure E step 5) and `sheets.calendar_sheet_id` filled in; until then the
run skips Phase 2 and says so in the brief.

## Topic mode
Designed, not built: research a chosen topic end to end
([docs/topic-mode-design.md](docs/topic-mode-design.md)).
