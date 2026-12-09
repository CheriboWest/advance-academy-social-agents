"""Shared helpers: paths, config loading, HTTP with retry/backoff, JSON IO, time."""
from __future__ import annotations

import html
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("AA_CONFIG_DIR", ROOT / "config"))
DATA_DIR = Path(os.environ.get("AA_DATA_DIR", ROOT / "data"))
STATE_DIR = Path(os.environ.get("AA_STATE_DIR", ROOT / "state"))
FIXTURES_DIR = ROOT / "tests" / "fixtures"

USER_AGENT = "AdvanceAcademyContentAgent/0.1 (+research bot; official feeds/APIs only)"
HTTP_TIMEOUT = 30


# ---------------------------------------------------------------- config
def load_yaml(name: str) -> Any:
    with open(CONFIG_DIR / name, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_settings() -> dict:
    return load_yaml("settings.yaml")


def load_sources(include_disabled: bool = False) -> list[dict]:
    sources = load_yaml("sources.yaml") or []
    ids = [s["id"] for s in sources]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate source ids in sources.yaml: {sorted(dupes)}")
    if include_disabled:
        return sources
    return [s for s in sources if s.get("enabled", True)]


def load_scoring() -> dict:
    cfg = load_yaml("scoring.yaml")
    total = round(sum(cfg["weights"].values()), 6)
    if total != 1.0:
        raise ValueError(f"scoring weights must sum to 1.0, got {total}")
    return cfg


# ---------------------------------------------------------------- time
def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_dt(value: str | None) -> datetime | None:
    """Parse ISO-8601 or RFC-822 dates; naive values are treated as UTC."""
    if not value:
        return None
    value = value.strip()
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        from email.utils import parsedate_to_datetime

        try:
            dt = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            # Parliament API returns 7 fractional digits, which fromisoformat < 3.11 rejects
            m = re.match(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", value)
            if not m:
                return None
            dt = datetime.fromisoformat(m.group(1))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def local_today(tz: str = "Europe/London") -> str:
    return datetime.now(ZoneInfo(tz)).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- text
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", text))).strip()


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------- json io
def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")
    tmp.replace(path)


# ---------------------------------------------------------------- http
class Http:
    """Thin requests wrapper with bounded retry + exponential backoff."""

    def __init__(self, retries: int = 3, backoff: float = 2.0, timeout: int = HTTP_TIMEOUT):
        import requests
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry

        retry = Retry(
            total=retries,
            connect=retries,
            read=retries,
            backoff_factor=backoff,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET", "HEAD"),
            respect_retry_after_header=True,
        )
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self.timeout = timeout

    def get(self, url: str, params: dict | None = None, stream: bool = False):
        resp = self.session.get(url, params=params, timeout=self.timeout, stream=stream)
        resp.raise_for_status()
        return resp


@dataclass
class FakeResponse:
    content: bytes
    status_code: int = 200
    url: str = ""

    @property
    def text(self) -> str:
        return self.content.decode("utf-8-sig", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)

    def iter_lines(self, decode_unicode: bool = False):
        for line in self.text.splitlines():
            yield line if decode_unicode else line.encode()

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code} for {self.url}")


class OfflineHttp:
    """Serves fixture files instead of the network (tests and `--offline` runs).

    `routes` maps a URL substring to a fixture path relative to tests/fixtures/.
    The longest matching substring wins. Unknown URLs raise, like a network error.
    """

    def __init__(self, routes: dict[str, str] | None = None, base: Path = FIXTURES_DIR):
        if routes is None:
            routes = read_json(base / "offline" / "routes.json", {})
        self.routes = routes
        self.base = base
        self.requested: list[str] = []

    def get(self, url: str, params: dict | None = None, stream: bool = False):
        self.requested.append(url)
        matches = [k for k in self.routes if k in url]
        if not matches:
            raise ConnectionError(f"offline: no fixture for {url}")
        target = self.routes[max(matches, key=len)]
        if target.startswith("HTTP "):
            resp = FakeResponse(b"", status_code=int(target.split()[1]), url=url)
            resp.raise_for_status()
        return FakeResponse((self.base / target).read_bytes(), url=url)
