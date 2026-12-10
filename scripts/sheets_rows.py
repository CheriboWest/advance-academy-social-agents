"""Build the exact Google Sheets writes for the review desk, so Claude only relays them.

The review desk is ONE tab ("Content AI Agent" by default, `config/settings.yaml → sheets.tab`) in
the team's spreadsheet. The agent never reads or writes any other tab (hook-enforced).
Columns (IDEAS_COLUMNS): A..X written by the agent, Y..Z only when a row is created
(Requires owner approval, Status = New), AA..AC belong to humans.

Manual links: a person adds a row with Item ID (A) empty, the URL in Sources (U) and an optional
note in Title (D). The run analyses the link and fills in that same row.

Claude reads the tab with the connector, saves the raw `values` under data/, runs a command, and
passes every op in the output file to the connector's update_values tool as-is.
Nothing here touches the network.

    python -m scripts.sheets_rows inbox   data/sheet_rows.json   -> data/raw/manual_inbox.json
    python -m scripts.sheets_rows ideas   data/sheet_rows.json   -> data/sheets_ops.json
    python -m scripts.sheets_rows review  data/sheet_review.json -> stdout (counts for the brief)
    python -m scripts.sheets_rows setup                          -> stdout (header, validation, views)

data/sheet_rows.json = {"ids": <values of '<tab>'!A1:D>, "sources": <values of '<tab>'!U1:U>}
data/sheet_review.json = {"left": <values of '<tab>'!A2:F>, "right": <values of '<tab>'!Y2:AB>}
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from . import common
from .common import iso, parse_dt, read_json, utc_now, write_json
from .models import canonical_url

# ---------------------------------------------------------------- layout (single source of truth)
IDEAS_COLUMNS = [
    # create-only (identity)
    "Item ID", "Created in run", "Created at",
    # agent-written, refreshed on every update (D..X)
    "Title", "Category", "Priority", "Score",
    "Audience", "Timeliness", "Educational", "Conversion", "Engagement", "Ease",
    "Summary (EN)", "Summary (VI)", "Legal status", "Effective date", "Who is affected",
    "Client impact", "Key quote", "Sources", "Verification status", "Suggested format / platforms",
    "Analysis",
    # written once on create (Y..Z), then human-owned
    "Requires owner approval", "Status",
    # human-only (AA..AC)
    "Approved by", "Approved at", "Planned publish date",
]

STATUS_OPTIONS = ["New", "Later", "Rejected", "Approved"]
APPROVED_BY_OPTIONS = ["Vi", "Admin"]
PLATFORM_OPTIONS = ["FB Personal (VI)", "FB Page (VI)", "FB Group (VI)", "Instagram (EN)",
                    "Threads (VI)", "TikTok (EN)", "TikTok (VI)", "YouTube Shorts (EN)"]

MAX_CELL = 45_000          # Google Sheets hard limit is 50,000 characters per cell
DEFAULT_TAB = "Content AI Agent"


def col_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    s, n = "", index + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def col_index(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n - 1


IDX = {name: i for i, name in enumerate(IDEAS_COLUMNS)}
FIRST_UPDATE_COL = col_letter(IDX["Title"])                       # D
LAST_AGENT_COL = col_letter(IDX["Analysis"])                       # X
LAST_CREATE_COL = col_letter(IDX["Status"])                        # Z
FIRST_HUMAN_COL = col_letter(IDX["Approved by"])                   # AA
LAST_COL = col_letter(len(IDEAS_COLUMNS) - 1)                      # AC


def tab() -> str:
    return (common.load_settings().get("sheets") or {}).get("tab") or DEFAULT_TAB


def a1(rng: str, tab_name: str | None = None) -> str:
    t = (tab_name or tab()).replace("'", "''")
    return f"'{t}'!{rng}"


# ---------------------------------------------------------------- cell helpers
# The connector's update_values parses input like typing in the UI (no RAW mode): "=..." becomes a
# formula, "2026-12-10" a date, "1234e5" a number. Such text is sent with a leading apostrophe,
# which Sheets stores as a text marker (not shown, not returned by get_values).
_PARSED_RE = re.compile(
    r"^\s*([-+=@]|[-+]?(\d[\d,]*\.?\d*|\.\d+)([eE][-+]?\d+)?%?\s*$|\d{1,4}[-/.]\d{1,2}([-/.]\d{1,4})?"
    r"|(true|false)\s*$|\$)", re.I)


def cell(value):
    """Cell value that Sheets stores exactly as given: no formulas, no silent number/date conversion."""
    if value is None:
        return ""
    if isinstance(value, bool) or isinstance(value, (int, float)):
        return value
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value if v not in (None, ""))
    if isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False)
    s = str(value).strip()
    if len(s) > MAX_CELL:
        s = s[: MAX_CELL - 20] + " …[truncated]"
    if _PARSED_RE.match(s) or s.startswith("'"):
        s = "'" + s
    return s


def _load_values(path: Path | str | None) -> list[list]:
    """Accept the connector's raw answer: a 2-D list, or an object with a `values` key."""
    if path is None:
        return []
    data = read_json(Path(path), []) or []
    if isinstance(data, dict):
        data = data.get("values") or []
    return [row if isinstance(row, list) else [row] for row in data]


