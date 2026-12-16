"""Phase 2: approved ideas -> content packages -> 'Content Calendar' tab. Deterministic parts only.

The calendar is the agent's SECOND tab (`config/settings.yaml → sheets.calendar_tab`), one row per
platform post. The agent only appends rows (columns A..M, Status = Drafting / Ready for review);
Status afterwards, Owner, Publish date and Published URL belong to humans (hook-enforced).
Nothing here touches the network; Claude reads/writes the Sheet with the connector.

    python -m scripts.content_rows approved data/content_sheet.json  -> data/approved_ideas.json
    python -m scripts.content_rows check <idea_id>                    -> stdout {ok, errors, warnings}
    python -m scripts.content_rows calendar data/content_sheet.json  -> data/calendar_ops.json
    python -m scripts.content_rows due data/calendar_values.json     -> data/content_due.json
    python -m scripts.content_rows setup                              -> stdout (header, validation)

data/content_sheet.json   = {"ideas": <'Content AI Agent'!A1:AC>, "calendar": <'Content Calendar'!A1:M>}
data/calendar_values.json = {"calendar": <'Content Calendar'!A1:Q>}
data/content/<idea_id>.json is written by the content-writer agent (schema in its prompt).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import common
from .common import read_json, write_json
from .models import canonical_url
from .sheets_rows import IDEAS_COLUMNS, _as_rows, _truthy, a1, cell, col_letter

# ---------------------------------------------------------------- layout (single source of truth)
CALENDAR_COLUMNS = [
    # agent-written on create only (A..M)
    "Content ID", "Idea ID", "Created in run", "Title", "Platform", "Language", "Format",
    "Script / Caption", "Hashtags", "Sources", "Library check", "Notes", "Due date",
    # agent writes Drafting / Ready for review on create, then humans (N)
    "Status",
    # humans only (O..Q)
    "Owner", "Publish date", "Published URL",
]
CAL_IDX = {name: i for i, name in enumerate(CALENDAR_COLUMNS)}
CAL_LAST_AGENT_COL = col_letter(CAL_IDX["Due date"])        # M
CAL_STATUS_COL = col_letter(CAL_IDX["Status"])              # N
CAL_LAST_COL = col_letter(len(CALENDAR_COLUMNS) - 1)         # Q

CAL_STATUS_OPTIONS = ["Drafting", "Ready for review", "Scheduled", "Published"]
AGENT_STATUSES = ("Drafting", "Ready for review")            # the only values the agent writes
OWNER_OPTIONS = ["Vi", "Admin"]
FORMATS = ["Reel", "Carousel", "Post", "Story", "Short"]
VIDEO_FORMATS = ("Reel", "Short")

# platform -> (language, default format, caption limit in characters, max hashtags)
PLATFORMS = {
    "FB Personal (VI)": ("VI", "Post", 5000, 5),
    "FB Page (VI)": ("VI", "Post", 5000, 5),
    "FB Group (VI)": ("VI", "Post", 5000, 3),
    "Instagram (EN)": ("EN", "Carousel", 2200, 30),
    "Threads (VI)": ("VI", "Post", 500, 3),
    "TikTok (EN)": ("EN", "Reel", 2200, 8),
    "TikTok (VI)": ("VI", "Reel", 2200, 8),
    "YouTube Shorts (EN)": ("EN", "Short", 5000, 15),
}
URL_RE = re.compile(r"https?://[^\s)\]>\"'，,]+")
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def settings() -> dict:
    return common.load_settings()


def calendar_tab() -> str:
    return (settings().get("sheets") or {}).get("calendar_tab") or "Content Calendar"


def content_cfg() -> dict:
    return settings().get("content") or {}


def slug(platform: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", platform.lower()).strip("-")


def content_id(idea_id: str, platform: str) -> str:
    return f"{idea_id}:{slug(platform)}"


# ---------------------------------------------------------------- dates
def parse_sheet_date(value) -> date | None:
    """Dates as get_values returns them: ISO, dd/mm/yyyy (UK/VN locale) or a serial number."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return date(1899, 12, 30) + timedelta(days=int(value))
    s = str(value).strip().lstrip("'")
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            pass
    return None


def local_today() -> date:
    return datetime.now(ZoneInfo(settings().get("timezone", "Europe/London"))).date()


# ---------------------------------------------------------------- approved ideas
def _row_dict(row: list, columns: list[str]) -> dict:
    row = list(row) + [""] * (len(columns) - len(row))
    return {name: (row[i] if not isinstance(row[i], str) else row[i].strip()) for i, name in enumerate(columns)}


