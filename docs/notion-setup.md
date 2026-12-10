# Notion – manual setup (fallback)

Use this if the Notion connector cannot create databases/views. Property names must match
exactly (the agent writes by name). Full schema and semantics: `.claude/skills/notion-sync/SKILL.md`.

## 1. Page
Create **Content AI Agent** in the boss's workspace. Share it with the Claude Notion integration
(connector) only — nothing else in the workspace needs to be shared.

## 2. Database "Ideas" (inline, inside the page)
| Property | Type | Options |
|---|---|---|
| Title | Title | |
| Summary | Text | |
| Category | Select | Immigration, Job Market, Content Idea |
| Priority | Select | Critical, High, Medium, Low |
| Score | Number | |
| Audience | Number | |
| Timeliness | Number | |
| Educational | Number | |
| Conversion | Number | |
| Engagement | Number | |
| Ease | Number | |
| Sources | URL | |
| Key quote | Text | |
| Verification status | Select | Verified, Needs verification |
| Effective date | Date | |
| Suggested format | Text | |
| Suggested platforms | Multi-select | FB Personal (VI), FB Page (VI), FB Group (VI), Instagram (EN), Threads (VI), TikTok (EN), TikTok (VI), YouTube Shorts (EN) |
| Status | Select | New, Approved, Rejected, Later |
| Requires owner approval | Checkbox | |
| Approved by | Person | |
| Approved at | Date | |
| Planned publish date | Date | |
| Created by agent run | Text | |
| Item ID | Text | |
| Created | Created time | |

Views:
- **Cần duyệt** (table): filter Status is New; sort Requires owner approval ↓, Priority (manual order Critical→Low), Score ↓. Show Title, Category, Priority, Score, Verification status, Effective date, Status.
- **Today's Brief** (table): filter Created time is today; sort Score ↓.
- **By Category** (board): group by Category; filter Status is not Rejected.

Approval routine: Owner reviews all items with Requires owner approval ✓ (immigration).
Either person may approve other items. Set Status → Approved, fill Approved by, Approved at,
Planned publish date, and adjust Suggested platforms. Rejected / Later as needed.

## 3. Database "Agent Log"
| Property | Type |
|---|---|
| Run ID | Title |
| Run date | Date |
| Status | Select: Success, Partial, Failed |
| Items fetched | Number |
| Items new | Number |
| Items written | Number |
| Failed sources | Multi-select |
| Errors | Text |
| Duration (s) | Number |
| Brief | Text |

View **Agent Log** (table): sort Run date ↓.

## 4. Database "Link Inbox"
| Property | Type |
|---|---|
| Link | Title |
| Note | Text |
| Added by | Created by |
| Processed | Checkbox |
| Processed in run | Text |

Paste one link per row (e.g. a UKCISA news page, a Prospects Luminate article, an ISE report).
Add a short note — if the site blocks automated access, the note is what the agent analyses.

## 5. Save ids
Copy each database link (⋯ → Copy link) into `config/settings.yaml → notion`, plus `owner_name`.
