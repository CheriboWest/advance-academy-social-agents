# Template: morning brief

Write the brief from `data/brief_input.json`. Language: `language` field (`en` = English; keep
quotes verbatim in English; Vietnamese summaries may be used only if `language` = `vi`).
Short, scannable, max `items` as given (5–8). No item that is not in `items`. No invented facts:
every line comes from brief_input.json.

---

**Advance Academy – Morning brief · {run_id}**
{counts.fetched} fetched · {counts.new} new · {counts.analysed} analysed · {counts.in_brief} below
{if alerts or failed_sources: "⚠️ Sources: " + failed_sources joined + "; " + alerts joined}
{if awaiting review count from the sheet > 0: "🕒 {n} ideas waiting for review > 3 days (tab 'Content AI Agent', filter view Cần duyệt)"}

For each item, in order:

**{n}. [{priority}] {title}** — score {score}/100{if verification_status == "Needs verification": " · ⚠️ Needs verification"}
{summary_en}
- *Effective:* {effective_date or "not stated"} · *Status:* {legal_status, human wording} · *Who:* {who_is_affected}   ← immigration only
- *Why it matters for our clients:* {client_impact}
- *Quote:* "{key_quote.text}" — {key_quote.url}
- *Idea:* {suggested_format} → {suggested_platforms joined}
{for job-market items replace the first bullet with *Key facts:* {key_facts}}

Legal status wording: in_force → "In force"; laid_before_parliament → "Laid before Parliament
(takes effect {effective_date})"; policy_announced → "Announced, rules not yet laid";
proposed → "Proposal only – not law".

Footer (one line each, only if applicable):
- Immigration ideas need Owner approval in the tab 'Content AI Agent' (filter view "Cần duyệt").
- {counts.deferred} more new items deferred to tomorrow (volume cap).
- Non-owner approvals of Immigration ideas to confirm: {list}.
- Warnings: {warnings}.

If there are no items: "No new relevant items today." plus the source status line.
