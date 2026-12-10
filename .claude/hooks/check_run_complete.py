#!/usr/bin/env python3
"""Stop hook: a daily run may not end silently.

Only acts when a run was started in this checkout (data/run_status.json exists). Dev sessions
without a run are never affected.

Blocks the stop (exit 2, instructions on stderr) when:
  A. data/.run_active still exists  -> state was never committed (`state_io commit` not run);
  B. a live run finished but the Agent Log row was neither written nor reported as failed.

If the hook already blocked once (`stop_hook_active`), it lets the session end, so a broken
Sheets connector can never cause an endless loop; the problem is recorded in run_status.json.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".")
    data = project / "data"
    status_path = data / "run_status.json"
    if not status_path.exists():
        sys.exit(0)
    try:
        status = json.loads(status_path.read_text(encoding="utf-8"))
    except ValueError:
        status = {}

    problems = []
    if (data / ".run_active").exists():
        problems.append(
            "the run is still active: state was not committed. Finish the brief, write the Agent Log, then run "
            "`python -m scripts.state_io commit` (use `--health-only` on the failure path, `--dry-run` in dry-run).")
    elif status.get("mode") == "live" and not (status.get("agent_log_written") or status.get("agent_log_failed")):
        problems.append(
            "the Agent Log row was not written. Write it (sheets-sync skill, procedure D) and run "
            "`python -m scripts.state_io mark agent_log_written`; if Google Sheets is unavailable, say so at the top of "
            "the final message and run `python -m scripts.state_io mark agent_log_failed --note \"<error>\"`.")

    if not problems:
        sys.exit(0)

    if payload.get("stop_hook_active"):
        status.setdefault("warnings", []).append("Stop hook: session ended with unfinished run: " + " | ".join(problems))
        status_path.write_text(json.dumps(status, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        sys.exit(0)

    print("Run not complete: " + " ".join(problems)
          + " Never end silently: if something failed, follow the Failure path in the daily-run skill.",
          file=sys.stderr)
    sys.exit(2)


if __name__ == "__main__":
    main()
