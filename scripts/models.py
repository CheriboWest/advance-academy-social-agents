"""Normalised item schema shared by every fetcher."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CATEGORIES = ("Immigration", "Job Market", "Content Idea")
PRIORITIES = ("Critical", "High", "Medium", "Low")
PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITIES)}

_TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid"}


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in _TRACKING_PARAMS]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def make_id(source: str, url: str, version: str = "") -> str:
    """Stable id. `version` distinguishes updates of the same URL (e.g. a new change note)."""
    key = f"{source}|{canonical_url(url)}|{version}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


@dataclass
class Item:
    id: str
    source: str
    title: str
    url: str
    published_at: str | None
    fetched_at: str
    category: str
    raw_excerpt: str = ""
    default_priority: str = "Medium"
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def build(cls, source: dict, *, title: str, url: str, published_at: str | None, fetched_at: str,
              excerpt: str = "", version: str = "", extra: dict | None = None) -> "Item":
        return cls(
            id=make_id(source["id"], url, version or (published_at or "")),
            source=source["id"],
            title=title.strip(),
            url=url,
            published_at=published_at,
            fetched_at=fetched_at,
            category=source.get("category", "Content Idea"),
            raw_excerpt=excerpt,
            default_priority=source.get("default_priority", "Medium"),
            extra=extra or {},
        )

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Item":
        return cls(**data)
