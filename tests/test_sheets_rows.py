"""Google Sheets row builder: fixed columns, idempotent upsert, human columns never touched."""
import json
from datetime import date, datetime, timezone

from scripts import sheets_rows as sr
from scripts.common import read_json, write_json


def analysis(iid, category="Immigration", total=80.0, **kw):
    a = {"id": iid, "category": category, "title": f"Title {iid}", "priority": "High", "total": total,
         "summary_en": "en", "summary_vi": "vi",
         "scores": {"audience": 8, "timeliness": 7, "educational": 6, "conversion": 5, "engagement": 4, "ease": 3},
         "immigration": {"legal_status": "in_force", "effective_date": "2027-01-01", "who_is_affected": "students",
                         "client_impact": "c"} if category == "Immigration" else None,
         "key_quote": {"text": "quote", "url": "https://www.gov.uk/x"}, "sources": ["https://www.gov.uk/x"],
         "claims": [{"statement": "s", "quote": "q", "source_url": "https://www.gov.uk/x"}],
         "suggested_format": "Reel", "suggested_platforms": ["TikTok (VI)", "FB Page (VI)"],
         "verification": {"status": "Verified", "rounds": 1, "issues": []}}
    a.update(kw)
    return a


def test_layout_constants_match_hook():
    hook = (sr.Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "guard_rules.py").read_text()
    assert sr.LAST_AGENT_COL == "X" and sr.LAST_CREATE_COL == "Z" and sr.LAST_COL == "AC"
    assert f"IDEAS_STATUS_COL = {sr.IDX['Status']}" in hook
    assert f"IDEAS_FIRST_GUARDED_COL = {sr.IDX['Requires owner approval']}" in hook
    assert f"IDEAS_LAST_COL = {len(sr.IDEAS_COLUMNS) - 1}" in hook
    assert 'IDEAS_TAB = "Ideas"' in hook


def test_col_letters():
    assert [sr.col_letter(i) for i in (0, 25, 26, 28)] == ["A", "Z", "AA", "AC"]
    assert sr.col_index("AC") == 28


def test_create_then_update_is_idempotent(env):
    scored = [analysis("a"), analysis("b", category="Job Market")]
    out = sr.ideas_ops(scored, [["Item ID"]], "2026-12-10", "2026-12-10T06:45:00Z")
    assert out["summary"] == {"update": 0, "create": 2, "first_new_row": 2}
    (op,) = out["ops"]
    assert op["range"] == "Ideas!A2:Z3"
    rows = op["values"]
    assert all(len(r) == 26 for r in rows)
    assert rows[0][0] == "a" and rows[0][24] is True and rows[0][25] == "New"
    assert rows[1][24] is False
    assert "Approved" not in json.dumps(out)

    existing = [["Item ID"], ["a"], ["b"]]
    out2 = sr.ideas_ops(scored, existing, "2026-12-11", "2026-12-11T06:45:00Z")
    assert out2["summary"]["create"] == 0
    assert [o["range"] for o in out2["ops"]] == ["Ideas!D2:X2", "Ideas!D3:X3"]
    assert all(len(o["values"][0]) == 21 for o in out2["ops"])


def test_new_rows_go_after_last_row_and_skip_duplicates(env):
    existing = [["Item ID"], ["x"], [], ["y"]]
    out = sr.ideas_ops([analysis("x"), analysis("n"), analysis("n")], existing, "r", "t")
    assert [o["range"] for o in out["ops"]] == ["Ideas!D2:X2", "Ideas!A5:Z5"]


def test_cells_are_safe_and_truncated():
    assert sr.cell("=IMPORTXML(1)") == " =IMPORTXML(1)"
    assert sr.cell("+44") == " +44"
    assert sr.cell(None) == "" and sr.cell(7) == 7 and sr.cell(True) is True
    assert len(sr.cell("x" * 60000)) <= sr.MAX_CELL
    a = analysis("a", title="@everyone")
    assert sr.idea_agent_values(a)[0] == " @everyone"


def test_agent_values_columns():
    vals = sr.idea_agent_values(analysis("a"))
    names = sr.IDEAS_COLUMNS[3:24]
    row = dict(zip(names, vals))
    assert row["Score"] == 80.0 and row["Ease"] == 3
    assert row["Effective date"] == "2027-01-01"
    assert row["Key quote"].startswith('"quote"')
    assert row["Suggested format / platforms"] == "Reel | TikTok (VI), FB Page (VI)"
    assert "## Claims" in row["Analysis"] and "Verified" in row["Analysis"]


