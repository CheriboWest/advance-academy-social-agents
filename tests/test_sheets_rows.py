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


def test_col_letters():
    assert [sr.col_letter(i) for i in (0, 25, 26, 28)] == ["A", "Z", "AA", "AC"]
    assert sr.col_index("AC") == 28


T = "'Content AI Agent'!"


def test_create_then_update_is_idempotent(env):
    scored = [analysis("a"), analysis("b", category="Job Market")]
    out = sr.ideas_ops(scored, [["Item ID"]], [], "2026-12-10", "2026-12-10T06:45:00Z")
    assert out["summary"]["create"] == 2 and out["summary"]["first_new_row"] == 2
    (op,) = out["ops"]
    assert op["range"] == T + "A2:Z3"
    rows = op["values"]
    assert all(len(r) == 26 for r in rows)
    assert rows[0][0] == "a" and rows[0][1] == "'2026-12-10" and rows[0][24] is True and rows[0][25] == "New"
    assert rows[1][24] is False
    assert "Approved" not in json.dumps(out)

    ids = [["Item ID"], ["a"], ["b"]]
    out2 = sr.ideas_ops(scored, ids, [], "2026-12-11", "2026-12-11T06:45:00Z")
    assert out2["summary"]["create"] == 0
    assert [o["range"] for o in out2["ops"]] == [T + "D2:X2", T + "D3:X3"]
    assert all(len(o["values"][0]) == 21 for o in out2["ops"])


def test_new_rows_go_after_last_row_and_skip_duplicates(env):
    ids = [["Item ID"], ["x"], [], ["y"]]
    out = sr.ideas_ops([analysis("x"), analysis("n"), analysis("n")], ids, [], "r", "t")
    assert [o["range"] for o in out["ops"]] == [T + "D2:X2", T + "A5:Z5"]


def test_append_goes_after_trailing_manual_links(env):
    ids = [["Item ID"], ["x"]]
    sources = [["Sources"], ["u"], [], ["https://www.gov.uk/z"]]
    out = sr.ideas_ops([analysis("n")], ids, sources, "r", "t")
    assert out["ops"][0]["range"] == T + "A5:Z5", "row 4 holds a pasted link and must not be overwritten"


def test_manual_link_rows(env):
    ids = [["Item ID", "Created in run", "Created at", "Title"], ["x"], ["", "", "", "check this"], [],
           ["", "", "", "salary data"]]
    sources = [["Sources"], ["https://a"], ["https://www.gov.uk/a"], ["not a link"], ["https://gradcracker.com/b  extra"]]
    rows = sr.parse_inbox(ids, sources)
    assert rows == [{"url": "https://www.gov.uk/a", "note": "check this", "inbox_row": 3},
                    {"url": "https://gradcracker.com/b", "note": "salary data", "inbox_row": 5}]
    analysed = analysis("m1", item={"id": "m1", "url": "https://WWW.gov.uk/a/", "extra": {"inbox_row": 3}})
    dropped = [{"item": {"id": "m2", "url": "https://gradcracker.com/b", "title": "Page", "extra": {"inbox_row": 5}},
                "reason": "off-topic"}]
    out = sr.ideas_ops([analysis("n"), analysed], ids, sources, "r", "t", dropped)
    by_range = {o["range"]: o for o in out["ops"]}
    assert by_range[T + "A3:Z3"]["values"][0][0] == "m1"
    assert by_range[T + "A5:D5"]["values"][0][3].startswith("[Not analysed – dropped by triage: off-topic]")
    assert by_range[T + "A6:Z6"]["ids"] == ["n"]
    assert out["summary"]["dropped_links"] == 1


def test_manual_row_taken_meanwhile_falls_back_to_append(env):
    ids = [["Item ID"], ["someone-else"]]
    sources = [["Sources"], ["https://www.gov.uk/a"]]
    a = analysis("m1", item={"id": "m1", "url": "https://www.gov.uk/a", "extra": {"inbox_row": 2}})
    assert sr.ideas_ops([a], ids, sources, "r", "t")["ops"][0]["range"] == T + "A3:Z3"


