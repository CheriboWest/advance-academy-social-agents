# Phase 2 – design notes (NOT built)

Goal: Approved idea → multi-platform content package → Content Calendar → reminders.
Phase 3 (Buffer, video-assembly agent, Manychat) is out of scope.

## Flow (added to the daily run, after Phase 1 step 8)
1. `sheets-sync`: read idea rows with `Status = Approved` that have no Content Calendar row yet.
2. For each (cap per run), launch `content-writer` in parallel.
3. Library check: compare the draft against the Library (past published content) — title +
   key-claim similarity; a near-duplicate is flagged, not dropped.
4. Create Content Calendar items (Status = Drafting / Ready for review), one per platform.
5. Brief gets a "Content due" section: items whose Due date ≤ 2 days and Status ≠ Published.
Still never publishes or schedules posts; guard hook unchanged.

## Agent `content-writer` (to create later)
- Model: `sonnet` (writing quality vs cost); tools: `Read, Write` only (works from the analysis
  file + the idea row passed in; no web access → cannot introduce unsourced facts).
- Input: `data/analysis/<id>.json`, approved platforms, `config/settings.yaml → voice` (to add).
- Output `data/content/<id>.json`:
  - Reel script EN (hook ≤3s, 30–60s, on-screen text, CTA)
  - Captions VI: FB Personal, FB Page, FB Group, Threads — rewritten per platform voice, not copied
  - Captions EN: Instagram, YouTube Shorts; TikTok EN/VI
  - hashtags per platform, source line, "Not legal advice" line for immigration
- New skill `brand-voice` (tone per platform, banned claims, CTA library) preloaded into it.

## "Content Calendar" (schema only; needs a decision: a second agent tab, or columns in the same tab)
| Column | Type | Notes |
|---|---|---|
| Title | Title | |
| Idea | Text | Item ID of the idea row (+ HYPERLINK to it) |
| Platform | Dropdown | FB Personal (VI), FB Page (VI), FB Group (VI), Instagram (EN), Threads (VI), TikTok (EN), TikTok (VI), YouTube Shorts (EN) |
| Language | Dropdown | EN, VI |
| Format | Dropdown | Reel, Carousel, Post, Story, Short |
| Script / Caption | Text | agent draft |
| Status | Dropdown | Drafting, Ready for review, Scheduled, Published — agent sets only Drafting / Ready for review |
| Owner | Dropdown | Vi / Admin |
| Due date | Date | from Planned publish date |
| Publish date | Date | human |
| Library check | Dropdown | OK, Possible duplicate |
| Published URL | URL | human |

## Tab "Library" (schema only)
Title · Platform · Published date · URL · Topic tags · Key claims (text) — fed manually or from
Content Calendar rows marked Published.

## Code changes expected
- `config/settings.yaml`: `voice`, `content_mix` (use the placeholder for scheduling balance),
  `max_packages_per_run`.
- `scripts/library_check.py`: deterministic similarity (normalized title + claims, e.g. token
  Jaccard) — Claude only judges borderline cases.
- Hook: extend the Sheets guard so the agent cannot set Content Calendar `Status` to Scheduled/Published.
