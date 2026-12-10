# Template: urgent alert (only when brief_input.json `critical` is non-empty)

Place at the very top of the final message (and as a separate Slack message if enabled). Same
language as the brief. One block per Critical item, max ~6 lines each. Facts only from the item.

---

🚨 **URGENT – UK immigration change ({count})**

**{title}**
- What changed: {summary_en}
- Effective: {effective_date or "not stated"} · Status: {legal_status wording}
- Who is affected: {who_is_affected}
- Source: "{key_quote.text}" — {key_quote.url}
{if verification_status == "Needs verification": "- ⚠️ Not fully verified yet – check the source before acting."}

Action: Owner to review in the tab 'Content AI Agent' (filter view "Cần duyệt"). Do not publish anything until approved.