def test_dropped_manual_from_triage(env):
    write_json(env.data / "new_items.json", [{"id": "i1", "extra": {"inbox_row": 2}}, {"id": "i2", "extra": {}}])
    write_json(env.data / "triage.json", {"keep": [], "drop": [{"id": "i1", "reason": "r1"}, {"id": "i2", "reason": "r2"}]})
    assert [d["item"]["id"] for d in sr.dropped_manual(env.data)] == ["i1"]


def test_cells_are_safe_and_truncated():
    assert sr.cell("=IMPORTXML(1)") == "'=IMPORTXML(1)"
    assert sr.cell("+44") == "'+44"
    assert sr.cell("1234567890123456") == "'1234567890123456"
    assert sr.cell("12e45abc") == "12e45abc" and sr.cell("123e45") == "'123e45"
    assert sr.cell("2026-12-10") == "'2026-12-10" and sr.cell("TRUE") == "'TRUE"
    assert sr.cell("Graduate route 2027") == "Graduate route 2027"
    assert sr.cell(None) == "" and sr.cell(7) == 7 and sr.cell(True) is True
    assert len(sr.cell("x" * 60000)) <= sr.MAX_CELL
    a = analysis("a", title="@everyone")
    assert sr.idea_agent_values(a)[0] == "'@everyone"


def test_agent_values_columns():
    vals = sr.idea_agent_values(analysis("a"))
    names = sr.IDEAS_COLUMNS[3:24]
    row = dict(zip(names, vals))
    assert row["Score"] == 80.0 and row["Ease"] == 3
    assert row["Effective date"] == "'2027-01-01"
    assert row["Key quote"].startswith('"quote"')
    assert row["Suggested format / platforms"] == "Reel | TikTok (VI), FB Page (VI)"
    assert "## Claims" in row["Analysis"] and "Verified" in row["Analysis"]
    assert "effective date: 2027-01-01" in row["Analysis"]


def test_review_counts():
    left = [["a", "2026-12-01", "2026-12-01T06:45:00Z", "Old idea", "Job Market"],
            ["b", "2026-12-10", "2026-12-10T06:45:00Z", "Fresh", "Immigration"],
            ["c", "2026-12-01", "2026-12-01T06:45:00Z", "Approved imm", "Immigration"],
            ["d", "2026-12-01", "2026-12-01T06:45:00Z", "Owner ok", "Immigration"]]
    right = [[False, "New"], [True, "New"], [True, "Approved", "Admin"], [True, "Approved", "Vi"]]
    left.append(["m", "r", "2026-12-01T06:45:00Z", "[Not analysed – dropped]"])
    out = sr.review(left, right, date(2026, 12, 10), ["Vi Dao Nguyen Tuong", "Vi"])
    assert out["awaiting_review"] == 2
    assert [s["id"] for s in out["stale"]] == ["a"]
    assert out["immigration_approved_by_non_owner"] == [
        {"id": "c", "title": "Approved imm", "approved_by": "Admin", "row": 4}]


def test_cli_ideas(env):
    write_json(env.data / "scored.json", [analysis("a")])
    write_json(env.data / "run_status.json", {"run_id": "2026-12-10"})
    write_json(env.data / "sheet_rows.json", {"ids": {"range": "x", "values": [["Item ID"]]}, "sources": {}})
    assert sr.main(["ideas", str(env.data / "sheet_rows.json")]) == 0
    ops = read_json(env.data / "sheets_ops.json")
    assert ops["ops"][0]["values"][0][1] == "'2026-12-10"


def test_setup_spec():
    spec = sr.setup_spec()
    assert spec["header"]["range"] == T + "A1:AC1" and spec["header"]["values"][0] == sr.IDEAS_COLUMNS
    assert "Approved" in spec["dropdowns"][T + "Z2:Z"]
    assert [v["title"] for v in spec["filter_views"]] == ["Cần duyệt", "Today"]
