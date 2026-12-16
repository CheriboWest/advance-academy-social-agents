# Phase 2 – content for approved ideas (built)

Goal: Approved idea → multi-platform content package → Content Calendar → due reminders in the brief.
Phase 3 (Buffer, video-assembly agent, Manychat) is out of scope. The agent still never publishes
or schedules posts (guard hook unchanged for that).

## Flow (daily-run step 8b, after the ideas are written)
1. `sheets-sync` procedure D reads the ideas tab (`A1:AC`) and the calendar (`A1:M`).
   `python3 -m scripts.content_rows approved` keeps rows with `Status = Approved` that have no
   calendar row yet. An Immigration idea (or one with *Requires owner approval* ticked) is kept only
   if `Approved by` is the Owner (`sheets.owner_name` / `owner_aliases`); otherwise it is listed in
   the brief as "needs Owner approval". Order: earliest *Planned publish date*, then score. Capped
   by `content.max_packages_per_run` (2); the rest wait for the next run.
2. One `content-writer` (sonnet, Read/Write only, no web) per idea, in parallel. It works from the
   **idea row as approved in the Sheet** (summary, analysis with claims and quotes, sources), so
   human edits to the row are respected and it cannot add unsourced facts.
3. `content_rows check <id>` (deterministic): one piece per requested platform, correct language and
   format, video formats have a script, caption length and hashtag limits per platform, **no links
   other than the idea's sources**, immigration captions carry the disclaimer, captions about a
   `proposed` change say so. Errors go back to the writer once. A package that still fails is
   kept and written as `Drafting`, with the errors listed in Notes.
4. `content_rows calendar` builds the rows (procedure F, live only): one row per platform post,
   **append-only**, one write per idea. Ideas that already have rows are skipped, so a re-run or
   a retry never duplicates.
   - **Due date** = the idea's *Planned publish date*. If that is empty, the script suggests the
     first day ≥ today + `lead_days` that has fewer than `posts_per_platform_per_day` posts on
     that platform, on `posting_weekdays`. The suggestion is marked in Notes.
   - **Status** = `Ready for review` if the checks passed and the idea is Verified; otherwise
     `Drafting`.
   - **Library check**: word overlap (Jaccard) between the new post (title and text) and every
     calendar row of *other* ideas, plus same-title matching. Above `duplicate_threshold`, the post is
     marked "Possible duplicate: <Content ID>". It is flagged, not dropped. The calendar itself is
     the library, so no third tab is needed.
5. `content_rows due` (procedure G) lists posts due within `due_soon_days` that are not Published
   (overdue first) for the brief's **Content** section.

## Tab "Content Calendar" (layout fixed in `scripts/content_rows.py`)
| Col | Header | Written by |
|---|---|---|
| A | Content ID | agent (create) – `<idea id>:<platform slug>` |
| B | Idea ID | agent – Item ID of the idea row |
| C | Created in run | agent |
| D | Title | agent |
| E | Platform | agent – FB Personal (VI), FB Page (VI), FB Group (VI), Instagram (EN), Threads (VI), TikTok (EN), TikTok (VI), YouTube Shorts (EN) |
| F | Language | agent – EN / VI |
| G | Format | agent – Reel, Carousel, Post, Story, Short |
| H | Script / Caption | agent – `SCRIPT` (video/slides) + `CAPTION` |
| I | Hashtags | agent |
| J | Sources | agent – official source URLs |
| K | Library check | agent – OK / Possible duplicate: … |
| L | Notes | agent – suggested date, verification warnings, check errors, Owner check |
| M | Due date | agent – planned or suggested date |
| N | Status | agent on create: Drafting / Ready for review; then **humans**: Scheduled / Published |
| O | Owner | **humans only** – Vi / Admin |
| P | Publish date | **humans only** |
| Q | Published URL | **humans only** |

Filter views: **Cần duyệt nội dung** (Status = Ready for review, by Due date) and **Lịch đăng**
(Status ≠ Published, by Due date and Platform).

## Guard rails (`.claude/hooks/guard_rules.py`)
- The agent works in exactly two tabs (`sheets.tab`, `sheets.calendar_tab`) and their two
  sheet ids. Every other tab, sheet id and spreadsheet is still blocked.
- In the calendar, a write that reaches column N must hold `Drafting` or `Ready for review`. Writes to
  O–Q are blocked. `Approved` is blocked everywhere, as before.
- No publish/schedule tools or social-media APIs (unchanged).

## Settings
`config/settings.yaml → content` (caps, default platforms, lead days, posts per platform per day,
weekdays, due-soon window, duplicate threshold) and `voice` (disclaimers, CTAs). Tone rules are in
the `brand-voice` skill.

## Not built (later)
- `content_mix` balancing (immigration vs job market vs evergreen) when suggesting dates.
- Reading back Published URLs for performance reports.
- Topic mode: see `docs/topic-mode-design.md`.