def _truthy(v) -> bool:
    return v is True or str(v).strip().upper() in ("TRUE", "YES", "1", "X", "✓")


def _load_values(path: Path | str | None) -> list[list]:
    """Accept the connector's raw answer: a 2-D list, or an object with a `values` key."""
    if path is None:
        return []
    return _as_rows(read_json(Path(path), []) or [])


def _as_rows(data) -> list[list]:
    if isinstance(data, dict):
        data = data.get("values") or []
    return [row if isinstance(row, list) else [row] for row in data or []]


def _load_sheet_rows(path: Path | str | None) -> tuple[list[list], list[list]]:
    """{"ids": A1:D values, "sources": U1:U values} (a bare list is treated as `ids`)."""
    if path is None:
        return [], []
    data = read_json(Path(path), {}) or {}
    if isinstance(data, list):
        return _as_rows(data), []
    return _as_rows(data.get("ids")), _as_rows(data.get("sources"))


def _truthy(v) -> bool:
    return v is True or str(v).strip().upper() in ("TRUE", "YES", "1", "X", "✓")


def _get(rows: list[list], i: int, j: int = 0) -> str:
    return str(rows[i][j]).strip() if i < len(rows) and j < len(rows[i]) else ""


# ---------------------------------------------------------------- ideas
def _plain(v) -> str:
    """Text for inside a longer cell (the whole cell is protected by cell() afterwards)."""
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v if x not in (None, ""))
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def analysis_text(a: dict) -> str:
    lines = []
    for section in ("immigration", "job_market"):
        block = a.get(section) or {}
        if block:
            lines.append(f"## {section.replace('_', ' ').title()}")
            for k, v in block.items():
                if v not in (None, "", []):
                    lines.append(f"- {k.replace('_', ' ')}: {_plain(v)}")
    claims = a.get("claims") or []
    if claims:
        lines.append("## Claims")
        for c in claims:
            lines.append(f"- {c.get('statement', '')} — \"{c.get('quote', '')}\" — {c.get('source_url', '')}")
    rat = a.get("score_rationale") or {}
    if rat:
        lines.append("## Scoring rationale")
        lines += [f"- {k}: {v}" for k, v in rat.items()]
    ver = a.get("verification") or {}
    lines.append("## Verification")
    lines.append(f"- status: {ver.get('status', 'Needs verification')}; rounds: {ver.get('rounds', 0)}")
    for issue in ver.get("issues") or []:
        lines.append(f"- issue: {issue}")
    for qc in a.get("quote_checks") or []:
        lines.append(f"- quote check: {_plain(qc)}")
    return "\n".join(lines)


def idea_agent_values(a: dict) -> list:
    """Columns D..X for one scored analysis."""
    item = a.get("item") or {}
    imm = a.get("immigration") or {}
    jm = a.get("job_market") or {}
    scores = a.get("scores") or {}
    kq = a.get("key_quote") or {}
    quote = kq.get("text", "") if isinstance(kq, dict) else kq
    if quote and isinstance(kq, dict) and kq.get("url"):
        quote = f"\"{quote}\" — {kq['url']}"
    fmt = a.get("suggested_format") or ""
    plats = ", ".join(a.get("suggested_platforms") or [])
    vals = [
        a.get("title") or item.get("title"),
        a.get("category") or item.get("category"),
        a.get("priority"),
        a.get("total"),
        *[scores.get(c) for c in ("audience", "timeliness", "educational", "conversion", "engagement", "ease")],
        a.get("summary_en"),
        a.get("summary_vi"),
        imm.get("legal_status"),
        imm.get("effective_date"),
        imm.get("who_is_affected"),
        imm.get("client_impact") or jm.get("client_impact") or a.get("client_impact"),
        quote,
        "\n".join(a.get("sources") or [item.get("url") or ""]),
        (a.get("verification") or {}).get("status", "Needs verification"),
        f"{fmt} | {plats}" if fmt and plats else fmt or plats,
        analysis_text(a),
    ]
    return [cell(v) for v in vals]


