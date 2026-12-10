"""Generic RSS 2.0 / Atom fetcher, plus the manual Link Inbox fetcher."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

from .common import iso, parse_dt, read_json, strip_html, truncate
from .models import Item

ATOM = "{http://www.w3.org/2005/Atom}"


def parse_feed(xml_text: str) -> list[dict]:
    """Return [{title, url, published, summary, guid}] for RSS 2.0 or Atom."""
    root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    entries: list[dict] = []
    if root.tag == f"{ATOM}feed":
        for e in root.findall(f"{ATOM}entry"):
            link = ""
            for ln in e.findall(f"{ATOM}link"):
                if ln.get("rel", "alternate") == "alternate":
                    link = ln.get("href", "")
                    break
            entries.append({
                "title": (e.findtext(f"{ATOM}title") or "").strip(),
                "url": link,
                "published": e.findtext(f"{ATOM}updated") or e.findtext(f"{ATOM}published"),
                "summary": e.findtext(f"{ATOM}summary") or e.findtext(f"{ATOM}content") or "",
                "guid": e.findtext(f"{ATOM}id") or link,
            })
    else:
        for e in root.iter("item"):
            link = (e.findtext("link") or "").strip()
            entries.append({
                "title": (e.findtext("title") or "").strip(),
                "url": link,
                "published": e.findtext("pubDate"),
                "summary": e.findtext("description") or "",
                "guid": e.findtext("guid") or link,
            })
    return entries


def fetch_feed(source: dict, ctx) -> list[Item]:
    resp = ctx.http.get(source["url"])
    items = []
    for e in parse_feed(resp.text):
        if not e["title"] or not e["url"]:
            continue
        published = parse_dt(e["published"])
        pub = iso(published) if published else None
        items.append(Item.build(
            source, title=e["title"], url=e["url"], published_at=pub, fetched_at=ctx.now_iso,
            excerpt=strip_html(e["summary"]), version=pub or e["guid"],
        ))
    return items


# ---------------------------------------------------------------- manual links
_TITLE_RE = re.compile(r"(?is)<title[^>]*>(.*?)</title>")
_DESC_RE = re.compile(r'(?is)<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']')


def fetch_manual_inbox(source: dict, ctx) -> list[Item]:
    """Links a human pasted into the Google Sheet "Link Inbox" tab.

    The daily-run skill writes them to data/raw/manual_inbox.json as
    [{"url": ..., "note": ..., "inbox_row": ...}] (built by `scripts.sheets_rows inbox`). Each URL is fetched once (no crawling).
    A page that refuses automated access still becomes an item, built from the human's note.
    """
    rows = read_json(ctx.data_dir / "raw" / "manual_inbox.json", []) or []
    items = []
    for row in rows:
        url = (row.get("url") or "").strip()
        if not url:
            continue
        note = (row.get("note") or "").strip()
        title, excerpt, error = "", "", None
        try:
            page = ctx.http.get(url).text
            m = _TITLE_RE.search(page)
            title = strip_html(m.group(1)) if m else ""
            d = _DESC_RE.search(page)
            body = strip_html(page)
            excerpt = strip_html(d.group(1)) if d else ""
            excerpt = truncate((excerpt + " " + body).strip(), 3000)
        except Exception as exc:  # noqa: BLE001 - a bad link must not break the run
            error = f"{type(exc).__name__}: {exc}"
        domain = urlsplit(url).netloc
        src = dict(source, id=source["id"])
        item = Item.build(
            src, title=title or note or url, url=url, published_at=None, fetched_at=ctx.now_iso,
            excerpt=(f"[Human note] {note}\n" if note else "") + excerpt, version="manual",
            extra={"manual_domain": domain, "inbox_row": row.get("inbox_row"),
                   "note": note, "fetch_error": error},
        )
        item.source = f"manual:{domain}"
        items.append(item)
    return items
