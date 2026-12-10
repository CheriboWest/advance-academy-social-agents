import subprocess

import pytest

from scripts import state_io
from scripts.common import read_json, write_json


@pytest.fixture
def remote(env, monkeypatch):
    bare = env.tmp / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", "-b", "main", str(bare)], check=True)
    monkeypatch.setenv("AA_STATE_REMOTE", str(bare))
    return bare


def branches(bare):
    out = subprocess.run(["git", "--git-dir", str(bare), "branch", "--format=%(refname:short)"],
                         capture_output=True, text=True, check=True).stdout
    return set(out.split())


def show(bare, branch, path):
    return subprocess.run(["git", "--git-dir", str(bare), "show", f"{branch}:{path}"],
                          capture_output=True, text=True).stdout


def test_first_pull_initialises_and_commit_pushes(env, remote):
    st = state_io.pull()
    assert st["first_run"] and st["mode"] == "live" and st["state_branch"] == "state"
    assert (env.data / ".run_active").exists()
    write_json(env.data / "new_items.json", [{"id": "a", "url": "u", "source": "s"},
                                             {"id": "b", "url": "u2", "source": "s"},
                                             {"id": "c", "url": "u3", "source": "s"}])
    write_json(env.data / "triage.json", {"keep": [{"id": "a"}, {"id": "c"}], "drop": [{"id": "b", "reason": "x"}]})
    write_json(env.data / "ideas_written.json", {"written": ["a"]})
    write_json(env.data / "state_updates" / "source_health.json", {"s": {"consecutive_failures": 0}})
    res = state_io.commit()
    assert res["pushed_to"] == "state"
    assert "state" in branches(remote)
    seen = __import__("json").loads(show(remote, "state", "seen_items.json"))
    assert set(seen) == {"a", "b"}, "c was analysed but not written to the Ideas sheet -> retried tomorrow"
    assert not (env.data / ".run_active").exists()
    assert read_json(env.data / "run_status.json")["state_pushed"] is True


def test_rerun_same_day_gets_new_run_id(env, remote):
    state_io.pull()
    state_io.commit()
    st = state_io.pull()
    assert st["run_id"].endswith("-rerun1") and not st["first_run"]
    state_io.commit()
    assert state_io.pull()["run_id"].endswith("-rerun2")


def test_dry_run_never_pushes(env, remote):
    state_io.pull(dry_run=True)
    write_json(env.data / "triage.json", {"drop": [{"id": "b"}]})
    res = state_io.commit()
    assert res["dry_run"] and res["would_mark_processed"] == 1
    assert branches(remote) == set()
    assert not (env.data / ".run_active").exists()


def test_health_only_skips_seen_and_sponsors(env, remote):
    state_io.pull()
    write_json(env.data / "ideas_written.json", {"written": ["a"]})
    (env.data / "state_updates" / "sponsors").mkdir(parents=True)
    (env.data / "state_updates" / "sponsors" / "workers.tsv").write_text("x\ty\tz\tw\n")
    write_json(env.data / "state_updates" / "sponsors" / "meta.json", {})
    write_json(env.data / "state_updates" / "source_health.json", {"s": {"consecutive_failures": 2}})
    state_io.commit(health_only=True)
    assert show(remote, "state", "seen_items.json") == ""
    assert show(remote, "state", "sponsors/workers.tsv") == ""
    assert "consecutive_failures" in show(remote, "state", "source_health.json")


def test_sponsor_snapshot_moves_into_state(env, remote):
    state_io.pull()
    (env.data / "state_updates" / "sponsors").mkdir(parents=True)
    (env.data / "state_updates" / "sponsors" / "workers.tsv").write_text("A\tB\tC\tD\n")
    write_json(env.data / "state_updates" / "sponsors" / "meta.json", {"csv_url": "x"})
    state_io.commit()
    assert show(remote, "state", "sponsors/workers.tsv") == "A\tB\tC\tD\n"


def test_push_refused_falls_back(env, remote):
    hook = remote / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nwhile read old new ref; do\n"
                    "  if [ \"$ref\" = refs/heads/state ]; then echo 'permission denied for state' >&2; exit 1; fi\n"
                    "done\nexit 0\n")
    hook.chmod(0o755)
    state_io.pull()
    res = state_io.commit()
    assert res["pushed_to"] == "claude/state"
    assert any("refused" in w for w in res["warnings"])
    assert "claude/state" in branches(remote)
    # next run finds the fallback branch
    assert state_io.pull()["state_branch"] == "claude/state"


def test_commit_without_pull_fails(env):
    with pytest.raises(state_io.StateError):
        state_io.commit()


def test_mark_cli(env, remote, capsys):
    state_io.pull()
    assert state_io.main(["mark", "agent_log_written", "--note", "row created"]) == 0
    st = read_json(env.data / "run_status.json")
    assert st["agent_log_written"] is True and st["notes"] == ["agent_log_written: row created"]
