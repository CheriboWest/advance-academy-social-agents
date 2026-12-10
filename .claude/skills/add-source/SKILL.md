---
name: add-source
description: Developer guide for adding a new data source to the agent (config entry, fetcher if needed, fixture, test). Use when asked to add, change or remove a news source, feed or API.
---

# Add a source

## 0. Check access first (never scrape)
Find an official machine-readable endpoint: RSS/Atom (`<link rel="alternate" type="application/rss+xml">`
on the homepage), a documented API, or GOV.UK (`https://www.gov.uk/api/content/<path>`,
`https://www.gov.uk/api/search.json?filter_organisations=<slug>`, `<org page>.atom`). Test it with a
one-off fetch in a dev session. If there is none, or it returns 403 to automated clients, add it as
`type: manual` (the team pastes links into the 'Content AI Agent' tab: Item ID empty, URL in Sources). Never scrape LinkedIn or
employer career pages.

## 1. Existing type? Only edit `config/sources.yaml`
Types: `feed` (any RSS/Atom), `govuk_search`, `govuk_page_changes`, `govuk_collection`,
`sponsor_register`, `parliament_written_statements`, `parliament_bills`,
`parliament_committee_publications`, `manual`, `manual_inbox`. Add an entry with a new, stable
`id` (never rename an id: it is part of item ids and source health), `category`,
`default_priority`, and `include_keywords` / `exclude_keywords` to keep volume low.
Add the host to the environment's allowed domains (SETUP.md) and, if analysts must read it, a
`WebFetch(domain:...)` rule in `.claude/settings.json` (official sources only).

## 2. New type
1. Create `scripts/fetch_<kind>.py` with `def fetch_x(source: dict, ctx) -> list[Item]`:
   - use `ctx.http.get(url, params=...)` (retry/backoff built in; offline in tests),
   - build items with `Item.build(source, title=, url=, published_at=, fetched_at=ctx.now_iso,
     excerpt=, version=)`; `version` must change only when the content meaningfully changes,
   - raise on failure (the pipeline isolates it); add informational messages to `ctx.notes`,
   - never write to `ctx.state_dir`; stage files under `ctx.data_dir / "state_updates"` and teach
     `scripts/state_io.py apply_updates` to copy them.
2. Register it in `scripts/fetchers.py` `FETCHERS`.
3. Save a small, trimmed real response in `tests/fixtures/<kind>/` and map its URL in
   `tests/fixtures/offline/routes.json`.
4. Add tests in `tests/test_fetchers.py`: parsing, stable ids, version behaviour, an error case.

## 3. Verify
```
python3 -m pytest
python3 -m scripts.run_pipeline collect --offline --now 2026-12-10T06:45:00Z
```
Then a real `collect` in a dev session (set `AA_DATA_DIR`/`AA_STATE_DIR` to a scratch folder) and
check `data/run_report.json` for the source's status and volume. Commit on a branch; open a PR.
