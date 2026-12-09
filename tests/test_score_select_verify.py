import pytest

from scripts import common, verify_quotes
from scripts.common import read_json, write_json
from scripts.score import ScoreError, priority_for, total_score
from scripts.select_brief import select

CFG = common.load_scoring()
W = CFG["weights"]
ALL = ("audience", "timeliness", "educational", "conversion", "engagement", "ease")


def test_weights_from_config_sum_to_one():
    assert round(sum(W.values()), 6) == 1.0
    assert W["audience"] == 0.25 and W["ease"] == 0.10


def test_total_score():
    assert total_score({c: 10 for c in ALL}, W) == 100.0
    assert total_score({c: 0 for c in ALL}, W) == 0.0
    s = {"audience": 10, "timeliness": 0, "educational": 0, "conversion": 0, "engagement": 0, "ease": 0}
    assert total_score(s, W) == 25.0


@pytest.mark.parametrize("bad", [{"audience": 5}, {**{c: 5 for c in ALL}, "ease": 11}, {**{c: 5 for c in ALL}, "ease": "7"}])
def test_invalid_scores(bad):
    with pytest.raises(ScoreError):
        total_score(bad, W)


def test_priority_rules():
    rules = CFG["priority"]
    assert priority_for("Immigration", "Critical", "in_force", 65, rules) == "Critical"
    assert priority_for("Immigration", "Critical", "proposed", 65, rules) == "Medium", "proposals are never Critical"
    assert priority_for("Immigration", "High", "in_force", 90, rules) == "High"
    assert priority_for("Job Market", "Critical", None, 55, rules) == "Medium"
    assert priority_for("Job Market", "Low", None, 10, rules) == "Low"


def _a(i, prio, total):
    return {"id": i, "priority": prio, "total": total}


def test_select_caps_and_keeps_critical():
    scored = [_a(f"h{i}", "High", 80 - i) for i in range(10)] + [_a("c1", "Critical", 61), _a("c2", "Critical", 62)]
    out = select(scored, max_items=8, min_items=5)
    assert len(out) == 8
    assert [a["id"] for a in out[:2]] == ["c2", "c1"]


def test_select_critical_beyond_cap():
    scored = [_a(f"c{i}", "Critical", 70) for i in range(10)]
    assert len(select(scored, 8, 5)) == 10


def test_select_uses_low_only_to_reach_minimum():
    scored = [_a("m", "Medium", 55)] + [_a(f"l{i}", "Low", 30 - i) for i in range(6)]
    out = select(scored, 8, 5)
    assert len(out) == 5 and out[0]["id"] == "m"
    assert len(select([_a("m", "Medium", 55), _a("l", "Low", 20)], 8, 1)) == 1


def test_verify_quotes(env):
    url = "https://www.gov.uk/government/news/graduate-route-changes"
    write_json(env.data / "analysis" / "a.json", {
        "id": "a", "category": "Immigration",
        "key_quote": {"text": "the Graduate route will grant permission for 18 months for students who complete a bachelor's",
                      "url": url},
        "claims": [{"statement": "x", "quote": "permission for 24 months", "source_url": url},
                   {"statement": "y", "quote": "anything", "source_url": "https://blog.example.com/post"}],
    })
    summary = verify_quotes.verify_all(common.OfflineHttp())
    assert summary["verbatim"] == 1 and summary["not_found"] == 1 and summary["non_official_domain"] == 1
    checks = read_json(env.data / "analysis" / "a.json")["verification"]["quote_checks"]
    assert [c["result"] for c in checks] == ["verbatim", "not_found", "non_official_domain"]
    assert len(summary["problems"]) == 2


def test_verify_quotes_unverifiable_on_fetch_error(env):
    write_json(env.data / "analysis" / "b.json", {
        "id": "b", "key_quote": {"text": "x", "url": "https://www.gov.uk/missing-page"}})
    summary = verify_quotes.verify_all(common.OfflineHttp({"nothing": "x"}))
    assert summary["unverifiable"] == 1
