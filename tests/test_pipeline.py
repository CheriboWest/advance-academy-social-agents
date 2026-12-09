import json

from scripts import common, run_pipeline
from scripts.common import read_json, write_json

from .conftest import NOW


class BrokenHttp:
    """Delegates to OfflineHttp but fails for chosen hosts."""

    def __init__(self, broken: tuple[str, ...]):
        self.inner = common.OfflineHttp()
        self.broken = broken

    def get(self, url, params=None, stream=False):
        if any(b in url for b in self.broken):
            raise ConnectionError(f"simulated outage for {url}")
        return self.inner.get(url, params=params)


def test_collect_offline_end_to_end(env):
    out = run_pipeline.collect(offline=True, now=NOW)
    report = read_json(env.data / "run_report.json")
    assert report["failed_sources"] == []
    statuses = {sid: r["status"] for sid, r in report["sources"].items()}
    assert statuses["ukcisa"] == "manual"
    assert statuses["govuk_immigration_rules"] == "ok"
    new = read_json(env.data / "new_items.json")
    assert new, "fixtures are dated 2026-12-09 so they are inside the lookback window"
    assert new[0]["category"] == "Immigration"
    # UKVI search fixture contains asylum country notes: prefilter must drop them
    assert not any("country policy" in i["title"].lower() for i in new)
    assert out["counts"]["new"] == len(new)
    assert (env.data / "state_updates" / "source_health.json").exists()
    assert not list(env.state.iterdir()), "collect must not write state/"


def test_collect_is_idempotent_against_seen(env):
    run_pipeline.collect(offline=True, now=NOW)
    new = read_json(env.data / "new_items.json")
    write_json(env.state / "seen_items.json", {i["id"]: {"first_seen": "2026-12-10T06:45:00Z"} for i in new})
    out = run_pipeline.collect(offline=True, now=NOW)
    assert out["counts"]["new"] == 0


def test_one_broken_source_does_not_break_run(env):
    out = run_pipeline.collect(http=BrokenHttp(("bills-api",)), now=NOW)
    assert out["failed_sources"] == ["parliament_bills_immigration"]
    assert out["counts"]["new"] > 0
    assert out["alerts"] == []
    health = read_json(env.data / "state_updates" / "source_health.json")
    assert health["parliament_bills_immigration"]["consecutive_failures"] == 1
    assert health["govuk_ukvi"]["consecutive_failures"] == 0


def test_alert_on_many_failures(env):
    out = run_pipeline.collect(http=BrokenHttp(("parliament.uk", "ons.gov.uk")), now=NOW)
    assert len(out["failed_sources"]) == 4
    assert any("4 sources failed" in a for a in out["alerts"])


def test_alert_on_repeated_failure(env):
    write_json(env.state / "source_health.json",
               {"parliament_bills_immigration": {"consecutive_failures": 2, "last_error": "x"}})
    out = run_pipeline.collect(http=BrokenHttp(("bills-api",)), now=NOW)
    assert any("failed 3 runs in a row" in a for a in out["alerts"])


def test_cap_defers_items(env, monkeypatch):
    real = common.load_settings

    def small():
        s = real()
        s["max_new_items"] = 3
        return s

    monkeypatch.setattr(common, "load_settings", small)
    out = run_pipeline.collect(offline=True, now=NOW)
    assert out["counts"]["sent_to_triage"] == 3
    assert out["counts"]["deferred"] == out["counts"]["new"] - 3


def _analysis(iid, scores, category="Immigration", legal="in_force"):
    return {"id": iid, "category": category, "summary_en": f"summary {iid}",
            "immigration": {"legal_status": legal, "effective_date": "2027-01-01", "what_changed": "x",
                            "announced_date": "2026-12-09", "who_is_affected": "students"} if category == "Immigration" else None,
            "claims": [{"statement": "s", "source_url": "https://www.gov.uk/x", "quote": "q"}],
            "key_quote": {"text": "q", "url": "https://www.gov.uk/x"},
            "sources": ["https://www.gov.uk/x"], "scores": scores, "score_rationale": "SECRET REASONING",
            "client_impact": "advice", "verification": {"status": "Verified"}}


def test_claims_hide_reasoning(env):
    write_json(env.data / "new_items.json", [{"id": "a1", "title": "T", "url": "https://www.gov.uk/x",
                                              "category": "Immigration", "default_priority": "Critical"}])
    write_json(env.data / "analysis" / "a1.json", _analysis("a1", {c: 5 for c in
               ("audience", "timeliness", "educational", "conversion", "engagement", "ease")}))
    c = run_pipeline.claims("a1")
    text = json.dumps(c)
    assert "SECRET REASONING" not in text and "advice" not in text and "scores" not in c
    assert c["immigration_claims"]["legal_status"] == "in_force"


def test_finalize_and_set_verification(env):
    full = {c: 9 for c in ("audience", "timeliness", "educational", "conversion", "engagement", "ease")}
    low = {c: 2 for c in full}
    write_json(env.data / "new_items.json", [
        {"id": "crit", "title": "Rules change", "url": "u1", "category": "Immigration", "default_priority": "Critical"},
        {"id": "job", "title": "Jobs", "url": "u2", "category": "Job Market", "default_priority": "Medium"},
        {"id": "bad", "title": "Bad", "url": "u3", "category": "Job Market", "default_priority": "Medium"},
    ])
    write_json(env.data / "analysis" / "crit.json", _analysis("crit", full))
    write_json(env.data / "analysis" / "job.json", _analysis("job", low, category="Job Market"))
    write_json(env.data / "analysis" / "bad.json", _analysis("bad", {"audience": 11}, category="Job Market"))
    run_pipeline.set_verification("job", "Needs verification", 2, ["date mismatch"])
    out = run_pipeline.finalize()
    assert out["critical"] == 1 and out["analysed"] == 2
    assert out["scoring_errors"][0]["id"] == "bad"
    brief = read_json(env.data / "brief_input.json")
    assert brief["items"][0]["id"] == "crit" and brief["items"][0]["priority"] == "Critical"
    job = [i for i in brief["items"] if i["id"] == "job"][0]
    assert job["verification_status"] == "Needs verification"
