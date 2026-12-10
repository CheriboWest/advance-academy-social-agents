"""Build the exact Google Sheets writes for the review desk, so Claude only relays them.

The spreadsheet (see .claude/skills/sheets-sync/SKILL.md) has these agent-facing tabs:
  Ideas       one row per idea. Columns A..X are written by the agent, Y..Z only when the row is
              created (Requires owner approval, Status = New), AA..AC belong to humans.
  Agent Log   one row per run.
  Link Inbox  links pasted by humans; the agent only sets Processed / Processed in run.

Claude reads the sheet with the connector, saves the raw `values` arrays under data/, runs one of
the commands below, and passes every op in the output file to the connector's update_values tool
(value input option RAW). Nothing here touches the network.

    python -m scripts.sheets_rows ideas       data/sheet_ids.json      -> data/sheets_ops.json
    python -m scripts.sheets_rows inbox       data/sheet_inbox.json    -> data/raw/manual_inbox.json
    python -m scripts.sheets_rows inbox-mark  data/sheet_inbox.json    -> data/sheets_inbox_ops.json
    python -m scripts.sheets_rows review      data/sheet_review.json   -> stdout (counts for the brief)
    python -m scripts.sheets_rows agent-log   data/sheet_log_ids.json  -> data/sheets_log_ops.json
    python -m scripts.sheets_rows setup                                -> stdout (headers, formulas)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from . import common
from .common import iso, parse_dt, read_json, utc_now, write_json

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
AGENT_LOG_COLUMNS = ["Run ID", "Run date", "Mode", "Status", "Items fetched", "Items new",
                     "Items analysed", "Items written", "Failed sources", "Errors", "Duration (s)", "Brief"]
LINK_INBOX_COLUMNS = ["Link", "Note", "Added by", "Processed", "Processed in run"]

STATUS_OPTIONS = ["New", "Later", "Rejected", "Approved"]
APPROVED_BY_OPTIONS = ["Vi", "Admin"]
PLATFORM_OPTIONS = ["FB Personal (VI)", "FB Page (VI)", "FB Group (VI)", "Instagram (EN)",
                    "Threads (VI)", "TikTok (EN)", "TikTok (VI)", "YouTube Shorts (EN)"]

MAX_CELL = 45_000          # Google Sheets hard limit is 50,000 characters per cell
BRIEF_CELL = 5_000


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


def tabs() -> dict:
    cfg = (common.load_settings().get("sheets") or {}).get("tabs") or {}
    return {"ideas": cfg.get("ideas", "Ideas"), "agent_log": cfg.get("agent_log", "Agent Log"),
            "link_inbox": cfg.get("link_inbox", "Link Inbox"), "review": cfg.get("review", "Cần duyệt"),
            "today": cfg.get("today", "Today")}


def a1(tab: str, rng: str) -> str:
    return f"'{tab}'!{rng}" if not tab.replace("_", "").isalnum() else f"{tab}!{rng}"


# ---------------------------------------------------------------- cell helpers
def cell(value):
    """Plain cell value. Text never starts with = + @ (no formula injection from scraped titles)."""
    if value is None:
        return ""
    if isinstance(value, bool) or isinstance(value, (int, float)):
        return value
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value if v not in (None, ""))
    if isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False)
    s = str(value).strip()
    if s[:1] in ("=", "+", "@"):
        s = " " + s
    if len(s) > MAX_CELL:
        s = s[: MAX_CELL - 20] + " …[truncated]"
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


# ---------------------------------------------------------------- ideas
def analysis_text(a: dict) -> str:
    lines = []
    for section in ("immigration", "job_market"):
        block = a.get(section) or {}
        if block:
            lines.append(f"## {section.replace('_', ' ').title()}")
            for k, v in block.items():
                if v not in (None, "", []):
                    lines.append(f"- {k.replace('_', ' ')}: {cell(v)}")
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
        lines.append(f"- quote check: {cell(qc)}")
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


def ideas_ops(scored: list[dict], existing: list[list], run_id: str, now: str) -> dict:
    """existing = values of Ideas!A:A (header included). Returns update + create ops."""
    t = tabs()["ideas"]
    row_of = {}
    for i, row in enumerate(existing):
        if i == 0 or not row:
            continue
        iid = str(row[0]).strip()
        if iid and iid not in row_of:
            row_of[iid] = i + 1
    next_row = max(len(existing), 1) + 1
    updates, create_rows, ids_update, ids_create, seen = [], [], [], [], set()
    for a in scored:
        iid = a.get("id")
        if not iid or iid in seen:
            continue
        seen.add(iid)
        vals = idea_agent_values(a)
        if iid in row_of:
            r = row_of[iid]
            updates.append({"range": a1(t, f"{FIRST_UPDATE_COL}{r}:{LAST_AGENT_COL}{r}"),
                            "values": [vals], "ids": [iid]})
            ids_update.append(iid)
        else:
            requires_owner = (a.get("category") or (a.get("item") or {}).get("category")) == "Immigration"
            create_rows.append([iid, run_id, now, *vals, requires_owner, "New"])
            ids_create.append(iid)
    ops = list(updates)
    if create_rows:
        end = next_row + len(create_rows) - 1
        ops.append({"range": a1(t, f"A{next_row}:{LAST_CREATE_COL}{end}"), "values": create_rows,
                    "ids": ids_create})
    return {"tab": t, "value_input_option": "RAW", "ops": ops,
            "summary": {"update": len(ids_update), "create": len(ids_create),
                        "first_new_row": next_row if create_rows else None}}


# ---------------------------------------------------------------- link inbox
def parse_inbox(values: list[list]) -> list[dict]:
    """values = Link Inbox!A:E including header. Unprocessed rows with a link."""
    out = []
    for i, row in enumerate(values):
        if i == 0:
            continue
        row = list(row) + [""] * (len(LINK_INBOX_COLUMNS) - len(row))
        url = str(row[0]).strip()
        if not url.lower().startswith(("http://", "https://")) or _truthy(row[3]):
            continue
        out.append({"url": url, "note": str(row[1]).strip(), "inbox_row": i + 1})
    return out


def inbox_mark_ops(values: list[list], run_id: str, data_dir: Path) -> dict:
    """Processed = TRUE for inbox rows whose item was dropped by triage or written to Ideas."""
    t = tabs()["link_inbox"]
    done = set()
    triage = read_json(data_dir / "triage.json", {}) or {}
    for e in triage.get("drop", []):
        done.add(e["id"] if isinstance(e, dict) else e)
    done |= set((read_json(data_dir / "ideas_written.json", {}) or {}).get("written", []))
    rows = set()
    for it in read_json(data_dir / "new_items.json", []) or []:
        r = (it.get("extra") or {}).get("inbox_row")
        if r and it.get("id") in done:
            rows.add(int(r))
    d, e = col_letter(3), col_letter(4)
    ops = [{"range": a1(t, f"{d}{r}:{e}{r}"), "values": [[True, run_id]]} for r in sorted(rows)]
    return {"tab": t, "value_input_option": "RAW", "ops": ops, "summary": {"rows": sorted(rows)}}


# ---------------------------------------------------------------- review counts
def review(left: list[list], right: list[list], today: date, owner_names: list[str],
           stale_days: int = 3) -> dict:
    """left = Ideas!A2:F rows, right = Ideas!Y2:AB rows (same row order)."""
    owners = {n.strip().lower() for n in owner_names if n}
    awaiting, stale, non_owner = 0, [], []
    for i, row in enumerate(left):
        row = list(row) + [""] * 6
        r = list(right[i]) if i < len(right) else []
        r += [""] * 4
        iid, created, title, category = row[0], row[2], row[3], row[4]
        status, approved_by = str(r[1]).strip(), str(r[2]).strip()
        if not iid:
            continue
        if status in ("", "New"):
            awaiting += 1
            dt = parse_dt(str(created)) if created else None
            if dt and (today - dt.date()).days > stale_days:
                stale.append({"id": iid, "title": title, "row": i + 2})
        if status == "Approved" and category == "Immigration" and approved_by.lower() not in owners:
            non_owner.append({"id": iid, "title": title, "approved_by": approved_by or "(empty)", "row": i + 2})
    return {"awaiting_review": awaiting, "stale_over_days": stale_days, "stale": stale,
            "immigration_approved_by_non_owner": non_owner}


# ---------------------------------------------------------------- agent log
def agent_log_ops(existing: list[list], data_dir: Path, now: datetime) -> dict:
    t = tabs()["agent_log"]
    status = read_json(data_dir / "run_status.json", {}) or {}
    report = read_json(data_dir / "run_report.json", {}) or {}
    scored = read_json(data_dir / "scored.json", []) or []
    written = (read_json(data_dir / "ideas_written.json", {}) or {}).get("written", [])
    counts = report.get("counts") or {}
    failed = report.get("failed_sources") or []
    failed_ids = [f.get("source", f.get("id")) if isinstance(f, dict) else f for f in failed]
    errors = list(status.get("notes") or []) + list(status.get("warnings") or [])
    if status.get("failed"):
        run_state = "Failed"
    elif failed_ids or len(written) < len(scored):
        run_state = "Partial"
    else:
        run_state = "Success"
    started = parse_dt(status.get("started_at", "")) if status.get("started_at") else None
    duration = round((now - started).total_seconds()) if started else ""
    brief_path = data_dir / "brief.md"
    brief = brief_path.read_text(encoding="utf-8") if brief_path.exists() else ""
    if len(brief) > BRIEF_CELL:
        brief = brief[: BRIEF_CELL - 20] + " …[truncated]"
    run_id = status.get("run_id", "")
    row = [cell(v) for v in [run_id, iso(now)[:10], status.get("mode", ""), run_state,
                             counts.get("fetched"), counts.get("new"), len(scored), len(written),
                             ", ".join(str(x) for x in failed_ids), "\n".join(errors), duration, brief]]
    r = None
    for i, existing_row in enumerate(existing):
        if i and existing_row and str(existing_row[0]).strip() == run_id:
            r = i + 1
            break
    if r is None:
        r = max(len(existing), 1) + 1
    last = col_letter(len(AGENT_LOG_COLUMNS) - 1)
    return {"tab": t, "value_input_option": "RAW",
            "ops": [{"range": a1(t, f"A{r}:{last}{r}"), "values": [row]}],
            "summary": {"row": r, "status": run_state}}


# ---------------------------------------------------------------- setup spec
def setup_spec() -> dict:
    t = tabs()
    ideas = t["ideas"]
    view_cols = ["Item ID", "Created in run", "Created at", "Title", "Category", "Priority", "Score",
                 "Summary (VI)", "Effective date", "Sources", "Verification status",
                 "Requires owner approval", "Status"]
    refs = []
    for name in view_cols:
        c = col_letter(IDX[name])
        refs.append(f"{ideas}!{c}2:{c}")
    arr = "{" + ", ".join(refs) + "}"
    status_c, req_c = col_letter(IDX["Status"]), col_letter(IDX["Requires owner approval"])
    score_pos, req_pos = view_cols.index("Score") + 1, view_cols.index("Requires owner approval") + 1
    return {
        "headers": {
            ideas: IDEAS_COLUMNS, t["agent_log"]: AGENT_LOG_COLUMNS, t["link_inbox"]: LINK_INBOX_COLUMNS,
            t["review"]: view_cols, t["today"]: view_cols,
        },
        "formulas": {
            a1(t["review"], "A2"): f'=IFERROR(SORT(FILTER({arr}, {ideas}!{status_c}2:{status_c}="New", '
                                 f'{ideas}!A2:A<>""), {req_pos}, FALSE, {score_pos}, FALSE), "")',
            a1(t["today"], "A2"): f'=IFERROR(SORT(FILTER({arr}, LEFT({ideas}!B2:B, 10)=TEXT(TODAY(), '
                                f'"yyyy-mm-dd")), {score_pos}, FALSE), "")',
        },
        "dropdowns": {
            f"{ideas}!{status_c}2:{status_c}": STATUS_OPTIONS,
            f"{ideas}!{col_letter(IDX['Approved by'])}2:{col_letter(IDX['Approved by'])}": APPROVED_BY_OPTIONS,
        },
        "checkboxes": [f"{ideas}!{req_c}2:{req_c}", f"{t['link_inbox']}!D2:D"],
        "dates": [f"{ideas}!{col_letter(IDX['Approved at'])}2:{col_letter(IDX['Approved at'])}",
                  f"{ideas}!{LAST_COL}2:{LAST_COL}"],
        "human_columns": f"{ideas}!{FIRST_HUMAN_COL}:{LAST_COL} (+ {req_c}:{status_c} after creation)",
        "agent_columns": f"{ideas}!A:{LAST_AGENT_COL}",
        "status_colours": {"New": "light grey", "Later": "light yellow", "Rejected": "light red",
                           "Approved": "light green"},
        "freeze_rows": 1,
        "note": "Formulas use ',' separators; if the spreadsheet locale needs ';', swap them.",
    }


# ---------------------------------------------------------------- cli
def _run_id(dd: Path) -> str:
    return (read_json(dd / "run_status.json", {}) or {}).get("run_id") or "manual"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sheets_rows")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("ideas", "inbox", "inbox-mark", "agent-log"):
        p = sub.add_parser(name)
        p.add_argument("values", nargs="?", help="JSON file with the connector's values for the tab")
    r = sub.add_parser("review")
    r.add_argument("values", help='JSON file {"left": Ideas!A2:F values, "right": Ideas!Y2:AB values}')
    sub.add_parser("setup")
    args = ap.parse_args(argv)
    dd = common.DATA_DIR
    now = utc_now()

    if args.cmd == "ideas":
        scored = read_json(dd / "scored.json", []) or []
        out = ideas_ops(scored, _load_values(args.values), _run_id(dd), iso(now))
        write_json(dd / "sheets_ops.json", out)
        print(json.dumps({"file": "data/sheets_ops.json", **out["summary"], "ops": len(out["ops"])}))
    elif args.cmd == "inbox":
        rows = parse_inbox(_load_values(args.values))
        write_json(dd / "raw" / "manual_inbox.json", rows)
        print(json.dumps({"file": "data/raw/manual_inbox.json", "links": len(rows)}))
    elif args.cmd == "inbox-mark":
        out = inbox_mark_ops(_load_values(args.values), _run_id(dd), dd)
        write_json(dd / "sheets_inbox_ops.json", out)
        print(json.dumps({"file": "data/sheets_inbox_ops.json", **out["summary"]}))
    elif args.cmd == "agent-log":
        out = agent_log_ops(_load_values(args.values), dd, now)
        write_json(dd / "sheets_log_ops.json", out)
        print(json.dumps({"file": "data/sheets_log_ops.json", **out["summary"]}))
    elif args.cmd == "review":
        data = read_json(Path(args.values), {}) or {}
        sheets_cfg = common.load_settings().get("sheets") or {}
        owners = [sheets_cfg.get("owner_name", ""), *(sheets_cfg.get("owner_aliases") or [])]
        out = review(data.get("left") or [], data.get("right") or [],
                     now.astimezone(timezone.utc).date(), owners,
                     int(sheets_cfg.get("stale_review_days", 3)))
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(setup_spec(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
