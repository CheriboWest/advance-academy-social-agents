"""Register of Licensed Sponsors (workers): find today's CSV via the Content API and diff it
against yesterday's snapshot.

Snapshot format (state/sponsors/workers.tsv): one sorted line per
`Organisation Name \t Town/City \t Route \t Type & Rating`. Stored uncompressed on purpose:
git compresses it and stores day-to-day deltas, so history grows by KBs per day.

The fetcher never writes into state/. It stages the new snapshot in data/state_updates/sponsors/;
`state_io commit` moves it into state/ only on a successful run.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

from .common import read_json, write_json
from .models import Item

CONTENT_API = "https://www.gov.uk/api/content"
SAMPLE_PER_LIST = 25     # names quoted in the item excerpt
EXTRA_CAP = 300          # names kept in item.extra (full lists in data/sponsor_diff.json)

Row = tuple[str, str, str, str]  # org, town, route, rating


def _clean(value: str | None) -> str:
    return " ".join((value or "").replace("\t", " ").split())


def parse_register(csv_text: str) -> set[Row]:
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("﻿")))
    rows: set[Row] = set()
    for r in reader:
        org = _clean(r.get("Organisation Name"))
        if not org:
            continue
        rows.add((org, _clean(r.get("Town/City")), _clean(r.get("Route")), _clean(r.get("Type & Rating"))))
    return rows


def write_snapshot(path: Path, rows: set[Row]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for row in sorted(rows):
            fh.write("\t".join(row) + "\n")


def read_snapshot(path: Path) -> set[Row] | None:
    if not path.exists():
        return None
    rows: set[Row] = set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 4:
                rows.add(tuple(parts))  # type: ignore[arg-type]
    return rows


def diff_registers(old: set[Row], new: set[Row]) -> dict[str, list[dict]]:
    """added / removed / rating_changed, keyed by (org, town, route)."""
    old_by_key: dict[tuple, set[str]] = {}
    new_by_key: dict[tuple, set[str]] = {}
    for org, town, route, rating in old:
        old_by_key.setdefault((org, town, route), set()).add(rating)
    for org, town, route, rating in new:
        new_by_key.setdefault((org, town, route), set()).add(rating)

    def row(k, **kw):
        return {"organisation": k[0], "town": k[1], "route": k[2], **kw}

    added = [row(k, rating=", ".join(sorted(v))) for k, v in new_by_key.items() if k not in old_by_key]
    removed = [row(k, rating=", ".join(sorted(v))) for k, v in old_by_key.items() if k not in new_by_key]
    changed = [
        row(k, old_rating=", ".join(sorted(old_by_key[k])), new_rating=", ".join(sorted(v)))
        for k, v in new_by_key.items() if k in old_by_key and old_by_key[k] != v
    ]
    key = lambda d: (d["organisation"].lower(), d["town"].lower(), d["route"])  # noqa: E731
    return {"added": sorted(added, key=key), "removed": sorted(removed, key=key),
            "rating_changed": sorted(changed, key=key)}


def find_csv_attachment(content: dict) -> dict:
    for att in content.get("details", {}).get("attachments", []):
        if att.get("content_type") == "text/csv" or str(att.get("url", "")).lower().endswith(".csv"):
            return att
    raise ValueError("no CSV attachment found on the sponsor register page")


def _fmt(rows: list[dict], n: int) -> str:
    names = [f"{r['organisation']} ({r['town']}, {r['route']})" for r in rows[:n]]
    more = len(rows) - n
    return "; ".join(names) + (f"; … +{more} more" if more > 0 else "")


def fetch_sponsor_register(source: dict, ctx) -> list[Item]:
    content = ctx.http.get(CONTENT_API + source["path"]).json()
    att = find_csv_attachment(content)
    csv_url = att["url"]
    snap_dir = ctx.state_dir / "sponsors"
    meta = read_json(snap_dir / "meta.json", {}) or {}
    if meta.get("csv_url") == csv_url:
        ctx.notes.append(f"{source['id']}: register unchanged since {meta.get('csv_date')}")
        return []

    new_rows = parse_register(ctx.http.get(csv_url).text)
    old_rows = read_snapshot(snap_dir / "workers.tsv")
    if not new_rows or (old_rows and len(new_rows) < 0.5 * len(old_rows)):
        raise ValueError(f"sponsor CSV looks truncated ({len(new_rows)} rows vs {len(old_rows or [])} before); "
                         "keeping old snapshot")

    stage = ctx.data_dir / "state_updates" / "sponsors"
    write_snapshot(stage / "workers.tsv", new_rows)
    csv_date = csv_url.rsplit("_-_", 1)[-1].removesuffix(".csv") if "_-_" in csv_url else content.get("public_updated_at", "")[:10]
    write_json(stage / "meta.json", {"csv_url": csv_url, "csv_date": csv_date, "rows": len(new_rows),
                                     "page_updated_at": content.get("public_updated_at")})

    if old_rows is None:
        ctx.notes.append(f"{source['id']}: no previous snapshot, baseline created ({len(new_rows)} rows)")
        return []

    diff = diff_registers(old_rows, new_rows)
    write_json(ctx.data_dir / "sponsor_diff.json", {"csv_url": csv_url, "csv_date": csv_date, **diff})
    a, r, c = len(diff["added"]), len(diff["removed"]), len(diff["rating_changed"])
    if a + r + c == 0:
        return []
    excerpt = (
        f"Register dated {csv_date} vs previous snapshot ({meta.get('csv_date', 'unknown')}): "
        f"{a} added, {r} removed, {c} rating changes.\n"
        f"REMOVED: {_fmt(diff['removed'], SAMPLE_PER_LIST) or 'none'}\n"
        f"RATING CHANGED: {_fmt(diff['rating_changed'], SAMPLE_PER_LIST) or 'none'}\n"
        f"ADDED: {_fmt(diff['added'], SAMPLE_PER_LIST) or 'none'}"
    )
    return [Item.build(
        source, title=f"Sponsor register changes {csv_date}: +{a} added, -{r} removed, {c} rating changes",
        url="https://www.gov.uk" + source["path"], published_at=content.get("public_updated_at"),
        fetched_at=ctx.now_iso, excerpt=excerpt, version=csv_url,
        extra={"csv_url": csv_url, "csv_date": csv_date, "counts": {"added": a, "removed": r, "rating_changed": c},
               "added": diff["added"][:EXTRA_CAP], "removed": diff["removed"][:EXTRA_CAP],
               "rating_changed": diff["rating_changed"][:EXTRA_CAP], "full_diff_file": "data/sponsor_diff.json"},
    )]
