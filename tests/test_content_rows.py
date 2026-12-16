"""Phase 2: approved ideas, package checks, calendar rows (append-only), due-soon list."""
from datetime import date

from scripts import content_rows as cr
from scripts import sheets_rows as sr
from scripts.common import load_settings, read_json, write_json

T = "'Content Calendar'!"
VOICE = load_settings()["voice"]
DISC = VOICE["disclaimer_vi"]
CFG = {"lead_days": 2, "posts_per_platform_per_day": 1, "duplicate_threshold": 0.5,
       "posting_weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}
OWNERS = {"vi dao nguyen tuong", "vi"}


def idea_row(iid, status="Approved", category="Immigration", approved_by="Vi", platforms="Reel | TikTok (VI), FB Page (VI)",
             planned="", score=80, verification="Verified", legal="in_force"):
    row = [""] * len(sr.IDEAS_COLUMNS)
    vals = {"Item ID": iid, "Title": f"Title {iid}", "Category": category, "Score": score,
            "Sources": "https://www.gov.uk/x\nhttps://www.gov.uk/y", "Verification status": verification,
            "Suggested format / platforms": platforms, "Status": status, "Approved by": approved_by,
            "Planned publish date": planned, "Legal status": legal,
            "Requires owner approval": "TRUE" if category == "Immigration" else "FALSE"}
    for k, v in vals.items():
        row[sr.IDX[k]] = v
    return row


HEADER = [sr.IDEAS_COLUMNS]
CAL_HEADER = [cr.CALENDAR_COLUMNS]


def test_layout_constants_match_hook():
    hook = (sr.Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "guard_rules.py").read_text()
    assert cr.CAL_LAST_AGENT_COL == "M" and cr.CAL_STATUS_COL == "N" and cr.CAL_LAST_COL == "Q"
    assert f"CAL_STATUS_COL = {cr.CAL_IDX['Status']}" in hook
    assert f"CAL_LAST_COL = {len(cr.CALENDAR_COLUMNS) - 1}" in hook
    assert 'CAL_AGENT_STATUSES = ("Drafting", "Ready for review")' in hook


def test_approved_filters_owner_rule_done_and_cap():
    rows = HEADER + [
        idea_row("a"),                                        # immigration, approved by owner
        idea_row("b", approved_by="Admin"),                   # immigration, non-owner -> skipped
        idea_row("c", category="Job Market", approved_by="Admin", score=90),
        idea_row("d", status="New"),                          # not approved
        idea_row("e", planned="20/12/2026", score=10),        # earliest planned date first
        idea_row("f"),                                        # already in calendar
    ]
    cal = CAL_HEADER + [["f:tiktok-vi", "f"]]
    out = cr.approved_ideas(rows, cal, 2, ["FB Page (VI)"], OWNERS)
    assert [i["id"] for i in out["ideas"]] == ["e", "c"]
    assert out["deferred"] == ["a"]
    assert [s["id"] for s in out["skipped"]] == ["b"]
    e = out["ideas"][0]
    assert e["planned_publish_date"] == "2026-12-20"
    assert e["platforms"] == ["FB Page (VI)", "TikTok (VI)"]
    assert e["sources"] == ["https://www.gov.uk/x", "https://www.gov.uk/y"]


def test_platforms_default_when_none_named():
    assert cr.platforms_of("45s explainer", ["Instagram (EN)", "Nope"]) == ["Instagram (EN)"]


def approved_idea(**kw):
    out = cr.approved_ideas(HEADER + [idea_row("a", **kw)], CAL_HEADER, 5, [], OWNERS)
    return out["ideas"][0]


def good_package():
    return {"idea_id": "a", "title": "Graduate route: what changes",
            "sources": ["https://www.gov.uk/x"],
            "pieces": [
                {"platform": "TikTok (VI)", "language": "VI", "format": "Reel",
                 "script": "HOOK: ...\nBEATS: ...\nCTA: ...",
                 "caption": f"Quy định mới cho Graduate route. {DISC} Nguồn: https://www.gov.uk/x",
                 "hashtags": ["#duhocanh", "#graduatevisa"]},
                {"platform": "FB Page (VI)", "language": "VI", "format": "Post",
                 "caption": f"Bài viết chi tiết... {DISC}", "hashtags": ["#AdvanceAcademy"]},
            ]}


def test_check_package_ok():
    out = cr.check_package(good_package(), approved_idea(), VOICE)
    assert out["ok"], out["errors"]
    assert out["warnings"] == []


def test_check_package_errors():
    pkg = good_package()
    pkg["pieces"][0]["caption"] = "Xem https://vnexpress.net/abc"          # foreign link + no disclaimer
    pkg["pieces"][0]["script"] = ""                                        # Reel without script
    pkg["pieces"][1]["language"] = "EN"
    pkg["pieces"].append({"platform": "Threads (VI)", "language": "VI", "format": "Post", "caption": "x" * 600})
    pkg["sources"].append("https://blog.example.com")
    errors = " | ".join(cr.check_package(pkg, approved_idea(), VOICE)["errors"])
    for needle in ("links not in the idea's sources", "disclaimer", "needs a script", "language must be VI",
                   "was not requested", "not one of the idea's sources"):
        assert needle in errors, needle


def test_check_package_proposed_and_unverified():
    idea = approved_idea(legal="proposed", verification="Needs verification")
    out = cr.check_package(good_package(), idea, VOICE)
    assert any("only proposed" in e for e in out["errors"])
    assert out["warnings"]
    pkg = good_package()
    for p in pkg["pieces"]:
        p["caption"] += " Đây mới là đề xuất."
    assert cr.check_package(pkg, idea, VOICE)["ok"]


def test_calendar_ops_append_once_with_dates_and_status(env):
    write_json(env.data / "run_status.json", {"run_id": "2026-12-16"})
    approved = cr.approved_ideas(HEADER + [idea_row("a"), idea_row("b", category="Job Market", planned="2027-01-05",
                                                                    platforms="Post | FB Page (VI)")],
                                 CAL_HEADER, 5, [], OWNERS)
    pkg_b = {"idea_id": "b", "title": "Jobs", "sources": ["https://www.gov.uk/x"],
             "pieces": [{"platform": "FB Page (VI)", "language": "VI", "format": "Post", "caption": "Việc làm",
                         "hashtags": []}]}
    checks = {"a": {"ok": True, "errors": [], "warnings": []},
              "b": {"ok": False, "errors": ["caption too long"], "warnings": []}}
    existing = CAL_HEADER + [["z:fb-page-vi", "z", "r", "Old", "FB Page (VI)", "VI", "Post", "old text", "", "", "OK",
                              "", "2026-12-18"]]
    out = cr.calendar_ops(approved, {"a": good_package(), "b": pkg_b}, checks, existing, "2026-12-16",
                          date(2026, 12, 16), CFG)
    ops = out["ops"]   # b first: it has a planned publish date
    assert [o["range"] for o in ops] == [T + "A3:N3", T + "A4:N5"]
    ops = [ops[1], ops[0]]
    rows_a = ops[0]["values"]
    assert [r[0] for r in rows_a] == ["a:tiktok-vi", "a:fb-page-vi"]
    assert all(r[13] == "Ready for review" for r in rows_a)
    # FB Page already has a post on 18 Dec -> next free day; TikTok gets the first day after lead time
    assert rows_a[0][12] == "'2026-12-18" and rows_a[1][12] == "'2026-12-19"
    assert "Suggested date" in rows_a[0][11] and "Owner checks" in rows_a[0][11]
    assert ops[1]["values"][0][13] == "Drafting" and ops[1]["values"][0][12] == "'2027-01-05"
    assert "caption too long" in ops[1]["values"][0][11]
    assert all(len(r) == 14 for o in ops for r in o["values"])

    # second run: both ideas already in the calendar -> nothing to write
    later = existing + rows_a + ops[1]["values"]
    again = cr.calendar_ops(approved, {"a": good_package(), "b": pkg_b}, checks, later, "x", date(2026, 12, 17), CFG)
    assert again["ops"] == []


def test_calendar_missing_package_reported():
    approved = cr.approved_ideas(HEADER + [idea_row("a")], CAL_HEADER, 5, [], OWNERS)
    out = cr.calendar_ops(approved, {}, {}, CAL_HEADER, "r", date(2026, 12, 16), CFG)
    assert out["ops"] == [] and out["summary"]["missing_packages"] == ["a"]


def test_library_check():
    lib = [{"content_id": "z:fb", "idea_id": "z", "title": "Old title",
            "tokens": cr.tokens("Graduate route cut eighteen months students applications January")}]
    assert cr.library_check("New", "Graduate route cut eighteen months students applications", "a", lib, 0.5) \
        .startswith("Possible duplicate: z:fb")
    assert cr.library_check("Old title", "something else entirely", "a", lib, 0.5).startswith("Possible duplicate")
    assert cr.library_check("Fresh", "salary thresholds skilled worker", "a", lib, 0.5) == "OK"
    assert cr.library_check("Old title", "x", "z", lib, 0.5) == "OK"      # same idea is not a duplicate


def test_due_soon():
    rows = CAL_HEADER + [
        ["a:x", "a", "", "A", "FB Page (VI)", "", "", "", "", "", "", "", "2026-12-17", "Ready for review"],
        ["b:x", "b", "", "B", "TikTok (VI)", "", "", "", "", "", "", "", "2026-12-15", "Drafting"],
        ["c:x", "c", "", "C", "TikTok (VI)", "", "", "", "", "", "", "", "2026-12-17", "Published"],
        ["d:x", "d", "", "D", "TikTok (VI)", "", "", "", "", "", "", "", "2026-12-30", "Scheduled"],
        ["e:x", "e", "", "E", "TikTok (VI)", "", "", "", "", "", "", "", "2026-12-30", "Scheduled", "Vi", "17/12/2026"],
    ]
    out = cr.due_soon(rows, date(2026, 12, 16), 2)
    assert [i["content_id"] for i in out["due"]] == ["b:x", "a:x", "e:x"]
    assert out["due"][0]["overdue"] is True
    assert out["status_counts"]["Scheduled"] == 2


def test_parse_sheet_date():
    assert cr.parse_sheet_date("2027-01-05") == date(2027, 1, 5)
    assert cr.parse_sheet_date("'2027-01-05") == date(2027, 1, 5)
    assert cr.parse_sheet_date("05/01/2027") == date(2027, 1, 5)
    assert cr.parse_sheet_date(46392) == date(2027, 1, 5)
    assert cr.parse_sheet_date("soon") is None


def test_cli_end_to_end(env, capsys):
    write_json(env.data / "content_sheet.json", {"ideas": HEADER + [idea_row("a")], "calendar": CAL_HEADER})
    assert cr.main(["approved", str(env.data / "content_sheet.json")]) == 0
    assert read_json(env.data / "approved_ideas.json")["ideas"][0]["id"] == "a"
    write_json(env.data / "content" / "a.json", good_package())
    assert cr.main(["check", "a"]) == 0
    assert read_json(env.data / "content_checks.json")["a"]["ok"] is True
    assert cr.main(["calendar", str(env.data / "content_sheet.json")]) == 0
    ops = read_json(env.data / "calendar_ops.json")["ops"]
    assert len(ops) == 1 and ops[0]["range"].startswith(T + "A2:N3")
    spec = cr.setup_spec()
    assert spec["header"]["values"][0] == cr.CALENDAR_COLUMNS