def platforms_of(text: str, default: list[str]) -> list[str]:
    found = [p for p in PLATFORMS if p.lower() in str(text or "").lower()]
    return found or [p for p in default if p in PLATFORMS]


def owners() -> set[str]:
    cfg = settings().get("sheets") or {}
    return {n.strip().lower() for n in [cfg.get("owner_name", ""), *(cfg.get("owner_aliases") or [])] if n}


def approved_ideas(idea_rows: list[list], calendar_rows: list[list], cap: int,
                   default_platforms: list[str], owner_names: set[str]) -> dict:
    """Ideas with Status = Approved and no calendar row yet, Owner rule applied, capped."""
    done = {str(r[1]).strip() for r in calendar_rows[1:] if len(r) > 1 and str(r[1]).strip()}
    ready, skipped = [], []
    for i, raw in enumerate(idea_rows[1:], start=2):
        r = _row_dict(raw, IDEAS_COLUMNS)
        iid = str(r["Item ID"])
        if not iid or str(r["Status"]) != "Approved" or iid in done:
            continue
        needs_owner = r["Category"] == "Immigration" or _truthy(r["Requires owner approval"])
        if needs_owner and str(r["Approved by"]).strip().lower() not in owner_names:
            skipped.append({"id": iid, "title": r["Title"], "row": i,
                            "reason": f"needs Owner approval (approved by {r['Approved by'] or '(empty)'})"})
            continue
        planned = parse_sheet_date(r["Planned publish date"])
        ready.append({
            "id": iid, "row": i, "title": r["Title"], "category": r["Category"], "priority": r["Priority"],
            "score": r["Score"], "summary_en": r["Summary (EN)"], "summary_vi": r["Summary (VI)"],
            "legal_status": r["Legal status"], "effective_date": r["Effective date"],
            "who_is_affected": r["Who is affected"], "client_impact": r["Client impact"],
            "key_quote": r["Key quote"],
            "sources": [u for u in str(r["Sources"]).split() if u.lower().startswith("http")],
            "verification_status": r["Verification status"] or "Needs verification",
            "suggested": r["Suggested format / platforms"],
            "platforms": platforms_of(r["Suggested format / platforms"], default_platforms),
            "analysis": r["Analysis"],
            "planned_publish_date": planned.isoformat() if planned else None,
            "immigration": r["Category"] == "Immigration",
        })

    def order(idea):
        try:
            score = float(str(idea["score"]).lstrip("'") or 0)
        except ValueError:
            score = 0.0
        return (idea["planned_publish_date"] or "9999-12-31", -score)

    ready.sort(key=order)
    return {"ideas": ready[:cap], "deferred": [x["id"] for x in ready[cap:]], "skipped": skipped}


# ---------------------------------------------------------------- package check
def _urls(text: str) -> set[str]:
    return {canonical_url(u.rstrip(".;:")) for u in URL_RE.findall(text or "")}