def test_inbox_parse_and_mark(env):
    values = [sr.LINK_INBOX_COLUMNS,
              ["https://www.gov.uk/a", "note a", "Vi"],
              ["not a link", "x"],
              ["https://done.example/b", "", "Vi", "TRUE", "2026-12-09"],
              ["https://www.gov.uk/c"]]
    rows = sr.parse_inbox(values)
    assert rows == [{"url": "https://www.gov.uk/a", "note": "note a", "inbox_row": 2},
                    {"url": "https://www.gov.uk/c", "note": "", "inbox_row": 5}]
    write_json(env.data / "new_items.json", [{"id": "i1", "extra": {"inbox_row": 2}},
                                             {"id": "i2", "extra": {"inbox_row": 5}}])
    write_json(env.data / "triage.json", {"keep": [{"id": "i1"}], "drop": [{"id": "i2"}]})
    write_json(env.data / "ideas_written.json", {"written": ["i1"]})
    out = sr.inbox_mark_ops(values, "2026-12-10", env.data)
    assert [o["range"] for o in out["ops"]] == ["'Link Inbox'!D2:E2", "'Link Inbox'!D5:E5"]
    assert out["ops"][0]["values"] == [[True, "2026-12-10"]]


def test_inbox_unwritten_item_not_marked(env):
    write_json(env.data / "new_items.json", [{"id": "i1", "extra": {"inbox_row": 2}}])
    write_json(env.data / "triage.json", {"keep": [{"id": "i1"}], "drop": []})
    assert sr.inbox_mark_ops([], "r", env.data)["ops"] == []


def test_review_counts():
    left = [["a", "2026-12-01", "2026-12-01T06:45:00Z", "Old idea", "Job Market"],
            ["b", "2026-12-10", "2026-12-10T06:45:00Z", "Fresh", "Immigration"],
            ["c", "2026-12-01", "2026-12-01T06:45:00Z", "Approved imm", "Immigration"],
            ["d", "2026-12-01", "2026-12-01T06:45:00Z", "Owner ok", "Immigration"]]
    right = [[False, "New"], [True], [True, "Approved", "Admin"], [True, "Approved", "Vi"]]
    out = sr.review(left, right, date(2026, 12, 10), ["Vi Dao Nguyen Tuong", "Vi"])
    assert out["awaiting_review"] == 2
    assert [s["id"] for s in out["stale"]] == ["a"]
    assert out["immigration_approved_by_non_owner"] == [
        {"id": "c", "title": "Approved imm", "approved_by": "Admin", "row": 4}]


def test_agent_log_row(env):
    write_json(env.data / "run_status.json", {"run_id": "2026-12-10", "mode": "live",
                                              "started_at": "2026-12-10T06:45:00Z"})
    write_json(env.data / "run_report.json", {"counts": {"fetched": 39, "new": 17}, "failed_sources": ["ons"]})
    write_json(env.data / "scored.json", [analysis("a")])
    write_json(env.data / "ideas_written.json", {"written": ["a"]})
    (env.data / "brief.md").write_text("Brief text", encoding="utf-8")
    now = datetime(2026, 12, 10, 7, 0, tzinfo=timezone.utc)
    out = sr.agent_log_ops([["Run ID"], ["2026-12-09"]], env.data, now)
    (op,) = out["ops"]
    assert op["range"] == "'Agent Log'!A3:L3"
    row = op["values"][0]
    assert row[:8] == ["2026-12-10", "2026-12-10", "live", "Partial", 39, 17, 1, 1]
    assert row[8] == "ons" and row[10] == 900 and row[11] == "Brief text"
    again = sr.agent_log_ops([["Run ID"], ["2026-12-09"], ["2026-12-10"]], env.data, now)
    assert again["ops"][0]["range"] == "'Agent Log'!A3:L3"


def test_cli_ideas(env):
    write_json(env.data / "scored.json", [analysis("a")])
    write_json(env.data / "run_status.json", {"run_id": "2026-12-10"})
    write_json(env.data / "sheet_ids.json", {"range": "Ideas!A1:A1", "values": [["Item ID"]]})
    assert sr.main(["ideas", str(env.data / "sheet_ids.json")]) == 0
    ops = read_json(env.data / "sheets_ops.json")
    assert ops["value_input_option"] == "RAW" and ops["ops"][0]["values"][0][1] == "2026-12-10"


def test_setup_spec():
    spec = sr.setup_spec()
    assert spec["headers"]["Ideas"] == sr.IDEAS_COLUMNS
    assert "Approved" in spec["dropdowns"]["Ideas!Z2:Z"]
    assert any('="New"' in f for f in spec["formulas"].values())
