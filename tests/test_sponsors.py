import pytest

from scripts import fetch_sponsors as fs
from scripts.common import read_json, write_json

from .conftest import FIXTURES

SRC = {"id": "sponsor_register_workers", "path": "/government/publications/register-of-licensed-sponsors-workers",
       "category": "Immigration", "default_priority": "High"}


def rows(name):
    return fs.parse_register((FIXTURES / "sponsors" / name).read_text(encoding="utf-8"))


def test_parse_cleans_whitespace_and_tabs():
    r = rows("day2.csv")
    orgs = {x[0] for x in r}
    assert "HOLLOW SPACE STUDIO" in orgs
    assert "FOX & CO SOLICITORS" in orgs
    assert len(r) == 8


def test_diff():
    d = fs.diff_registers(rows("day1.csv"), rows("day2.csv"))
    assert [x["organisation"] for x in d["added"]] == ["GREENLEAF TECH LTD", "HOLLOW SPACE STUDIO"]
    assert [x["organisation"] for x in d["removed"]] == ["EAGLE CONSULTING LLP"]
    assert d["rating_changed"] == [{"organisation": "BRIGHT FUTURES CARE LTD", "town": "Leeds",
                                    "route": "Skilled Worker", "old_rating": "Worker (A rating)",
                                    "new_rating": "Worker (B rating)"}]


def test_snapshot_roundtrip(tmp_path):
    r = rows("day1.csv")
    fs.write_snapshot(tmp_path / "s.tsv", r)
    assert fs.read_snapshot(tmp_path / "s.tsv") == r
    lines = (tmp_path / "s.tsv").read_text().splitlines()
    assert lines == sorted(lines)


def test_first_run_creates_baseline_only(ctx, env):
    assert fs.fetch_sponsor_register(SRC, ctx) == []
    assert (env.data / "state_updates" / "sponsors" / "workers.tsv").exists()
    meta = read_json(env.data / "state_updates" / "sponsors" / "meta.json")
    assert meta["csv_date"] == "2026-12-09" and meta["rows"] == 8
    assert any("baseline" in n for n in ctx.notes)
    assert not (env.state / "sponsors").exists(), "fetcher must never write into state/"


def test_diff_item(ctx, env):
    fs.write_snapshot(env.state / "sponsors" / "workers.tsv", rows("day1.csv"))
    write_json(env.state / "sponsors" / "meta.json", {"csv_url": "old.csv", "csv_date": "2026-12-08"})
    items = fs.fetch_sponsor_register(SRC, ctx)
    assert len(items) == 1
    it = items[0]
    assert it.extra["counts"] == {"added": 2, "removed": 1, "rating_changed": 1}
    assert "EAGLE CONSULTING LLP" in it.raw_excerpt
    assert "+2 added" in it.title
    assert read_json(env.data / "sponsor_diff.json")["removed"][0]["organisation"] == "EAGLE CONSULTING LLP"


def test_unchanged_register_is_skipped(ctx, env):
    page = read_json(FIXTURES / "govuk" / "sponsor_page.json")
    write_json(env.state / "sponsors" / "meta.json",
               {"csv_url": page["details"]["attachments"][0]["url"], "csv_date": "2026-12-09"})
    assert fs.fetch_sponsor_register(SRC, ctx) == []
    assert any("unchanged" in n for n in ctx.notes)


def test_missing_csv_attachment():
    with pytest.raises(ValueError):
        fs.find_csv_attachment({"details": {"attachments": [{"content_type": "application/pdf", "url": "x.pdf"}]}})


def test_truncated_csv_is_rejected(ctx, env):
    big = {(f"ORG {i}", "London", "Skilled Worker", "Worker (A rating)") for i in range(100)}
    fs.write_snapshot(env.state / "sponsors" / "workers.tsv", big)
    with pytest.raises(ValueError, match="truncated"):
        fs.fetch_sponsor_register(SRC, ctx)
    assert not (env.data / "state_updates" / "sponsors").exists()