def check_package(pkg: dict, idea: dict, voice: dict) -> dict:
    """Deterministic checks on a content-writer package. Errors = must fix; warnings = note only."""
    errors, warnings = [], []
    allowed_urls = {canonical_url(u) for u in idea.get("sources") or []}
    pieces = pkg.get("pieces") or []
    if pkg.get("idea_id") != idea["id"]:
        errors.append(f"idea_id must be {idea['id']}")
    want = list(idea.get("platforms") or [])
    got = [p.get("platform") for p in pieces]
    for p in want:
        if got.count(p) != 1:
            errors.append(f"need exactly one piece for platform '{p}' (found {got.count(p)})")
    for p in got:
        if p not in want:
            errors.append(f"platform '{p}' was not requested for this idea (allowed: {', '.join(want)})")
    if not pkg.get("sources"):
        errors.append("sources is empty: list the idea's source URLs you relied on")
    for u in pkg.get("sources") or []:
        if canonical_url(u) not in allowed_urls:
            errors.append(f"source {u} is not one of the idea's sources")
    for p in pieces:
        plat = p.get("platform")
        if plat not in PLATFORMS:
            continue
        lang, _, limit, max_tags = PLATFORMS[plat]
        tag = f"[{plat}]"
        if p.get("language") != lang:
            errors.append(f"{tag} language must be {lang}")
        fmt = p.get("format")
        if fmt not in FORMATS:
            errors.append(f"{tag} format must be one of {', '.join(FORMATS)}")
        caption = str(p.get("caption") or "").strip()
        script = str(p.get("script") or "").strip()
        if not caption:
            errors.append(f"{tag} caption is empty")
        if len(caption) > limit:
            errors.append(f"{tag} caption has {len(caption)} characters; limit is {limit}")
        if fmt in VIDEO_FORMATS and not script:
            errors.append(f"{tag} a {fmt} needs a script (hook, beats, on-screen text, CTA)")
        tags = p.get("hashtags") or []
        if len(tags) > max_tags:
            errors.append(f"{tag} {len(tags)} hashtags; at most {max_tags}")
        bad = [t for t in tags if not re.fullmatch(r"#[\wÀ-ỹ]+", str(t))]
        if bad:
            errors.append(f"{tag} hashtags must be single words starting with #: {bad}")
        extra = _urls(caption + "\n" + script) - allowed_urls
        if extra:
            errors.append(f"{tag} links not in the idea's sources: {sorted(extra)}")
        if idea.get("immigration"):
            disclaimer = voice.get("disclaimer_vi" if lang == "VI" else "disclaimer_en") or ""
            if disclaimer and disclaimer.lower() not in caption.lower():
                errors.append(f"{tag} immigration caption must contain the disclaimer: \"{disclaimer}\"")
            if str(idea.get("legal_status") or "").startswith("proposed") and \
                    not re.search(r"(propos|đề xuất|dự kiến|chưa (chính thức|có hiệu lực))", caption, re.I):
                errors.append(f"{tag} the change is only proposed: the caption must say so")
    if str(idea.get("verification_status")) != "Verified":
        warnings.append("idea is not Verified: check the facts against the source before publishing")
    return {"id": idea["id"], "ok": not errors, "errors": errors, "warnings": warnings}


# ---------------------------------------------------------------- library check
_STOP = set("""the and for with that this from your you are was were have has not but all can will
about into what when who how our out more than then them they their there its it's also just
của và các những cho với là được một này khi không có để trong người bạn từ về đã sẽ thì như
nếu theo hay hoặc vào ra lên làm""".split())


def tokens(text: str) -> set[str]:
    text = URL_RE.sub(" ", str(text or "").lower())
    return {w for w in re.findall(r"[\wÀ-ỹ]+", text) if len(w) >= 3 and w not in _STOP and not w.isdigit()}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def library_check(title: str, text: str, idea_id: str, library: list[dict], threshold: float) -> str:
    """Compare against calendar rows of OTHER ideas (title + text word overlap)."""
    mine = tokens(f"{title} {text}")
    best, best_row = 0.0, None
    for row in library:
        if row["idea_id"] == idea_id:
            continue
        if row["title"] and str(row["title"]).strip().lower() == str(title).strip().lower():
            return f"Possible duplicate: same title as {row['content_id']}"
        s = jaccard(mine, row["tokens"])
        if s > best:
            best, best_row = s, row
    if best_row and best >= threshold:
        return f"Possible duplicate: {best_row['content_id']} ({best:.2f} overlap)"
    return "OK"


# ---------------------------------------------------------------- calendar ops
def _calendar_library(calendar_rows: list[list]) -> list[dict]:
    lib = []
    for raw in calendar_rows[1:]:
        r = _row_dict(raw, CALENDAR_COLUMNS)
        if r["Content ID"]:
            lib.append({"content_id": r["Content ID"], "idea_id": r["Idea ID"], "title": r["Title"],
                        "platform": r["Platform"], "due": parse_sheet_date(r["Due date"]),
                        "tokens": tokens(f"{r['Title']} {r['Script / Caption']}")})
    return lib


def suggest_date(platform: str, taken: dict, start: date, per_day: int, weekdays: list[str]) -> date:
    allowed = {WEEKDAYS.index(w) for w in weekdays if w in WEEKDAYS} or set(range(7))
    d = start
    for _ in range(366):
        if d.weekday() in allowed and taken.get((platform, d), 0) < per_day:
            return d
        d += timedelta(days=1)
    return start


def piece_text(p: dict) -> str:
    parts = []
    if p.get("script"):
        parts.append("SCRIPT\n" + str(p["script"]).strip())
    if p.get("caption"):
        parts.append(("CAPTION\n" if parts else "") + str(p["caption"]).strip())
    return "\n\n".join(parts)