def parse_inbox(ids: list[list], sources: list[list]) -> list[dict]:
    """Rows with Item ID empty and a URL in Sources: links a person wants analysed."""
    out = []
    for i in range(1, max(len(ids), len(sources))):
        if _get(ids, i, 0):
            continue
        url = _get(sources, i, 0).split()[0] if _get(sources, i, 0) else ""
        if url.lower().startswith(("http://", "https://")):
            out.append({"url": url, "note": _get(ids, i, 3), "inbox_row": i + 1})
    return out


def _free_inbox_row(item: dict, ids: list[list], sources: list[list]) -> int | None:
    """The row a manual link came from, if it still has no Item ID and the same URL."""
    r = (item.get("extra") or {}).get("inbox_row")
    if not r:
        return None
    i = int(r) - 1
    url = _get(sources, i, 0).split()[0] if _get(sources, i, 0) else ""
    same = bool(url) and canonical_url(url) == canonical_url(item.get("url") or "")
    return int(r) if i >= 1 and not _get(ids, i, 0) and same else None


def ideas_ops(scored: list[dict], ids: list[list], sources: list[list], run_id: str, now: str,
              dropped: list[dict] | None = None) -> dict:
    """Upsert every scored idea; fill rows of manual links (analysed or dropped) in place."""
    row_of = {}
    for i, row in enumerate(ids):
        iid = str(row[0]).strip() if i and row else ""
        if iid and iid not in row_of:
            row_of[iid] = i + 1
    next_row = max(len(ids), len(sources), 1) + 1
    ops, ids_update, ids_create, appended, seen, used = [], [], [], [], set(), set()
    for a in scored:
        iid = a.get("id")
        if not iid or iid in seen:
            continue
        seen.add(iid)
        vals = idea_agent_values(a)
        if iid in row_of:
            r = row_of[iid]
            ops.append({"range": a1(f"{FIRST_UPDATE_COL}{r}:{LAST_AGENT_COL}{r}"), "values": [vals], "ids": [iid]})
            ids_update.append(iid)
            continue
        item = a.get("item") or {}
        requires_owner = (a.get("category") or item.get("category")) == "Immigration"
        row = [cell(iid), cell(run_id), cell(now), *vals, requires_owner, "New"]
        r = _free_inbox_row(item, ids, sources)
        if r and r not in used:
            used.add(r)
            ops.append({"range": a1(f"A{r}:{LAST_CREATE_COL}{r}"), "values": [row], "ids": [iid]})
        else:
            appended.append((iid, row))
        ids_create.append(iid)
    if appended:
        end = next_row + len(appended) - 1
        ops.append({"range": a1(f"A{next_row}:{LAST_CREATE_COL}{end}"), "values": [r for _, r in appended],
                    "ids": [i for i, _ in appended]})
    n_dropped = 0
    for d in dropped or []:
        item, reason = d.get("item") or {}, d.get("reason") or "not relevant"
        r = _free_inbox_row(item, ids, sources)
        if not r or r in used or item.get("id") in row_of:
            continue
        used.add(r)
        n_dropped += 1
        ops.append({"range": a1(f"A{r}:D{r}"), "ids": [item["id"]],
                    "values": [[cell(item["id"]), cell(run_id), cell(now),
                                cell(f"[Not analysed – dropped by triage: {reason}] {item.get('title', '')}")]]})
    return {"tab": tab(), "ops": ops,
            "summary": {"update": len(ids_update), "create": len(ids_create), "dropped_links": n_dropped,
                        "first_new_row": next_row if appended else None}}


def dropped_manual(data_dir: Path) -> list[dict]:
    """Triage-dropped items that came from a manual link row."""
    items = {i["id"]: i for i in read_json(data_dir / "new_items.json", []) or []}
    out = []
    for e in (read_json(data_dir / "triage.json", {}) or {}).get("drop", []):
        iid, reason = (e.get("id"), e.get("reason")) if isinstance(e, dict) else (e, "")
        it = items.get(iid)
        if it and (it.get("extra") or {}).get("inbox_row"):
            out.append({"item": it, "reason": reason})
    return out


