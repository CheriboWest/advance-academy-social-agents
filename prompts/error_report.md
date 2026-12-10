# Template: run failure report

Use when the daily run hits the Failure path. Plain, factual, no speculation.

---

⚠️ **Agent run failed · {run_id or today's date}**

- **Failed step:** {step number and name}
- **Error:** {exact error text, trimmed to ~300 chars}
- **Done before the failure:** {e.g. "collected 34 new items; 8 analysed; review sheet written: no"}
- **Skipped:** {what did not happen}
- **State saved:** {yes / health-only / no} — {items will be retried tomorrow if not saved}
- **Run log:** {saved on the state branch / not saved: reason}
- **Source problems:** {failed_sources and alerts, if known}

**What a human may need to do:** {one concrete action, e.g. "re-run the scheduled task",
"check the Google Sheets connector is still connected", "network allowlist may be missing host X"}