def calendar_ops(approved: dict, packages: dict[str, dict], checks: dict[str, dict], calendar_rows: list[list],
                 run_id: str, today: date, cfg: dict) -> dict:
    """Append one block of rows per idea (one op per idea, so a failed op only affects that idea)."""
    lib = _calendar_library(calendar_rows)
    existing_ideas = {row["idea_id"] for row in lib}
    taken: dict = {}
    for row in lib:
        if row["due"]:
            taken[(row["platform"], row["due"])] = taken.get((row["platform"], row["due"]), 0) + 1
    start = today + timedelta(days=int(cfg.get("lead_days", 2)))
    per_day = int(cfg.get("posts_per_platform_per_day", 1))
    weekdays = cfg.get("posting_weekdays") or WEEKDAYS
    threshold = float(cfg.get("duplicate_threshold", 0.5))
    next_row = max(len(calendar_rows), 1) + 1
    ops, missing, written_rows = [], [], 0
    for idea in approved.get("ideas") or []:
        iid = idea["id"]
        if iid in existing_ideas:
            continue
        pkg = packages.get(iid)
        if not pkg:
            missing.append(iid)
            continue
        chk = checks.get(iid) or {"ok": False, "errors": ["not checked"], "warnings": []}
        status = "Ready for review" if chk["ok"] and not chk["warnings"] else "Drafting"
        planned = parse_sheet_date(idea.get("planned_publish_date"))
        rows, new_lib = [], []
        for p in pkg.get("pieces") or []:
            plat = p.get("platform")
            if plat not in PLATFORMS:
                continue
            text = piece_text(p)
            notes = []
            if planned:
                due = planned
            else:
                due = suggest_date(plat, taken, start, per_day, weekdays)
                notes.append("Suggested date – change it if needed")
            taken[(plat, due)] = taken.get((plat, due), 0) + 1
            notes += [f"⚠️ {w}" for w in chk.get("warnings") or []]
            notes += [f"❌ {e}" for e in chk.get("errors") or []]
            if idea.get("immigration"):
                notes.append("Immigration: Owner checks before publishing")
            lib_note = library_check(idea.get("title") or pkg.get("title") or "", text, iid, lib, threshold)
            cid = content_id(iid, plat)
            rows.append([cell(cid), cell(iid), cell(run_id), cell(pkg.get("title") or idea.get("title")),
                         cell(plat), cell(PLATFORMS[plat][0]), cell(p.get("format") or PLATFORMS[plat][1]),
                         cell(text), cell(" ".join(p.get("hashtags") or [])),
                         cell("\n".join(pkg.get("sources") or idea.get("sources") or [])),
                         cell(lib_note), cell("\n".join(notes)), cell(due.isoformat()), status])
            new_lib.append({"content_id": cid, "idea_id": iid, "title": pkg.get("title") or idea.get("title"),
                            "platform": plat, "due": due, "tokens": tokens(text)})
        if not rows:
            missing.append(iid)
            continue
        lib.extend(new_lib)
        end = next_row + len(rows) - 1
        ops.append({"range": a1(f"A{next_row}:{CAL_STATUS_COL}{end}", calendar_tab()), "values": rows,
                    "ids": [iid], "status": status})
        next_row = end + 1
        written_rows += len(rows)
    return {"tab": calendar_tab(), "ops": ops,
            "summary": {"ideas": len(ops), "rows": written_rows, "missing_packages": missing}}


# ---------------------------------------------------------------- due soon (brief)
def due_soon(calendar_rows: list[list], today: date, days: int) -> dict:
    items, counts = [], {}
    for i, raw in enumerate(calendar_rows[1:], start=2):
        r = _row_dict(raw, CALENDAR_COLUMNS)
        if not r["Content ID"]:
            continue
        status = str(r["Status"]) or "(empty)"
        counts[status] = counts.get(status, 0) + 1
        due = parse_sheet_date(r["Publish date"]) or parse_sheet_date(r["Due date"])
        if status != "Published" and due and due <= today + timedelta(days=days):
            items.append({"content_id": r["Content ID"], "title": r["Title"], "platform": r["Platform"],
                          "due": due.isoformat(), "status": status, "owner": r["Owner"], "row": i,
                          "overdue": due < today})
    items.sort(key=lambda x: (x["due"], x["platform"]))
    return {"today": today.isoformat(), "within_days": days, "due": items, "status_counts": counts}


