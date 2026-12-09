"""Weighted total score and priority. Claude gives the 6 sub-scores; this file does the maths.

    python -m scripts.score            score every data/analysis/*.json -> data/scored.json
"""
from __future__ import annotations

import json
import sys

from . import common
from .common import read_json, write_json

CRITERIA = ("audience", "timeliness", "educational", "conversion", "engagement", "ease")


class ScoreError(ValueError):
    pass


def validate_scores(scores: dict) -> dict[str, float]:
    out = {}
    for c in CRITERIA:
        if c not in scores:
            raise ScoreError(f"missing score '{c}'")
        v = scores[c]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 10:
            raise ScoreError(f"score '{c}' must be a number 0-10, got {v!r}")
        out[c] = float(v)
    return out


def total_score(scores: dict, weights: dict) -> float:
    s = validate_scores(scores)
    return round(sum(weights[c] * s[c] for c in CRITERIA) * 10, 1)


def priority_for(category: str, source_priority: str, legal_status: str | None, total: float, rules: dict) -> str:
    crit = rules.get("critical", {})
    if (category in crit.get("categories", [])
            and source_priority in crit.get("source_priorities", [])
            and (legal_status in crit.get("legal_statuses", []))
            and total >= crit.get("min_score", 0)):
        return "Critical"
    if total >= rules.get("high", {}).get("min_score", 101):
        return "High"
    if total >= rules.get("medium", {}).get("min_score", 101):
        return "Medium"
    return "Low"


def score_analysis(analysis: dict, item: dict, cfg: dict) -> dict:
    total = total_score(analysis.get("scores", {}), cfg["weights"])
    legal = (analysis.get("immigration") or {}).get("legal_status")
    category = analysis.get("category") or item.get("category", "Content Idea")
    return {
        "total": total,
        "priority": priority_for(category, item.get("default_priority", "Medium"), legal, total, cfg["priority"]),
    }


def score_all() -> dict:
    cfg = common.load_scoring()
    items = {i["id"]: i for i in read_json(common.DATA_DIR / "new_items.json", []) or []}
    scored, errors = [], []
    for path in sorted((common.DATA_DIR / "analysis").glob("*.json")):
        analysis = read_json(path)
        iid = analysis.get("id", path.stem)
        item = items.get(iid, {})
        try:
            result = score_analysis(analysis, item, cfg)
        except ScoreError as exc:
            errors.append({"id": iid, "error": str(exc)})
            continue
        scored.append({**analysis, **result, "item": item})
    scored.sort(key=lambda a: a["total"], reverse=True)
    write_json(common.DATA_DIR / "scored.json", scored)
    return {"scored": len(scored), "errors": errors}


if __name__ == "__main__":
    out = score_all()
    print(json.dumps(out, indent=2))
    sys.exit(1 if out["errors"] and not out["scored"] else 0)
