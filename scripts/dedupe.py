"""Keep only items that are new: not processed before and inside the lookback window."""
from __future__ import annotations

from datetime import datetime, timedelta

from .common import parse_dt
from .models import PRIORITY_RANK, Item


def is_recent(item: Item, now: datetime, lookback_days: int) -> bool:
    published = parse_dt(item.published_at)
    if published is None:          # undated (e.g. manual links): always eligible
        return True
    return published >= now - timedelta(days=lookback_days)


def dedupe(items: list[Item], seen: dict, now: datetime, lookback_days: int) -> list[Item]:
    """Drop processed ids, items outside the window, and the same page reported by two sources
    on the same day (first source in sources.yaml order wins). Several items from the *same*
    source with one URL are kept: they are distinct change notes."""
    out, ids = [], set()
    url_day_owner: dict[tuple[str, str], str] = {}
    for item in items:  # owners are fixed before the seen check so reruns stay idempotent
        url_day_owner.setdefault((item.url, (item.published_at or "")[:10]), item.source)
    for item in items:
        if item.id in seen or item.id in ids:
            continue
        if not is_recent(item, now, lookback_days):
            continue
        if url_day_owner[(item.url, (item.published_at or "")[:10])] != item.source:
            continue
        ids.add(item.id)
        out.append(item)
    return out


def sort_for_processing(items: list[Item]) -> list[Item]:
    """Immigration first, then by source priority, newest first."""
    def key(it: Item):
        cat = 0 if it.category == "Immigration" else 1
        ts = parse_dt(it.published_at)
        return (cat, PRIORITY_RANK.get(it.default_priority, 9), -(ts.timestamp() if ts else 0))
    return sorted(items, key=key)


def prune_seen(seen: dict, now: datetime, retention_days: int) -> dict:
    cutoff = now - timedelta(days=retention_days)
    out = {}
    for k, v in seen.items():
        first = parse_dt((v or {}).get("first_seen"))
        if first is None or first >= cutoff:
            out[k] = v
    return out
