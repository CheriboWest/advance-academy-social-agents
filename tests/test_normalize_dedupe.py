from datetime import timedelta

from scripts.dedupe import dedupe, prune_seen, sort_for_processing
from scripts.models import Item, canonical_url, make_id
from scripts.normalize import keep_by_keywords, normalize

from .conftest import NOW


def mk(title="Student visa update", url="https://www.gov.uk/x?utm_source=a", published="2026-12-09T08:00:00Z",
       category="Immigration", prio="Critical", excerpt="<p>Some &amp; text</p>", source="s"):
    return Item.build({"id": source, "category": category, "default_priority": prio}, title=title, url=url,
                      published_at=published, fetched_at="2026-12-10T06:45:00Z", excerpt=excerpt)


def test_canonical_url_and_id_stability():
    assert canonical_url("https://WWW.gov.uk/a/?utm_source=x&b=1#frag") == "https://www.gov.uk/a?b=1"
    assert make_id("s", "https://www.gov.uk/a?utm_campaign=z") == make_id("s", "https://www.gov.uk/a")
    assert make_id("s", "https://www.gov.uk/a", "v1") != make_id("s", "https://www.gov.uk/a", "v2")


def test_normalize_cleans_fields():
    items, dropped = normalize([mk(url="https://www.gov.uk/x/?utm_source=a", published="2026-12-09T08:00:00+00:00")], {})
    it = items[0]
    assert it.url == "https://www.gov.uk/x"
    assert it.raw_excerpt == "Some & text"
    assert it.published_at == "2026-12-09T08:00:00Z"
    assert dropped == 0


def test_normalize_drops_empty_and_fixes_bad_enums():
    items, _ = normalize([mk(title=""), mk(category="Weird", prio="Urgent")], {})
    assert len(items) == 1
    assert items[0].category == "Content Idea" and items[0].default_priority == "Medium"


def test_keyword_filters():
    it = mk(title="Country policy and information note: Iran", excerpt="asylum")
    assert not keep_by_keywords(it, {"exclude_keywords": ["country policy and information note"]})
    assert keep_by_keywords(mk(), {"include_keywords": ["visa"]})
    assert not keep_by_keywords(mk(title="Police funding"), {"include_keywords": ["visa"]})


def test_dedupe_seen_window_and_batch_duplicates():
    fresh, old, seen_item = mk(title="a"), mk(title="b", url="https://www.gov.uk/b", published="2026-11-01T00:00:00Z"), \
        mk(title="c", url="https://www.gov.uk/c")
    dup = mk(title="a")
    undated = mk(title="manual", url="https://example.org/x", published=None)
    out = dedupe([fresh, old, seen_item, dup, undated], {seen_item.id: {}}, NOW, lookback_days=7)
    assert [i.title for i in out] == ["a", "manual"]


def test_sort_for_processing():
    a = mk(title="job", category="Job Market", prio="High", url="https://x/1")
    b = mk(title="imm-high", prio="High", url="https://x/2")
    c = mk(title="imm-crit", prio="Critical", url="https://x/3")
    assert [i.title for i in sort_for_processing([a, b, c])] == ["imm-crit", "imm-high", "job"]


def test_prune_seen():
    seen = {"old": {"first_seen": (NOW - timedelta(days=200)).isoformat()},
            "new": {"first_seen": (NOW - timedelta(days=5)).isoformat()}}
    assert set(prune_seen(seen, NOW, 120)) == {"new"}


def test_cross_source_same_page_same_day_is_collapsed():
    a = mk(title="Immigration Rules: change note", source="govuk_immigration_rules")
    a2 = mk(title="Immigration Rules: second change note", source="govuk_immigration_rules",
            published="2026-12-09T09:00:00Z")
    b = mk(title="Immigration Rules", source="govuk_ukvi")
    out = dedupe([a, a2, b], {}, NOW, 7)
    assert [i.title for i in out] == ["Immigration Rules: change note", "Immigration Rules: second change note"]
