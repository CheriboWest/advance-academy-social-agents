"""Fetcher registry. A source's `type` in config/sources.yaml selects the function here."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import fetch_feed, fetch_govuk, fetch_parliament, fetch_sponsors
from .models import Item


@dataclass
class FetchContext:
    http: object                 # common.Http or common.OfflineHttp
    now_iso: str
    data_dir: Path
    state_dir: Path
    offline: bool = False
    notes: list[str] = field(default_factory=list)   # informational messages for the run report


Fetcher = Callable[[dict, FetchContext], list[Item]]

FETCHERS: dict[str, Fetcher] = {
    "feed": fetch_feed.fetch_feed,
    "manual_inbox": fetch_feed.fetch_manual_inbox,
    "govuk_search": fetch_govuk.fetch_search,
    "govuk_page_changes": fetch_govuk.fetch_page_changes,
    "govuk_collection": fetch_govuk.fetch_collection,
    "sponsor_register": fetch_sponsors.fetch_sponsor_register,
    "parliament_written_statements": fetch_parliament.fetch_written_statements,
    "parliament_bills": fetch_parliament.fetch_bills,
    "parliament_committee_publications": fetch_parliament.fetch_committee_publications,
}

# Types that are declared for documentation but never fetched.
PASSIVE_TYPES = {"manual"}