# ---------------------------------------------------------------- setup spec
def setup_spec() -> dict:
    t = calendar_tab()
    c = {name: col_letter(i) for name, i in CAL_IDX.items()}
    return {
        "tab": t,
        "header": {"range": a1(f"A1:{CAL_LAST_COL}1", t), "values": [CALENDAR_COLUMNS]},
        "dropdowns": {a1(f"{c['Status']}2:{c['Status']}", t): CAL_STATUS_OPTIONS,
                      a1(f"{c['Owner']}2:{c['Owner']}", t): OWNER_OPTIONS,
                      a1(f"{c['Platform']}2:{c['Platform']}", t): list(PLATFORMS),
                      a1(f"{c['Format']}2:{c['Format']}", t): FORMATS},
        "dates": [a1(f"{c['Publish date']}2:{c['Publish date']}", t)],
        "filter_views": [
            {"title": "Cần duyệt nội dung", "criteria": {c["Status"]: "equals Ready for review"},
             "sort": [f"{c['Due date']} asc"]},
            {"title": "Lịch đăng", "criteria": {c["Status"]: "not equals Published"},
             "sort": [f"{c['Due date']} asc", f"{c['Platform']} asc"]},
        ],
        "status_colours": {"Drafting": "light grey", "Ready for review": "light yellow",
                           "Scheduled": "light blue", "Published": "light green"},
        "freeze_rows": 1,
        "agent_columns": f"A:{CAL_LAST_AGENT_COL} (+ {c['Status']} on create: Drafting / Ready for review)",
        "human_columns": f"{c['Owner']}:{CAL_LAST_COL} (and {c['Status']} after create)",
    }


# ---------------------------------------------------------------- cli
def _load(path) -> dict:
    data = read_json(Path(path), {}) or {}
    return data if isinstance(data, dict) else {}


def _run_id(dd: Path) -> str:
    return (read_json(dd / "run_status.json", {}) or {}).get("run_id") or "manual"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="content_rows")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("approved")
    p.add_argument("values", help='JSON {"ideas": A1:AC values, "calendar": A1:M values}')
    p = sub.add_parser("check")
    p.add_argument("id")
    p = sub.add_parser("calendar")
    p.add_argument("values", help='JSON {"calendar": A1:M values} (re-read just before writing)')
    p = sub.add_parser("due")
    p.add_argument("values", help='JSON {"calendar": A1:Q values}')
    sub.add_parser("setup")
    args = ap.parse_args(argv)
    dd = common.DATA_DIR
    cfg = content_cfg()

    if args.cmd == "approved":
        data = _load(args.values)
        out = approved_ideas(_as_rows(data.get("ideas")), _as_rows(data.get("calendar")),
                             int(cfg.get("max_packages_per_run", 2)), cfg.get("default_platforms") or [], owners())
        write_json(dd / "approved_ideas.json", out)
        print(json.dumps({"file": "data/approved_ideas.json", "ideas": [i["id"] for i in out["ideas"]],
                          "deferred": len(out["deferred"]), "skipped": out["skipped"]}, ensure_ascii=False))
    elif args.cmd == "check":
        ideas = {i["id"]: i for i in (read_json(dd / "approved_ideas.json", {}) or {}).get("ideas", [])}
        if args.id not in ideas:
            raise SystemExit(f"{args.id} is not in data/approved_ideas.json")
        pkg = read_json(dd / "content" / f"{args.id}.json")
        if pkg is None:
            raise SystemExit(f"no data/content/{args.id}.json")
        out = check_package(pkg, ideas[args.id], settings().get("voice") or {})
        checks = read_json(dd / "content_checks.json", {}) or {}
        checks[args.id] = out
        write_json(dd / "content_checks.json", checks)
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif args.cmd == "calendar":
        data = _load(args.values)
        approved = read_json(dd / "approved_ideas.json", {}) or {}
        packages = {i["id"]: read_json(dd / "content" / f"{i['id']}.json")
                    for i in approved.get("ideas", []) if (dd / "content" / f"{i['id']}.json").exists()}
        out = calendar_ops(approved, packages, read_json(dd / "content_checks.json", {}) or {},
                           _as_rows(data.get("calendar")), _run_id(dd), local_today(), cfg)
        write_json(dd / "calendar_ops.json", out)
        print(json.dumps({"file": "data/calendar_ops.json", **out["summary"], "ops": len(out["ops"])}))
    elif args.cmd == "due":
        out = due_soon(_as_rows(_load(args.values).get("calendar")), local_today(), int(cfg.get("due_soon_days", 2)))
        write_json(dd / "content_due.json", out)
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(setup_spec(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
