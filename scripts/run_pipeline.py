"""Pipeline CLI: the deterministic steps of a run.

    python -m scripts.run_pipeline collect [--offline]   fetch -> normalize -> dedupe -> data/new_items.json
    python -m scripts.run_pipeline claims <id>           claims-only view of an analysis (for fact-checker)
    python -m scripts.run_pipeline set-verification <id> <Verified|Needs verification> [--rounds N] [--issue TEXT]...
    python -m scripts.run_pipeline finalize              score + select -> data/brief_input.json
    python -m scripts.run_pipeline status                compact run summary

Outputs are small JSON summaries on stdout so the orchestrating session never needs to
open raw data.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import common
from .common import Http, OfflineHttp, iso, read_json, utc_now, write_json
from .dedupe import dedupe, sort_for_processing
from .fetchers import FETCHERS, PASSIVE_TYPES, FetchContext
from .models import Item
from .normalize import normalize
from .score import score_all
from .select_brief import brief_entry, select


# ---------------------------------------------------------------- collect
def update_health(old: dict, results: dict, now: str) -> dict:
    health = dict(old or {})
    for sid, r in results.items():
        if r["status"] not in ("ok", "failed"):
            continue
        h = dict(health.get(sid, {}))
        if r["status"] == "ok":
            h.update(last_ok=now, consecutive_failures=0, last_error=None)
        else:
            h["consecutive_failures"] = int(h.get("consecutive_failures", 0)) + 1
            h["last_error"] = r.get("error")
            h["last_failed"] = now
        health[sid] = h
    return health


def compute_alerts(results: dict, health: dict, settings: dict) -> list[str]:
    cfg = settings.get("alerts", {})
    failed = [sid for sid, r in results.items() if r["status"] == "failed"]
    alerts = []
    if len(failed) >= cfg.get("min_failed_sources", 3):
        alerts.append(f"{len(failed)} sources failed this run: {', '.join(failed)}")
    days = cfg.get("consecutive_failure_days", 3)
    for sid in failed:
        n = health.get(sid, {}).get("consecutive_failures", 0)
        if n >= days:
            alerts.append(f"source '{sid}' has failed {n} runs in a row (last error: {health[sid].get('last_error')})")
    return alerts


def collect(offline: bool = False, http=None, now=None) -> dict:
    t0 = time.monotonic()
    settings = common.load_settings()
    now = now or utc_now()
    now_s = iso(now)
    dd, sd = common.DATA_DIR, common.STATE_DIR
    (dd / "raw").mkdir(parents=True, exist_ok=True)
    ctx = FetchContext(http=http or (OfflineHttp() if offline else Http()), now_iso=now_s,
                       data_dir=dd, state_dir=sd, offline=offline)

    results: dict[str, dict] = {}
    candidates: list[Item] = []
    for source in common.load_sources():
        sid, stype = source["id"], source["type"]
        if stype in PASSIVE_TYPES:
            results[sid] = {"type": stype, "status": "manual"}
            continue
        fetcher = FETCHERS.get(stype)
        if fetcher is None:
            results[sid] = {"type": stype, "status": "failed", "error": f"unknown source type '{stype}'"}
            continue
        try:
            fetched = fetcher(source, ctx)
        except Exception as exc:  # noqa: BLE001 - one broken source must not break the run
            results[sid] = {"type": stype, "status": "failed", "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
            continue
        write_json(dd / "raw" / f"{sid}.json", [i.to_dict() for i in fetched])
        kept, dropped = normalize(fetched, source)
        candidates.extend(kept)
        results[sid] = {"type": stype, "status": "ok", "fetched": len(fetched), "kept": len(kept),
                        "dropped_by_filter": dropped}

    seen = read_json(sd / "seen_items.json", {}) or {}
    new = sort_for_processing(dedupe(candidates, seen, now, settings.get("lookback_days", 7)))
    cap = settings.get("max_new_items", 40)
    to_triage, deferred = new[:cap], new[cap:]
    write_json(dd / "new_items.json", [i.to_dict() for i in to_triage])

    health = update_health(read_json(sd / "source_health.json", {}), results, now_s)
    write_json(dd / "state_updates" / "source_health.json", health)
    alerts = compute_alerts(results, health, settings)
    failed = sorted(sid for sid, r in results.items() if r["status"] == "failed")

    status = read_json(dd / "run_status.json", {}) or {}
    report = {
        "run_id": status.get("run_id"),
        "mode": status.get("mode", "standalone"),
        "offline": offline,
        "generated_at": now_s,
        "duration_s": round(time.monotonic() - t0, 1),
        "counts": {
            "fetched": sum(r.get("fetched", 0) for r in results.values()),
            "after_filter": len(candidates),
            "new": len(new),
            "sent_to_triage": len(to_triage),
            "deferred": len(deferred),
            "immigration_new": sum(1 for i in to_triage if i.category == "Immigration"),
        },
        "failed_sources": failed,
        "alerts": alerts,
        "notes": ctx.notes,
        "sources": results,
    }
    write_json(dd / "run_report.json", report)
    if status:
        status["collected"] = True
        write_json(dd / "run_status.json", status)
    return {k: report[k] for k in ("run_id", "counts", "failed_sources", "alerts", "notes")}


# ---------------------------------------------------------------- claims
CLAIM_FIELDS_IMMIGRATION = ("what_changed", "announced_date", "effective_date", "legal_status", "who_is_affected",
                            "exceptions_transitional")


def claims(item_id: str) -> dict:
    """Conclusions + sources only. Never includes reasoning, scores or content advice."""
    a = read_json(common.DATA_DIR / "analysis" / f"{item_id}.json")
    if a is None:
        raise SystemExit(f"no analysis for {item_id}")
    items = {i["id"]: i for i in read_json(common.DATA_DIR / "new_items.json", []) or []}
    item = items.get(item_id, {})
    imm = a.get("immigration") or {}
    return {
        "id": item_id,
        "category": a.get("category") or item.get("category"),
        "item_title": item.get("title"),
        "item_url": item.get("url"),
        "summary_en": a.get("summary_en"),
        "immigration_claims": {k: imm.get(k) for k in CLAIM_FIELDS_IMMIGRATION} if imm else None,
        "claims": a.get("claims", []),
        "key_quote": a.get("key_quote"),
        "sources": a.get("sources", []),
        "quote_checks": (a.get("verification") or {}).get("quote_checks", []),
    }


def set_verification(item_id: str, status: str, rounds: int | None, issues: list[str]) -> dict:
    path = common.DATA_DIR / "analysis" / f"{item_id}.json"
    a = read_json(path)
    if a is None:
        raise SystemExit(f"no analysis for {item_id}")
    v = a.setdefault("verification", {})
    v["status"] = status
    if rounds is not None:
        v["rounds"] = rounds
    if issues:
        v["issues"] = issues
    write_json(path, a)
    return {"id": item_id, "verification": status}


# ---------------------------------------------------------------- finalize
def finalize() -> dict:
    settings = common.load_settings()
    scoring = score_all()
    scored = read_json(common.DATA_DIR / "scored.json", []) or []
    for a in scored:
        a.setdefault("verification", {}).setdefault("status", "Needs verification")
    chosen = select(scored, settings.get("max_brief_items", 8), settings.get("min_brief_items", 5))
    report = read_json(common.DATA_DIR / "run_report.json", {}) or {}
    status = read_json(common.DATA_DIR / "run_status.json", {}) or {}
    brief = {
        "run_id": status.get("run_id"),
        "mode": status.get("mode"),
        "language": settings.get("brief_language", "en"),
        "counts": {**report.get("counts", {}), "analysed": len(scored), "in_brief": len(chosen)},
        "critical": [brief_entry(a) for a in chosen if a.get("priority") == "Critical"],
        "items": [brief_entry(a) for a in chosen],
        "failed_sources": report.get("failed_sources", []),
        "alerts": report.get("alerts", []),
        "notes": report.get("notes", []),
        "scoring_errors": scoring["errors"],
        "warnings": status.get("warnings", []),
    }
    write_json(common.DATA_DIR / "brief_input.json", brief)
    return {"analysed": len(scored), "in_brief": len(chosen), "critical": len(brief["critical"]),
            "scoring_errors": scoring["errors"]}


# ---------------------------------------------------------------- cli
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="run_pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--offline", action="store_true", help="use tests/fixtures instead of the network")
    c.add_argument("--dry-run", action="store_true", help="accepted for symmetry; collect never writes state")
    c.add_argument("--now", help="pretend current UTC time (ISO), for offline demos against fixtures")
    cl = sub.add_parser("claims")
    cl.add_argument("id")
    sv = sub.add_parser("set-verification")
    sv.add_argument("id")
    sv.add_argument("status", choices=["Verified", "Needs verification"])
    sv.add_argument("--rounds", type=int)
    sv.add_argument("--issue", action="append", default=[])
    sub.add_parser("finalize")
    sub.add_parser("status")
    args = ap.parse_args(argv)

    if args.cmd == "collect":
        from .common import parse_dt
        out = collect(offline=args.offline, now=parse_dt(args.now) if args.now else None)
    elif args.cmd == "claims":
        out = claims(args.id)
    elif args.cmd == "set-verification":
        out = set_verification(args.id, args.status, args.rounds, args.issue)
    elif args.cmd == "finalize":
        out = finalize()
    else:
        out = {"run_status": read_json(common.DATA_DIR / "run_status.json", {}),
               "counts": (read_json(common.DATA_DIR / "run_report.json", {}) or {}).get("counts")}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
