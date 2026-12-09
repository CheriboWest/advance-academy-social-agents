"""Clean fetched items and apply the deterministic keyword prefilter from sources.yaml."""
from __future__ import annotations

from .common import iso, parse_dt, strip_html, truncate
from .models import CATEGORIES, PRIORITIES, Item, canonical_url

EXCERPT_LIMIT = 1500
MANUAL_EXCERPT_LIMIT = 3000


def _matches(text: str, keywords: list[str]) -> bool:
    return any(k.lower() in text for k in keywords)


def keep_by_keywords(item: Item, source: dict) -> bool:
    text = f"{item.title} {item.raw_excerpt}".lower()
    include = source.get("include_keywords") or []
    exclude = source.get("exclude_keywords") or []
    if include and not _matches(text, include):
        return False
    if exclude and _matches(text, exclude):
        return False
    return True


def normalize_item(item: Item) -> Item | None:
    title = strip_html(item.title)
    if not title or not item.url:
        return None
    item.title = truncate(title, 300)
    item.url = canonical_url(item.url)
    limit = MANUAL_EXCERPT_LIMIT if item.source.startswith("manual:") else EXCERPT_LIMIT
    item.raw_excerpt = truncate(strip_html(item.raw_excerpt) if "<" in item.raw_excerpt else item.raw_excerpt.strip(), limit)
    dt = parse_dt(item.published_at)
    item.published_at = iso(dt) if dt else None
    if item.category not in CATEGORIES:
        item.category = "Content Idea"
    if item.default_priority not in PRIORITIES:
        item.default_priority = "Medium"
    return item


def normalize(items: list[Item], source: dict) -> tuple[list[Item], int]:
    """Return (kept items, number dropped by the keyword prefilter)."""
    kept, dropped = [], 0
    for raw in items:
        item = normalize_item(raw)
        if item is None:
            continue
        if not keep_by_keywords(item, source):
            dropped += 1
            continue
        kept.append(item)
    return kept, dropped
