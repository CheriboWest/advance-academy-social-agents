"""Deterministic check that quotes in analyses appear verbatim in their (official) source.

    python -m scripts.verify_quotes [--offline]

Updates each data/analysis/<id>.json in place: verification.quote_checks = [{text, url, result}],
result in: verbatim | not_found | unverifiable (PDF / fetch failed) | non_official_domain.
The fact-checker agent still reviews dates and legal status; this script only removes the
"is the quote really there?" question from its workload.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from urllib.parse import urlsplit

from . import common
from .common import Http, OfflineHttp, read_json, strip_html, write_json

_TRANS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
                        "—": "-", " ": " ", "…": "..."})


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.translate(_TRANS)).strip().casefold()


def quotes_of(analysis: dict) -> list[dict]:
    out = []
    kq = analysis.get("key_quote") or {}
    if kq.get("text") and kq.get("url"):
        out.append({"text": kq["text"], "url": kq["url"]})
    for c in analysis.get("claims", []) or []:
        if c.get("quote") and c.get("source_url"):
            out.append({"text": c["quote"], "url": c["source_url"]})
    return out


def check_quote(text: str, url: str, page_cache: dict, http, official: set[str]) -> str:
    host = urlsplit(url).netloc.lower()
    if host not in official:
        return "non_official_domain"
    if url not in page_cache:
        try:
            resp = http.get(url)
            ctype = getattr(resp, "headers", {}).get("Content-Type", "") if hasattr(resp, "headers") else ""
            if "pdf" in ctype or url.lower().endswith(".pdf"):
                page_cache[url] = None
            else:
                page_cache[url] = norm(strip_html(resp.text))
        except Exception:  # noqa: BLE001
            page_cache[url] = None
    page = page_cache[url]
    if page is None:
        return "unverifiable"
    return "verbatim" if norm(text) in page else "not_found"


def verify_all(http) -> dict:
    official = {d.lower() for d in common.load_settings().get("official_domains", [])}
    cache: dict = {}
    summary = {"checked": 0, "verbatim": 0, "not_found": 0, "unverifiable": 0, "non_official_domain": 0,
               "problems": []}
    for path in sorted((common.DATA_DIR / "analysis").glob("*.json")):
        analysis = read_json(path)
        results = []
        for q in quotes_of(analysis):
            r = check_quote(q["text"], q["url"], cache, http, official)
            results.append({**q, "result": r})
            summary["checked"] += 1
            summary[r] += 1
            if r in ("not_found", "non_official_domain") and analysis.get("category", "Immigration") == "Immigration":
                summary["problems"].append({"id": analysis.get("id", path.stem), "url": q["url"], "result": r})
        analysis.setdefault("verification", {})["quote_checks"] = results
        write_json(path, analysis)
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="verify_quotes")
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args(argv)
    http = OfflineHttp() if args.offline else Http(retries=2)
    print(json.dumps(verify_all(http), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
