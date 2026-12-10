"""End-to-end run of every deterministic step, with Claude's parts (triage, analysis, Sheets)
simulated by writing the files they would write. Uses a local bare repo as the state remote."""
import subprocess

from scripts import common, run_pipeline, state_io, verify_quotes
from scripts.common import read_json, write_json

from .conftest import NOW

CRITERIA = ("audience", "timeliness", "educational", "conversion", "engagement", "ease")


def fake_claude(env, keep_n=3):
    new = read_json(env.data / "new_items.json")
    keep, drop = new[:keep_n], new[keep_n:]
    write_json(env.data / "triage.json", {"keep": [{"id": i["id"], "reason": "r"} for i in keep],
                                          "drop": [{"id": i["id"], "reason": "r"} for i in drop]})
    for n, it in enumerate(keep):
        write_json(env.data / "analysis" / f"{it['id']}.json", {
            "id": it["id"], "category": it["category"], "title": it["title"][:80],
            "summary_en": "s", "summary_vi": "s",
            "immigration": {"legal_status": "in_force", "effective_date": None, "announced_date": "2026-12-09",
                            "what_changed": "x", "who_is_affected": "students", "client_impact": "c"}
            if it["category"] == "Immigration" else None,
            "claims": [], "key_quote": {"text": "Graduate route", "url": "https://www.gov.uk/government/news/graduate-route-changes"},
            "sources": [it["url"]], "scores": {c: 9 - n for c in CRITERIA},
            "suggested_format": "Reel", "suggested_platforms": ["TikTok (VI)"],
        })
    return [i["id"] for i in keep]


def test_full_run_then_rerun(env, monkeypatch):
    bare = env.tmp / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", "-b", "main", str(bare)], check=True)
    monkeypatch.setenv("AA_STATE_REMOTE", str(bare))

    st = state_io.pull()
    assert st["first_run"]
    out = run_pipeline.collect(offline=True, now=NOW)
    assert out["failed_sources"] == []
    kept = fake_claude(env)
    assert verify_quotes.verify_all(common.OfflineHttp())["verbatim"] == 3
    for iid in kept:
        run_pipeline.set_verification(iid, "Verified", 1, [])
    fin = run_pipeline.finalize()
    assert fin["analysed"] == 3 and fin["in_brief"] == 3
    brief = read_json(env.data / "brief_input.json")
    assert brief["items"][0]["verification_status"] == "Verified"
    write_json(env.data / "ideas_written.json", {"written": kept})       # Sheets step
    state_io.main(["mark", "ideas_written"])
    res = state_io.commit()
    assert res["pushed_to"] == "state"
    log = (env.state / "run_log.jsonl").read_text().splitlines()
    assert len(log) == 1 and '"status": "Success"' in log[0]

    # Second run the same day: nothing is new any more (all processed), sponsor register unchanged.
    st2 = state_io.pull()
    assert st2["run_id"].endswith("rerun1") and not st2["first_run"]
    out2 = run_pipeline.collect(offline=True, now=NOW)
    assert out2["counts"]["new"] == 0
    assert any("unchanged" in n for n in out2["notes"])
    state_io.commit()


def test_failed_sheets_write_is_retried_next_run(env, monkeypatch):
    bare = env.tmp / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", "-b", "main", str(bare)], check=True)
    monkeypatch.setenv("AA_STATE_REMOTE", str(bare))
    state_io.pull()
    run_pipeline.collect(offline=True, now=NOW)
    kept = fake_claude(env)
    # Sheets write failed: nothing written -> commit marks only triage-dropped items
    state_io.commit()
    state_io.pull()
    out = run_pipeline.collect(offline=True, now=NOW)
    new_ids = {i["id"] for i in read_json(env.data / "new_items.json")}
    assert out["counts"]["new"] == len(kept) and new_ids == set(kept)
