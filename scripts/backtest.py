"""
Historical backtesting engine for the Y/CS Catalyst Sprint 4 Demo.

Evaluates the course-pattern classifier with zero future leakage:
  1. Rolling historical backtest across past Spring cutoffs (201901..202401),
     measuring 1-year and 2-year return rates per risk tier.
  2. Final out-of-sample check: classify using data strictly through Fall 2026
     (202603) and test against the real Spring 2027 (202701) catalog.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Allow running both as `python3 catalyst-sprint4-demo/scripts/backtest.py`
# and via `from backtest import run_backtest` when `scripts/` is on sys.path.
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from classifier import classify_course, season_to_ay
from loader import load_all_courses, slice_course_before_season

DEMO_ROOT = SCRIPTS_DIR.parent
DEFAULT_OUTPUT_PATH = DEMO_ROOT / "data" / "backtest.json"

RISK_TIERS = [
    "Low risk",
    "New Class",
    "Potential Risk",
    "Appears stopped",
]

DEFAULT_ROLLING_CUTOFFS = [
    "201901",
    "202001",
    "202101",
    "202201",
    "202301",
    "202401",
]

SPRING_MATCHING_TERMS = {"Spring only", "Spring-heavy", "Both"}


def _safe_rate(num: int, den: int) -> float:
    return round(num / den, 4) if den > 0 else 0.0


def _build_tier_summary(tier: str, return_rate: float, total: int) -> str:
    pct = round(return_rate * 100)
    if tier == "Low risk":
        return (
            f"{pct}% of Low risk courses returned within 2 academic years "
            f"in historical backtests (n={total:,})."
        )
    if tier == "New Class":
        return (
            f"{pct}% of New Class courses returned within 2 academic years "
            f"in historical backtests (n={total:,})."
        )
    if tier == "Potential Risk":
        return (
            f"{pct}% of Potential Risk courses returned within 2 academic years "
            f"in historical backtests (n={total:,})."
        )
    if tier == "Appears stopped":
        return (
            f"Only {pct}% of 'Appears stopped' courses returned "
            f"within 2 academic years (n={total:,})."
        )
    return (
        f"{pct}% of {tier} courses returned within 2 academic years "
        f"in historical backtests (n={total:,})."
    )


def run_backtest(
    all_courses: list[dict[str, Any]],
    all_seasons: list[str],
    output_path: Path | str | None = DEFAULT_OUTPUT_PATH,
    rolling_cutoffs: list[str] | None = None,
    verbose: bool = True,
) -> dict[str, Any]:
    """
    Run the rolling historical backtest and the Spring 2027 out-of-sample check.

    Args:
        all_courses: Full list of course dicts from `loader.load_all_courses()`.
        all_seasons: Sorted list of all season codes from `loader.load_seasons()`.
        output_path: Optional path to write `backtest.json`. Pass None to skip writing.
        rolling_cutoffs: Optional list of Spring cutoff season codes.
        verbose: Print progress and summary table if True.

    Returns:
        The backtest results dictionary (also written to `output_path` if provided).
    """
    seasons_set = set(all_seasons)
    max_ay = max(season_to_ay(s) for s in all_seasons) if all_seasons else 2027

    # Keep only cutoffs present in the snapshot that have >= 2 full future AYs
    candidate_cutoffs = rolling_cutoffs or DEFAULT_ROLLING_CUTOFFS
    valid_cutoffs = [
        c for c in candidate_cutoffs
        if c in seasons_set and (season_to_ay(c) + 2) <= max_ay
    ]

    # Pre-extract all offered seasons per course for fast future-window checks
    course_all_seasons: list[list[str]] = [
        sorted(set(c["seasons"]) | set(c["summer"]))
        for c in all_courses
    ]

    # 1. Rolling Historical Backtest
    rolling_counts: dict[str, dict[str, int]] = {
        tier: {"total": 0, "returned_next_1y": 0, "returned_next_2y": 0}
        for tier in RISK_TIERS
    }

    for cutoff in valid_cutoffs:
        cutoff_ay = season_to_ay(cutoff)
        next_1y_ays = {cutoff_ay + 1}
        next_2y_ays = {cutoff_ay + 1, cutoff_ay + 2}

        for course, all_off in zip(all_courses, course_all_seasons):
            sliced = slice_course_before_season(course, cutoff)
            if sliced is None:
                continue

            result = classify_course(
                sliced["seasons"],
                sliced["summer"],
                latest_season=cutoff,
            )
            tier = result["risk"]
            bucket = rolling_counts.setdefault(
                tier, {"total": 0, "returned_next_1y": 0, "returned_next_2y": 0}
            )
            bucket["total"] += 1

            # Check offerings strictly AFTER cutoff
            future_ays = {season_to_ay(s) for s in all_off if s > cutoff}
            if future_ays & next_1y_ays:
                bucket["returned_next_1y"] += 1
            if future_ays & next_2y_ays:
                bucket["returned_next_2y"] += 1

    rolling_tiers: dict[str, dict[str, Any]] = {}
    for tier in RISK_TIERS:
        counts = rolling_counts[tier]
        total = counts["total"]
        r2 = counts["returned_next_2y"]
        r1 = counts["returned_next_1y"]
        rate_2y = _safe_rate(r2, total)
        rate_1y = _safe_rate(r1, total)
        rolling_tiers[tier] = {
            "total": total,
            "returned_next_2y": r2,
            "return_rate": rate_2y,
            "returned_next_1y": r1,
            "return_rate_1y": rate_1y,
            "summary": _build_tier_summary(tier, rate_2y, total),
        }

    # 2. Final Out-of-Sample Check: classify through Fall 2026 (202603),
    #    test against Spring 2027 (202701) with zero leakage.
    s27_cutoff = "202603"
    s27_target = "202701"
    s27_counts: dict[str, dict[str, int]] = {
        tier: {
            "total": 0,
            "appeared_s27": 0,
            "spring_matching_total": 0,
            "spring_matching_appeared": 0,
        }
        for tier in RISK_TIERS
    }

    for course, all_off in zip(all_courses, course_all_seasons):
        sliced = slice_course_before_season(course, s27_cutoff)
        if sliced is None:
            continue

        result = classify_course(
            sliced["seasons"],
            sliced["summer"],
            latest_season=s27_cutoff,
        )
        tier = result["risk"]
        bucket = s27_counts.setdefault(
            tier,
            {
                "total": 0,
                "appeared_s27": 0,
                "spring_matching_total": 0,
                "spring_matching_appeared": 0,
            },
        )
        appeared = s27_target in all_off
        is_spring_matching = result["term"] in SPRING_MATCHING_TERMS

        bucket["total"] += 1
        if appeared:
            bucket["appeared_s27"] += 1
        if is_spring_matching:
            bucket["spring_matching_total"] += 1
            if appeared:
                bucket["spring_matching_appeared"] += 1

    s27_tiers: dict[str, dict[str, Any]] = {}
    for tier in RISK_TIERS:
        c = s27_counts[tier]
        s27_tiers[tier] = {
            "total": c["total"],
            "appeared_s27": c["appeared_s27"],
            "rate": _safe_rate(c["appeared_s27"], c["total"]),
            "spring_matching_total": c["spring_matching_total"],
            "spring_matching_appeared": c["spring_matching_appeared"],
            "spring_matching_rate": _safe_rate(
                c["spring_matching_appeared"], c["spring_matching_total"]
            ),
        }

    payload: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "methodology": (
            f"Rolling historical backtest across {len(valid_cutoffs)} Spring cutoffs "
            f"({valid_cutoffs[0]}–{valid_cutoffs[-1]}). At each cutoff, every course is "
            "classified using only offerings on or before that season (zero future leakage), "
            "then checked for whether it returned within the next 1 or 2 academic years. "
            "The Spring 2027 check classifies courses using only data through Fall 2026 "
            "(202603) and compares against the real Spring 2027 (202701) catalog."
        ),
        "rolling": {
            "horizon_years": 2,
            "cutoffs": valid_cutoffs,
            "tiers": rolling_tiers,
        },
        "spring_2027_check": {
            "cutoff_season": s27_cutoff,
            "target_season": s27_target,
            "tiers": s27_tiers,
        },
    }

    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        if verbose:
            print(f"[backtest] Wrote {out}")

    if verbose:
        print("\n=== Rolling Historical Backtest (cutoffs:", ", ".join(valid_cutoffs), ") ===")
        for tier in RISK_TIERS:
            t = rolling_tiers[tier]
            print(
                f"  {tier:<28} 2y: {t['return_rate']*100:5.1f}% "
                f"({t['returned_next_2y']:>5}/{t['total']:<5}) | "
                f"1y: {t['return_rate_1y']*100:5.1f}%"
            )
        print("\n=== Spring 2027 Out-of-Sample Check (cutoff: 202603 -> target: 202701) ===")
        for tier in RISK_TIERS:
            s = s27_tiers[tier]
            print(
                f"  {tier:<28} all: {s['rate']*100:5.1f}% "
                f"({s['appeared_s27']:>4}/{s['total']:<5}) | "
                f"spring-matching: {s['spring_matching_rate']*100:5.1f}% "
                f"({s['spring_matching_appeared']:>4}/{s['spring_matching_total']:<5})"
            )

    return payload


if __name__ == "__main__":
    courses, seasons = load_all_courses(verbose=True)
    run_backtest(courses, seasons, output_path=DEFAULT_OUTPUT_PATH, verbose=True)
