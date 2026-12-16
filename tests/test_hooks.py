"""Hooks are tested by piping a simulated tool-call payload into the script, like Claude Code does."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / ".claude" / "hooks" / "guard_rules.py"
STOP = ROOT / ".claude" / "hooks" / "check_run_complete.py"
NOTION = "mcp__Notion__"


def run(script, payload, project):
    proc = subprocess.run([sys.executable, str(script)], input=json.dumps(payload), capture_output=True,
                          text=True, env={"CLAUDE_PROJECT_DIR": str(project), "PATH": "/usr/bin:/bin"})
    return proc.returncode, proc.stderr


def guard(tool, tool_input, project):
    return run(GUARD, {"tool_name": tool, "tool_input": tool_input, "cwd": str(project)}, project)


# ------------------------------------------------------------- Google Sheets review desk
SHEETS = "mcp__Google_Sheets__"
SID = "1SqSXtCKLPk6a20tf7iOECZ7LqTwc8NVYeA3fj8CFGys"
T = "'Content AI Agent'!"


def sheets_project(tmp_path, sheet_id="123"):
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "settings.yaml").write_text(
        "timezone: Europe/London\n# Review desk\nsheets:\n"
        f'  spreadsheet_id: "{SID}"   # team file\n  tab: "Content AI Agent"\n'
        f"  sheet_id: {sheet_id}\n  owner_name: Vi\n\ncontent_mix:\n  immigration: null\n")
    return tmp_path


def sguard(tool, tool_input, project):
    return guard(SHEETS + tool, {"spreadsheetId": SID, **tool_input}, project)


def test_hook_reads_real_config():
    spec = __import__("importlib.util").util.spec_from_file_location("g", GUARD)
    g = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(g)
    cfg = g.sheets_config(ROOT)
    assert cfg["spreadsheet_id"] == SID and cfg["tab"] == "Content AI Agent"


@pytest.mark.parametrize("tool_input", [
    {"range": T + "Z5", "values": [["Approved"]]},
    {"range": T + "A5:Z5", "values": [["id"] + [""] * 24 + ["Approved"]]},
    {"range": T + "A5:Z5", "values": [["id"] + [""] * 24 + ["Later"]]},
    {"range": T + "AA5", "values": [["Vi"]]},
    {"range": T + "AB5:AB5", "values": [["2026-12-10"]]},
    {"range": T + "A5:AC5", "values": [["id"] + [""] * 24 + ["New", "", "", ""]]},
    {"range": "'Content AI Agent'", "values": [["x"]]},
    {"range": T + "5:5", "values": [["x"]]},
    {"range": T + "Y5:Z5"},
    {"range": T + "D2", "values": [["'Approved"]]},
    {"range": T + "Z5", "values": [['="Approved"']]},
])
def test_sheets_approval_writes_blocked(tmp_path, tool_input):
    code, err = sguard("update_values", tool_input, sheets_project(tmp_path))
    assert code == 2, tool_input
    assert "human" in err or "Status" in err


@pytest.mark.parametrize("tool,tool_input", [
    ("update_values", {"range": "Projects!A1", "values": [["x"]]}),
    ("update_values", {"range": "A1:B2", "values": [["x"]]}),
    ("get_values", {"range": "TASKS!A1:Z"}),
    ("get_values", {"range": "'Lead Generation'!A:A"}),
    ("append_values", {"range": "Projects!A1", "values": [["x"]]}),
    ("get_spreadsheet", {"includeGridData": True}),
    ("get_spreadsheet", {"includeGridData": True, "ranges": ["Projects!A1:B2"]}),
    ("update_spreadsheet", {"requests": [{"repeatCell": {"range": {"sheetId": 94918059}, "cell": {}, "fields": "x"}}]}),
    ("update_spreadsheet", {"requests": [{"addSheet": {"properties": {"title": "Other"}}}]}),
    ("update_spreadsheet", {"requests": [{"updateSpreadsheetProperties": {"properties": {"title": "x"}, "fields": "title"}}]}),
    ("update_spreadsheet", {"requests": [{"findReplace": {"find": "a", "replacement": "b", "allSheets": True}}]}),
    ("copy_sheet_to_another_spreadsheet", {"sheetId": 123, "destinationSpreadsheetId": "other"}),
])
def test_sheets_other_tabs_off_limits(tmp_path, tool, tool_input):
    assert sguard(tool, tool_input, sheets_project(tmp_path))[0] == 2, (tool, tool_input)


def test_sheets_other_spreadsheet_blocked(tmp_path):
    sheets_project(tmp_path)
    assert guard(SHEETS + "get_values", {"spreadsheetId": "other", "range": T + "A1"}, tmp_path)[0] == 2


def test_sheets_blocked_when_not_configured(tmp_path):
    assert guard(SHEETS + "get_values", {"spreadsheetId": SID, "range": T + "A1"}, tmp_path)[0] == 2


@pytest.mark.parametrize("tool_input", [
    {"range": T + "D2:X2", "values": [["t"] * 21]},
    {"range": T + "A5:Z6", "values": [["a"] + [""] * 23 + [True, "New"], ["b"] + [""] * 23 + [False, "'New"]]},
    {"range": T + "A1:AC1", "values": [["Item ID", "...", "Approved by"]]},
    {"range": T + "A7:D7", "values": [["id", "'2026-12-10", "t", "[Not analysed – dropped]"]]},
    {"range": T + "D2:X2", "values": [["Approved visa routes explained"]]},
])
def test_sheets_allowed_writes(tmp_path, tool_input):
    assert sguard("update_values", tool_input, sheets_project(tmp_path))[0] == 0, tool_input


@pytest.mark.parametrize("tool,tool_input", [
    ("get_values", {"range": T + "A1:D"}),
    ("get_values", {"range": T + "U1:U"}),
    ("get_spreadsheet", {"fields": ["sheets.properties"]}),
    ("update_spreadsheet", {"requests": [{"setDataValidation": {"range": {"sheetId": 123}, "rule": {
        "condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": "New"}, {"userEnteredValue": "Approved"}]}}}}]}),
    ("update_spreadsheet", {"requests": [{"addFilterView": {"filter": {"title": "Cần duyệt", "range": {"sheetId": 123}}}}]}),
])
def test_sheets_reads_and_setup_allowed(tmp_path, tool, tool_input):
    assert sguard(tool, tool_input, sheets_project(tmp_path))[0] == 0, (tool, tool_input)


def test_sheets_add_own_tab_before_id_known(tmp_path):
    sheets_project(tmp_path, sheet_id="null")
    ok = {"requests": [{"addSheet": {"properties": {"title": "Content AI Agent"}}}]}
    assert sguard("update_spreadsheet", ok, tmp_path)[0] == 0
    other = {"requests": [{"addSheet": {"properties": {"title": "Content AI Agent"}}},
                          {"repeatCell": {"range": {"sheetId": 0}, "cell": {}, "fields": "x"}}]}
    assert sguard("update_spreadsheet", other, tmp_path)[0] == 2


@pytest.mark.parametrize("tool,tool_input", [
    ("batch_clear_values", {"ranges": [T + "A2:X"]}),
    ("update_spreadsheet", {"requests": [{"deleteDimension": {"range": {"sheetId": 123}}}]}),
    ("update_spreadsheet", {"requests": json.dumps([{"deleteSheet": {"sheetId": 123}}])}),
])
def test_sheets_destructive_blocked(tmp_path, tool, tool_input):
    assert sguard(tool, tool_input, sheets_project(tmp_path))[0] == 2


def test_sheets_structure_changes_blocked_during_run(tmp_path):
    sheets_project(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / ".run_active").write_text("live")
    for tool in ("update_spreadsheet", "update_formulas", "insert_dimension"):
        assert sguard(tool, {}, tmp_path)[0] == 2, tool
    assert sguard("update_values", {"range": T + "D2:X2", "values": [["t"]]}, tmp_path)[0] == 0


# ------------------------------------------------------------- Notion approval
@pytest.mark.parametrize("tool_input", [
    {"page_id": "p", "properties": {"Status": "Approved"}},
    {"page_id": "p", "command": "update_properties", "properties": {"Status": {"select": {"name": "Approved"}}}},
    {"pages": [{"properties": {"Title": "x", "status": "approved"}}]},
    {"page_id": "p", "properties": json.dumps({"Status": "Approved"})},
    {"page_id": "p", "properties": {"Approved by": "Agent"}},
    {"page_id": "p", "properties": {"Approved at": "2026-12-10"}},
    {"data": "UPDATE ideas SET Status = 'Approved'"},
])
def test_notion_approval_writes_blocked(tmp_path, tool_input):
    for tool in ("notion-update-page", "notion-create-pages", "some-future-write-tool"):
        code, err = guard(NOTION + tool, tool_input, tmp_path)
        assert code == 2, (tool, tool_input)
        assert "human" in err


@pytest.mark.parametrize("tool,tool_input", [
    ("notion-create-pages", {"pages": [{"properties": {"Title": "Idea", "Status": "New"}}]}),
    ("notion-update-page", {"page_id": "p", "properties": {"Score": 72, "Status": "New"}}),
    ("notion-create-pages", {"pages": [{"content": "This rule was approved by Parliament on 1 Jan."}]}),
    ("notion-query-data-sources", {"query": "SELECT * FROM ideas WHERE Status = 'Approved'"}),
    ("notion-search", {"query": "Status Approved"}),
])
def test_notion_allowed(tmp_path, tool, tool_input):
    assert guard(NOTION + tool, tool_input, tmp_path)[0] == 0


@pytest.mark.parametrize("tool", ["notion-delete-pages", "notion-delete-databases", "notion-move-pages",
                                  "notion-restore-pages", "notion-restore-version"])
def test_notion_destructive_tools_blocked(tmp_path, tool):
    for prefix in (NOTION, "mcp__claude_ai_Notion__"):
        code, err = guard(prefix + tool, {"page_ids": ["p"]}, tmp_path)
        assert code == 2 and "never does that" in err


@pytest.mark.parametrize("props", [
    {"date:Approved at:start": "2026-12-10"},
    {"date:Approved at:start": "2026-12-10", "date:Approved at:is_datetime": 0},
    {"Approved by": ["user://16e6f557"]},
])
def test_notion_mcp_approval_formats_blocked(tmp_path, props):
    code, _ = guard(NOTION + "notion-update-page",
                    {"page_id": "p", "command": "update_properties", "properties": props}, tmp_path)
    assert code == 2


def test_notion_planned_date_allowed(tmp_path):
    props = {"date:Effective date:start": "2027-01-01", "Status": "New"}
    assert guard(NOTION + "notion-create-pages", {"pages": [{"properties": props}]}, tmp_path)[0] == 0


def test_notion_deleting_child_content_blocked(tmp_path):
    inp = {"page_id": "p", "command": "replace_content", "new_str": "x", "allow_deleting_content": True}
    assert guard(NOTION + "notion-update-page", inp, tmp_path)[0] == 2


def test_notion_archive_flag_blocked(tmp_path):
    assert guard(NOTION + "notion-update-page", {"page_id": "p", "archived": True}, tmp_path)[0] == 2
    assert guard(NOTION + "notion-update-page", {"page_id": "p", "in_trash": True}, tmp_path)[0] == 2


def test_notion_setup_tools_allowed(tmp_path):
    assert guard(NOTION + "notion-create-database", {"parent": "p", "title": "Ideas"}, tmp_path)[0] == 0
    assert guard(NOTION + "notion-create-view", {"database": "d", "name": "Cần duyệt"}, tmp_path)[0] == 0


# ------------------------------------------------------------- social media
@pytest.mark.parametrize("tool", [
    "mcp__facebook__create_post", "mcp__claude_ai_Instagram__publish", "mcp__buffer__anything",
    "mcp__tiktok__upload", "mcp__some_cms__publish_post", "mcp__x__schedule_tweet",
])
def test_social_tools_blocked(tmp_path, tool):
    assert guard(tool, {}, tmp_path)[0] == 2


@pytest.mark.parametrize("tool", ["mcp__claude_ai_Slack__slack_send_message", "mcp__claude_ai_Gmail__create_draft",
                                  "mcp__claude_ai_Slack__slack_read_thread"])
def test_other_tools_allowed(tmp_path, tool):
    assert guard(tool, {}, tmp_path)[0] == 0


@pytest.mark.parametrize("cmd", [
    "curl -X POST https://graph.facebook.com/v19.0/me/feed -d message=hi",
    "python -c \"import requests; requests.post('https://open.tiktokapis.com/v2/post/publish/')\"",
])
def test_social_api_bash_blocked(tmp_path, cmd):
    assert guard("Bash", {"command": cmd}, tmp_path)[0] == 2


# ------------------------------------------------------------- git push
@pytest.mark.parametrize("cmd", ["git push origin main", "git push origin HEAD:main", "git push -u origin master",
                                 "git push --force origin claude/x", "git push origin --delete state",
                                 "git push origin +claude/x", "cd x && git push origin main"])
def test_protected_git_push_blocked(tmp_path, cmd):
    assert guard("Bash", {"command": cmd}, tmp_path)[0] == 2


def test_feature_branch_push_allowed_only_outside_run(tmp_path):
    cmd = {"command": "git push -u origin claude/determined-faraday-1clv4q"}
    assert guard("Bash", cmd, tmp_path)[0] == 0
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / ".run_active").write_text("live")
    assert guard("Bash", cmd, tmp_path)[0] == 2
    assert guard("Bash", {"command": "git -C state push origin HEAD:state"}, tmp_path)[0] == 2


@pytest.mark.parametrize("cmd", ["python -m scripts.state_io commit", "git status", "git log --oneline",
                                 "python -m pytest"])
def test_safe_bash_allowed(tmp_path, cmd):
    assert guard("Bash", {"command": cmd}, tmp_path)[0] == 0


# ------------------------------------------------------------- writes during a run
def test_writes_outside_data_blocked_only_during_run(tmp_path):
    (tmp_path / "data").mkdir()
    code_file = {"file_path": str(tmp_path / "scripts" / "score.py"), "content": "x"}
    data_file = {"file_path": str(tmp_path / "data" / "analysis" / "a.json"), "content": "{}"}
    assert guard("Write", code_file, tmp_path)[0] == 0, "dev sessions may edit code"
    (tmp_path / "data" / ".run_active").write_text("live")
    assert guard("Write", code_file, tmp_path)[0] == 2
    assert guard("Edit", {"file_path": "config/settings.yaml"}, tmp_path)[0] == 2
    assert guard("Write", {"file_path": str(tmp_path / "data" / ".." / "x.py")}, tmp_path)[0] == 2
    assert guard("Write", data_file, tmp_path)[0] == 0


# ------------------------------------------------------------- stop hook
def stop(project, active=False, **status):
    data = project / "data"
    data.mkdir(exist_ok=True)
    if status:
        (data / "run_status.json").write_text(json.dumps(status))
    if active:
        (data / ".run_active").write_text("live")
    return run(STOP, {"stop_hook_active": False, "cwd": str(project)}, project)


def test_stop_no_run(tmp_path):
    assert stop(tmp_path)[0] == 0


def test_stop_blocks_active_run(tmp_path):
    code, err = stop(tmp_path, active=True, mode="live")
    assert code == 2 and "state_io commit" in err


def test_stop_ok_after_commit(tmp_path):
    assert stop(tmp_path, mode="live", state_pushed=True)[0] == 0
    assert stop(tmp_path, mode="live", state_pushed=False, failed=True)[0] == 0


def test_stop_does_not_loop(tmp_path):
    stop(tmp_path, active=True, mode="live")
    code, _ = run(STOP, {"stop_hook_active": True}, tmp_path)
    assert code == 0
    st = json.loads((tmp_path / "data" / "run_status.json").read_text())
    assert any("unfinished run" in w for w in st["warnings"])


# ------------------------------------------------------------- Content Calendar (Phase 2, second tab)
C = "'Content Calendar'!"


def calendar_project(tmp_path, cal_id="456"):
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "settings.yaml").write_text(
        "timezone: Europe/London\nsheets:\n"
        f'  spreadsheet_id: "{SID}"\n  tab: "Content AI Agent"\n  sheet_id: 123\n'
        f'  calendar_tab: "Content Calendar"\n  calendar_sheet_id: {cal_id}\n  owner_name: Vi\n\n'
        "content:\n  enabled: true\n")
    return tmp_path


def cal_row(status):
    return ["id:fb-page-vi", "id", "run", "t", "FB Page (VI)", "VI", "Post", "text", "#a", "https://www.gov.uk/x",
            "OK", "", "'2026-12-20", status]


@pytest.mark.parametrize("tool,tool_input", [
    ("get_values", {"range": C + "A1:M"}),
    ("get_values", {"range": C + "A1:Q"}),
    ("update_values", {"range": C + "A5:N6", "values": [cal_row("Drafting"), cal_row("Ready for review")]}),
    ("update_values", {"range": C + "A1:Q1", "values": [["Content ID", "...", "Published URL"]]}),
    ("update_values", {"range": C + "A5:M5", "values": [cal_row("x")[:13]]}),
    ("update_spreadsheet", {"requests": [{"addFilterView": {"filter": {"title": "Lịch đăng", "range": {"sheetId": 456}}}}]}),
])
def test_calendar_allowed(tmp_path, tool, tool_input):
    assert sguard(tool, tool_input, calendar_project(tmp_path))[0] == 0, (tool, tool_input)


@pytest.mark.parametrize("tool_input", [
    {"range": C + "A5:N5", "values": [cal_row("Published")]},
    {"range": C + "A5:N5", "values": [cal_row("Scheduled")]},
    {"range": C + "N5", "values": [["Approved"]]},
    {"range": C + "N5"},
    {"range": C + "O5", "values": [["Vi"]]},
    {"range": C + "P5:Q5", "values": [["2026-12-20", "https://tiktok.com/x"]]},
    {"range": C + "A5:Q5", "values": [cal_row("Drafting") + ["Vi", "", ""]]},
    {"range": "'Content Calendar'", "values": [["x"]]},
])
def test_calendar_human_columns_blocked(tmp_path, tool_input):
    code, err = sguard("update_values", tool_input, calendar_project(tmp_path))
    assert code == 2, tool_input


def test_calendar_other_tabs_and_ids_still_blocked(tmp_path):
    calendar_project(tmp_path)
    assert sguard("get_values", {"range": "'Content Calendar 2'!A1"}, tmp_path)[0] == 2
    assert sguard("update_spreadsheet", {"requests": [{"repeatCell": {"range": {"sheetId": 789}}}]}, tmp_path)[0] == 2
    assert sguard("update_spreadsheet", {"requests": [{"addSheet": {"properties": {"title": "Library"}}}]},
                  tmp_path)[0] == 2


def test_calendar_tab_add_before_id_known(tmp_path):
    calendar_project(tmp_path, cal_id="null")
    ok = {"requests": [{"addSheet": {"properties": {"title": "Content Calendar"}}}]}
    assert sguard("update_spreadsheet", ok, tmp_path)[0] == 0
    assert sguard("update_spreadsheet", {"requests": [{"repeatCell": {"range": {"sheetId": 456}}}]}, tmp_path)[0] == 2


def test_calendar_tab_unknown_without_config(tmp_path):
    sheets_project(tmp_path)   # no calendar_tab configured
    assert sguard("get_values", {"range": C + "A1:M"}, tmp_path)[0] == 2


def test_hook_reads_real_calendar_config():
    spec = __import__("importlib.util").util.spec_from_file_location("g", GUARD)
    g = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(g)
    assert g.sheets_config(ROOT)["calendar_tab"] == "Content Calendar"