# ---------------------------------------------------------------- review counts
def review(left: list[list], right: list[list], today: date, owner_names: list[str],
           stale_days: int = 3) -> dict:
    """left = A2:F rows, right = Y2:AB rows (same row order)."""
    owners = {n.strip().lower() for n in owner_names if n}
    awaiting, stale, non_owner = 0, [], []
    for i, row in enumerate(left):
        row = list(row) + [""] * 6
        r = (list(right[i]) if i < len(right) else []) + [""] * 4
        iid, created, title, category = row[0], row[2], row[3], row[4]
        status, approved_by = str(r[1]).strip(), str(r[2]).strip()
        if not iid or not status:
            continue
        if status == "New":
            awaiting += 1
            dt = parse_dt(str(created)) if created else None
            if dt and (today - dt.date()).days > stale_days:
                stale.append({"id": iid, "title": title, "row": i + 2})
        if status == "Approved" and category == "Immigration" and approved_by.lower() not in owners:
            non_owner.append({"id": iid, "title": title, "approved_by": approved_by or "(empty)", "row": i + 2})
    return {"awaiting_review": awaiting, "stale_over_days": stale_days, "stale": stale,
            "immigration_approved_by_non_owner": non_owner}


# ---------------------------------------------------------------- setup spec
def setup_spec() -> dict:
    t = tab()
    c = {name: col_letter(i) for name, i in IDX.items()}
    return {
        "tab": t,
        "header": {"range": a1(f"A1:{LAST_COL}1"), "values": [IDEAS_COLUMNS]},
        "dropdowns": {a1(f"{c['Status']}2:{c['Status']}"): STATUS_OPTIONS,
                      a1(f"{c['Approved by']}2:{c['Approved by']}"): APPROVED_BY_OPTIONS},
        "checkboxes": [a1(f"{c['Requires owner approval']}2:{c['Requires owner approval']}")],
        "dates": [a1(f"{c['Approved at']}2:{c['Approved at']}"),
                  a1(f"{c['Planned publish date']}2:{c['Planned publish date']}")],
        "filter_views": [
            {"title": "Cần duyệt", "criteria": {c["Status"]: "equals New"},
             "sort": [f"{c['Requires owner approval']} desc", f"{c['Score']} desc"]},
            {"title": "Today", "criteria": {c["Created in run"]:
                                            'custom formula =LEFT($B2,10)=TEXT(TODAY(),"yyyy-mm-dd")'},
             "sort": [f"{c['Score']} desc"]},
        ],
        "status_colours": {"New": "light grey", "Later": "light yellow", "Rejected": "light red",
                           "Approved": "light green"},
        "freeze_rows": 1,
        "agent_columns": f"A:{LAST_AGENT_COL} (+ {c['Requires owner approval']}:{c['Status']} on create)",
        "human_columns": f"{FIRST_HUMAN_COL}:{LAST_COL}",
        "manual_links": "Item ID empty, URL in Sources (U), optional note in Title (D)",
    }


# ---------------------------------------------------------------- cli
def _run_id(dd: Path) -> str:
    return (read_json(dd / "run_status.json", {}) or {}).get("run_id") or "manual"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sheets_rows")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("ideas", "inbox"):
        p = sub.add_parser(name)
        p.add_argument("values", nargs="?", help='JSON {"ids": A1:D values, "sources": U1:U values}')
    r = sub.add_parser("review")
    r.add_argument("values", help='JSON {"left": A2:F values, "right": Y2:AB values}')
    sub.add_parser("setup")
    args = ap.parse_args(argv)
    dd = common.DATA_DIR
    now = utc_now()

    if args.cmd == "ideas":
        ids, sources = _load_sheet_rows(args.values)
        scored = read_json(dd / "scored.json", []) or []
        out = ideas_ops(scored, ids, sources, _run_id(dd), iso(now), dropped_manual(dd))
        write_json(dd / "sheets_ops.json", out)
        print(json.dumps({"file": "data/sheets_ops.json", **out["summary"], "ops": len(out["ops"])}))
    elif args.cmd == "inbox":
        rows = parse_inbox(*_load_sheet_rows(args.values))
        write_json(dd / "raw" / "manual_inbox.json", rows)
        print(json.dumps({"file": "data/raw/manual_inbox.json", "links": len(rows)}))
    elif args.cmd == "review":
        data = read_json(Path(args.values), {}) or {}
        cfg = common.load_settings().get("sheets") or {}
        owners = [cfg.get("owner_name", ""), *(cfg.get("owner_aliases") or [])]
        out = review(_as_rows(data.get("left")), _as_rows(data.get("right")),
                     now.astimezone(timezone.utc).date(), owners, int(cfg.get("stale_review_days", 3)))
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(setup_spec(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
