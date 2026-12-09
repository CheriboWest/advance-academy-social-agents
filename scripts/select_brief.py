"""Pick what goes into the morning brief: Critical always, then highest scores, capped."""
from __future__ import annotations

from .models import PRIORITY_RANK


def select(scored: list[dict], max_items: int, min_items: int) -> list[dict]:
    critical = [a for a in scored if a.get("priority") == "Critical"]
    rest = [a for a in scored if a.get("priority") != "Critical"]
    rest.sort(key=lambda a: (-a.get("total", 0), PRIORITY_RANK.get(a.get("priority"), 9)))
    chosen = list(critical)
    # Non-Low first; Low only to reach the minimum.
    for a in rest:
        if len(chosen) >= max_items:
            break
        if a.get("priority") != "Low":
            chosen.append(a)
    for a in rest:
        if len(chosen) >= min_items:
            break
        if a.get("priority") == "Low":
            chosen.append(a)
    chosen.sort(key=lambda a: (0 if a.get("priority") == "Critical" else 1, -a.get("total", 0)))
    return chosen


def brief_entry(a: dict) -> dict:
    item = a.get("item", {})
    imm = a.get("immigration") or {}
    return {
        "id": a.get("id"),
        "title": a.get("title") or item.get("title"),
        "category": a.get("category") or item.get("category"),
        "priority": a.get("priority"),
        "score": a.get("total"),
        "summary_en": a.get("summary_en"),
        "summary_vi": a.get("summary_vi"),
        "effective_date": imm.get("effective_date"),
        "legal_status": imm.get("legal_status"),
        "who_is_affected": imm.get("who_is_affected"),
        "client_impact": imm.get("client_impact") or (a.get("job_market") or {}).get("client_impact")
        or a.get("client_impact"),
        "key_facts": (a.get("job_market") or {}).get("key_facts"),
        "key_quote": a.get("key_quote"),
        "sources": a.get("sources") or [item.get("url")],
        "verification_status": (a.get("verification") or {}).get("status", "Needs verification"),
        "suggested_format": a.get("suggested_format"),
        "suggested_platforms": a.get("suggested_platforms", []),
    }
