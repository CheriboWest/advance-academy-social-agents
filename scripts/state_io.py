"""Persist state between runs on a dedicated git branch (default `state`).

Every scheduled run starts on a fresh machine, so the branch is the only memory.
state/ is a separate shallow clone of that branch (gitignored in the main checkout).

    python -m scripts.state_io pull [--dry-run]     start a run: clean data/, clone state, write run_status
    python -m scripts.state_io commit [--dry-run] [--health-only]
                                                     apply staged updates, commit, push; ends the run
    python -m scripts.state_io mark <flag>           set a run_status flag (ideas_written, sheets_failed, calendar_failed, failed, ...)
    python -m scripts.state_io status                print run_status.json

Nothing else (and never Claude directly) pushes: the push target is fixed to the state branch.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import common
from .common import iso, local_today, read_json, utc_now, write_json
from .dedupe import prune_seen

ACTIVE_MARKER = ".run_active"
GIT_ENV = {
    "GIT_AUTHOR_NAME": "Advance Academy Agent",
    "GIT_AUTHOR_EMAIL": "agent@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "Advance Academy Agent",
    "GIT_COMMITTER_EMAIL": "agent@users.noreply.github.com",
    "GIT_TERMINAL_PROMPT": "0",
}
PERMISSION_HINTS = ("403", "denied", "not allowed", "forbidden", "protected", "permission")


class StateError(RuntimeError):
    pass


# ---------------------------------------------------------------- paths
def data_dir() -> Path:
    return common.DATA_DIR


def state_dir() -> Path:
    return common.STATE_DIR


def run_status_path() -> Path:
    return data_dir() / "run_status.json"


def load_status() -> dict:
    return read_json(run_status_path(), {}) or {}


def save_status(status: dict) -> None:
    write_json(run_status_path(), status)


# ---------------------------------------------------------------- git helpers
def git(args: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    env = {**os.environ, **GIT_ENV}
    proc = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise StateError(f"git {' '.join(args)} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc


def remote_url() -> str:
    override = os.environ.get("AA_STATE_REMOTE")
    if override:
        return override
    return git(["remote", "get-url", "origin"], cwd=common.ROOT).stdout.strip()


def remote_has_branch(url: str, branch: str) -> bool:
    ref = f"refs/heads/{branch}"
    proc = git(["ls-remote", url, ref], check=False)
    if proc.returncode != 0:
        raise StateError(f"cannot reach state remote: {proc.stderr.strip()}")
    # ls-remote patterns match on path suffix (`state` also matches `claude/state`): compare exactly
    return any(line.split("\t")[-1] == ref for line in proc.stdout.splitlines())


# ---------------------------------------------------------------- pull
def clean_data_dir() -> None:
    d = data_dir()
    if d.exists():
        shutil.rmtree(d)
    (d / "raw").mkdir(parents=True)
    (d / "analysis").mkdir()


def pull(dry_run: bool = False) -> dict:
    settings = common.load_settings()
    clean_data_dir()
    url = remote_url()
    primary, fallback = settings["state_branch"], settings.get("state_branch_fallback")
    sd = state_dir()
    if sd.exists():
        shutil.rmtree(sd)

    branch, existed = primary, True
    if remote_has_branch(url, primary):
        branch = primary
    elif fallback and remote_has_branch(url, fallback):
        branch = fallback
    else:
        existed = False

    if existed:
        git(["clone", "--quiet", "--depth", "1", "--single-branch", "--branch", branch, url, str(sd)])
    else:
        sd.mkdir(parents=True)
        git(["init", "--quiet", "-b", branch], cwd=sd)
        git(["remote", "add", "origin", url], cwd=sd)
        (sd / "README.md").write_text(
            "# Agent state\n\nWritten by `scripts/state_io.py` on every daily run. Do not edit by hand.\n",
            encoding="utf-8")

    last = read_json(sd / "last_run.json", {}) or {}
    today = local_today(settings.get("timezone", "Europe/London"))
    run_id = today
    if str(last.get("run_id", "")).startswith(today):
        n = int(last.get("rerun", 0)) + 1
        run_id = f"{today}-rerun{n}"

    status = {
        "run_id": run_id,
        "rerun": int(run_id.rsplit("rerun", 1)[1]) if "rerun" in run_id else 0,
        "mode": "dry-run" if dry_run else "live",
        "started_at": iso(utc_now()),
        "state_branch": branch,
        "state_existed": existed,
        "first_run": not existed or not (sd / "seen_items.json").exists(),
        "state_pulled": True,
        "collected": False,
        "ideas_written": False,
        "state_pushed": False,
        "warnings": [],
    }
    save_status(status)
    (data_dir() / ACTIVE_MARKER).write_text(status["mode"], encoding="utf-8")
    return status


# ---------------------------------------------------------------- commit
def _processed_ids() -> dict[str, dict]:
    """Ids that are done: dropped by triage, or written to the Ideas sheet."""
    items = {i["id"]: i for i in read_json(data_dir() / "new_items.json", []) or []}
    done: dict[str, dict] = {}
    triage = read_json(data_dir() / "triage.json", {}) or {}
    for entry in triage.get("drop", []):
        iid = entry["id"] if isinstance(entry, dict) else entry
        done[iid] = {"outcome": "dropped"}
    written = read_json(data_dir() / "ideas_written.json", {}) or {}
    for iid in written.get("written", []):
        done[iid] = {"outcome": "written"}
    now = iso(utc_now())
    for iid, rec in done.items():
        it = items.get(iid, {})
        rec.update({"first_seen": now, "source": it.get("source"), "url": it.get("url")})
    return done


def apply_updates(health_only: bool) -> list[str]:
    """Copy staged updates from data/ into state/. Returns a list of changed files."""
    settings = common.load_settings()
    sd, dd = state_dir(), data_dir()
    changed = []

    health = read_json(dd / "state_updates" / "source_health.json")
    if health is not None:
        write_json(sd / "source_health.json", health)
        changed.append("source_health.json")

    if not health_only:
        seen = read_json(sd / "seen_items.json", {}) or {}
        new = _processed_ids()
        for iid, rec in new.items():
            seen.setdefault(iid, rec)
        seen = prune_seen(seen, utc_now(), settings.get("seen_retention_days", 120))
        write_json(sd / "seen_items.json", seen)
        changed.append(f"seen_items.json (+{len(new)})")

        staged = dd / "state_updates" / "sponsors"
        if (staged / "workers.tsv").exists():
            (sd / "sponsors").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(staged / "workers.tsv", sd / "sponsors" / "workers.tsv")
            shutil.copyfile(staged / "meta.json", sd / "sponsors" / "meta.json")
            changed.append("sponsors/")

    status = load_status()
    report = read_json(dd / "run_report.json", {}) or {}
    write_json(sd / "last_run.json", {
        "run_id": status.get("run_id"), "rerun": status.get("rerun", 0), "mode": status.get("mode"),
        "finished_at": iso(utc_now()), "health_only": health_only,
        "counts": report.get("counts", {}), "failed_sources": report.get("failed_sources", []),
    })
    changed.append("last_run.json")
    append_run_log(sd / "run_log.jsonl", run_log_entry(dd, status, report, health_only))
    changed.append("run_log.jsonl")
    return changed


def run_log_entry(dd: Path, status: dict, report: dict, health_only: bool) -> dict:
    """One line per run (replaces a log table in the review sheet)."""
    scored = read_json(dd / "scored.json", []) or []
    written = (read_json(dd / "ideas_written.json", {}) or {}).get("written", [])
    content = (read_json(dd / "calendar_written.json", {}) or {}).get("written", [])
    failed_sources = report.get("failed_sources", [])
    if status.get("failed") or health_only:
        outcome = "Failed"
    elif failed_sources or len(written) < len(scored):
        outcome = "Partial"
    else:
        outcome = "Success"
    now = utc_now()
    started = status.get("started_at")
    try:
        duration = round((now - datetime.fromisoformat(started.replace("Z", "+00:00"))).total_seconds())
    except (AttributeError, ValueError):
        duration = None
    counts = report.get("counts", {})
    return {"run_id": status.get("run_id"), "mode": status.get("mode"), "status": outcome,
            "finished_at": iso(now), "duration_s": duration, "fetched": counts.get("fetched"),
            "new": counts.get("new"), "analysed": len(scored), "written": len(written),
            "content_packages": len(content),
            "failed_sources": failed_sources,
            "errors": list(status.get("notes") or []) + list(status.get("warnings") or [])}


def append_run_log(path: Path, entry: dict, keep: int = 400) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines.append(json.dumps(entry, ensure_ascii=False))
    path.write_text("\n".join(lines[-keep:]) + "\n", encoding="utf-8")


def push(sd: Path, branch: str, fallback: str | None, attempts: int = 4) -> tuple[str, list[str]]:
    """Push HEAD to the state branch with retry; on a permission refusal try the fallback branch."""
    warnings: list[str] = []
    targets = [branch] + ([fallback] if fallback and fallback != branch else [])
    for target in targets:
        delay = 2
        for attempt in range(1, attempts + 1):
            proc = git(["push", "--quiet", "origin", f"HEAD:refs/heads/{target}"], cwd=sd, check=False)
            if proc.returncode == 0:
                if target != branch:
                    warnings.append(f"push to '{branch}' was refused; state saved on '{target}' instead. "
                                    f"Set state_branch: {target} in config/settings.yaml.")
                return target, warnings
            err = proc.stderr.lower()
            if any(h in err for h in PERMISSION_HINTS):
                warnings.append(f"push to '{target}' refused: {proc.stderr.strip()[:200]}")
                break
            if attempt < attempts:
                time.sleep(delay)
                delay *= 2
        else:
            raise StateError(f"push to '{target}' failed after {attempts} attempts: {proc.stderr.strip()}")
    raise StateError("could not push state: " + " | ".join(warnings))


def commit(dry_run: bool = False, health_only: bool = False) -> dict:
    status = load_status()
    if not status.get("state_pulled"):
        raise StateError("no active run: run `python -m scripts.state_io pull` first")
    dry_run = dry_run or status.get("mode") == "dry-run"
    result: dict = {"dry_run": dry_run, "health_only": health_only}

    if dry_run:
        result["would_mark_processed"] = len(_processed_ids())
        result["would_update_sponsors"] = (data_dir() / "state_updates" / "sponsors" / "workers.tsv").exists()
        status["state_pushed"] = False
    else:
        settings = common.load_settings()
        sd = state_dir()
        result["changed"] = apply_updates(health_only)
        git(["add", "-A"], cwd=sd)
        if git(["status", "--porcelain"], cwd=sd).stdout.strip():
            git(["commit", "--quiet", "-m", f"state: run {status['run_id']}"
                 + (" (health only)" if health_only else "")], cwd=sd)
        target, warnings = push(sd, status.get("state_branch", settings["state_branch"]),
                                settings.get("state_branch_fallback"))
        status["state_branch"] = target
        status["warnings"] = status.get("warnings", []) + warnings
        status["state_pushed"] = True
        result["pushed_to"] = target
        result["warnings"] = warnings

    status["finished_at"] = iso(utc_now())
    status["health_only"] = health_only
    save_status(status)
    marker = data_dir() / ACTIVE_MARKER
    if marker.exists():
        marker.unlink()
    return result


# ---------------------------------------------------------------- cli
ALLOWED_FLAGS = {"ideas_written", "sheets_failed", "calendar_failed", "brief_sent", "failed"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="state_io")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pull")
    p.add_argument("--dry-run", action="store_true")
    c = sub.add_parser("commit")
    c.add_argument("--dry-run", action="store_true")
    c.add_argument("--health-only", action="store_true")
    m = sub.add_parser("mark")
    m.add_argument("flag", choices=sorted(ALLOWED_FLAGS))
    m.add_argument("--note", default="")
    sub.add_parser("status")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "pull":
            out = pull(dry_run=args.dry_run)
        elif args.cmd == "commit":
            out = commit(dry_run=args.dry_run, health_only=args.health_only)
        elif args.cmd == "mark":
            status = load_status()
            status[args.flag] = True
            if args.note:
                status.setdefault("notes", []).append(f"{args.flag}: {args.note}")
            save_status(status)
            out = {args.flag: True}
        else:
            out = load_status()
    except StateError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
