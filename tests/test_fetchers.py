from scripts import common, fetch_feed, fetch_govuk, fetch_parliament
from scripts.common import read_json, write_json

from .conftest import FIXTURES


def src(**kw):
    base = {"id": "test_src", "category": "Immigration", "default_priority": "Critical"}
    base.update(kw)
    return base


def test_atom_feed(ctx):
    items = fetch_feed.fetch_feed(src(url="https://www.gov.uk/government/organisations/home-office.atom"), ctx)
    assert len(items) == 6
    it = items[0]
    assert it.url.startswith("https://www.gov.uk/")
    assert it.published_at.endswith("Z")
    assert it.raw_excerpt
    assert len({i.id for i in items}) == 6


def test_rss_feed(ctx):
    items = fetch_feed.fetch_feed(src(id="ons", url="https://www.ons.gov.uk/releasecalendar?rss",
                                      category="Job Market"), ctx)
    assert len(items) == 4
    assert all(i.published_at for i in items)
    assert items[0].category == "Job Market"


def test_parse_feed_handles_both_formats():
    atom = (FIXTURES / "govuk" / "mac.atom").read_text()
    rss = (FIXTURES / "ons" / "release_calendar.rss").read_text()
    assert fetch_feed.parse_feed(atom)[0]["url"].startswith("https://www.gov.uk/")
    assert fetch_feed.parse_feed(rss)[0]["url"].startswith("https://www.ons.gov.uk/")


def test_govuk_page_changes_one_item_per_note(ctx):
    items = fetch_govuk.fetch_page_changes(src(path="/guidance/immigration-rules"), ctx)
    assert len(items) == 4
    assert all(i.url == "https://www.gov.uk/guidance/immigration-rules" for i in items)
    assert len({i.id for i in items}) == 4, "same URL, different change notes -> different ids"
    assert all(i.extra["change_note"] in i.title or i.title.endswith("…") for i in items)


def test_govuk_collection(ctx):
    items = fetch_govuk.fetch_collection(
        src(path="/government/collections/immigration-rules-statement-of-changes"), ctx)
    assert len(items) == 3
    assert "Statement of changes" in items[0].title


def test_govuk_search(ctx):
    items = fetch_govuk.fetch_search(src(params={"filter_organisations": "uk-visas-and-immigration"}), ctx)
    assert len(items) == 10
    assert all(i.url.startswith("https://www.gov.uk/") for i in items)


def test_parliament(ctx):
    ws = fetch_parliament.fetch_written_statements(src(params={"answeringBodies": 1}), ctx)
    assert ws and "questions-statements.parliament.uk/written-statements/detail/" in ws[0].url
    bills = fetch_parliament.fetch_bills(src(params={}), ctx)
    assert bills and bills[0].url.startswith("https://bills.parliament.uk/bills/")
    assert "stage" in bills[0].extra
    pubs = fetch_parliament.fetch_committee_publications(src(params={}), ctx)
    assert pubs and pubs[0].published_at


def test_bill_id_changes_only_with_stage(ctx):
    data = read_json(FIXTURES / "parliament" / "bills.json")
    a = fetch_parliament.fetch_bills(src(params={}), ctx)[0]
    data["items"][0]["lastUpdate"] = "2027-01-01T00:00:00"
    write_json(ctx.data_dir / "bills.json", data)
    ctx.http = common.OfflineHttp({"bills-api.parliament.uk": "bills.json"}, base=ctx.data_dir)
    b = fetch_parliament.fetch_bills(src(params={}), ctx)[0]
    assert a.id == b.id, "metadata update without stage change must not create a new item"


def test_manual_inbox(ctx, env):
    write_json(env.data / "raw" / "manual_inbox.json", [
        {"url": "https://www.gov.uk/government/news/graduate-route-changes", "note": "check this", "notion_page_id": "p1"},
        {"url": "https://www.gradcracker.com/blocked", "note": "Engineering grad salaries up 5%"},
    ])
    items = fetch_feed.fetch_manual_inbox(src(id="manual_inbox", category="Job Market"), ctx)
    assert len(items) == 2
    ok, blocked = items
    assert ok.title.startswith("Graduate route")
    assert ok.source == "manual:www.gov.uk"
    assert "18" in ok.raw_excerpt and "[Human note] check this" in ok.raw_excerpt
    assert blocked.extra["fetch_error"]
    assert blocked.title == "Engineering grad salaries up 5%"


def test_manual_inbox_empty(ctx):
    assert fetch_feed.fetch_manual_inbox(src(id="manual_inbox"), ctx) == []


def test_offline_http_unknown_url_raises():
    import pytest

    with pytest.raises(ConnectionError):
        common.OfflineHttp().get("https://example.invalid/x")
