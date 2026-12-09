"""GOV.UK fetchers: Search API, Content API change notes, Content API collections.

Atom feeds from GOV.UK use the generic `feed` type (scripts/fetch_feed.py).
"""
from __future__ import annotations

from .common import iso, parse_dt, strip_html, truncate
from .models import Item

GOVUK = "https://www.gov.uk"
CONTENT_API = GOVUK + "/api/content"
SEARCH_API = GOVUK + "/api/search.json"
SEARCH_FIELDS = "title,link,public_timestamp,content_store_document_type,description"


def _iso(value: str | None) -> str | None:
    dt = parse_dt(value)
    return iso(dt) if dt else None


def fetch_search(source: dict, ctx) -> list[Item]:
    params = {"order": "-public_timestamp", "fields": SEARCH_FIELDS, "count": 50}
    params.update(source.get("params", {}))
    data = ctx.http.get(SEARCH_API, params=params).json()
    items = []
    for r in data.get("results", []):
        link = r.get("link", "")
        url = link if link.startswith("http") else GOVUK + link
        pub = _iso(r.get("public_timestamp"))
        items.append(Item.build(
            source, title=r.get("title", ""), url=url, published_at=pub, fetched_at=ctx.now_iso,
            excerpt=r.get("description") or "", version=pub or "",
            extra={"document_type": r.get("content_store_document_type")},
        ))
    return items


def fetch_page_changes(source: dict, ctx) -> list[Item]:
    """One item per change note on a GOV.UK page (e.g. the Immigration Rules).

    Only recent notes matter; dedupe drops anything outside the lookback window.
    """
    path = source["path"]
    data = ctx.http.get(CONTENT_API + path).json()
    page_title = data.get("title", path)
    url = GOVUK + path
    items = []
    for ch in data.get("details", {}).get("change_history", []):
        note = (ch.get("note") or "").strip()
        pub = _iso(ch.get("public_timestamp"))
        if not note or not pub:
            continue
        items.append(Item.build(
            source, title=f"{page_title}: {truncate(note, 140)}", url=url, published_at=pub,
            fetched_at=ctx.now_iso, excerpt=note, version=pub,
            extra={"change_note": note, "page_title": page_title},
        ))
    return items


def fetch_collection(source: dict, ctx) -> list[Item]:
    """One item per document in a GOV.UK collection (e.g. Statements of Changes)."""
    data = ctx.http.get(CONTENT_API + source["path"]).json()
    items = []
    for doc in data.get("links", {}).get("documents", []):
        base_path = doc.get("base_path")
        if not base_path:
            continue
        pub = _iso(doc.get("public_updated_at"))
        items.append(Item.build(
            source, title=doc.get("title", base_path), url=GOVUK + base_path, published_at=pub,
            fetched_at=ctx.now_iso, excerpt=strip_html(doc.get("description") or ""), version=pub or "",
            extra={"document_type": doc.get("document_type")},
        ))
    return items
