"""
Build script for the Y/CS Catalyst Sprint 4 Demo.

Loads all 53 Yale CourseTable catalog snapshots, classifies every Yale College
course, and writes `catalyst-sprint4-demo/data/courses.json`.

Optional hooks (`--skip-embeddings`, `--skip-backtest`) are wired in so the
embeddings and backtest modules can plug in cleanly.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
from pathlib import Path
from typing import Any

from classifier import classify_course
from loader import (
    configure_static_dir,
    format_season_label,
    is_regular_season,
    load_all_courses,
)

DEMO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = DEMO_ROOT / "data"
COURSES_JSON_PATH = DATA_DIR / "courses.json"

SNAPSHOT_DATE = "2026-11-30"
LATEST_SEASON = "202701"
PRELIMINARY_NOTE = "Spring 2027 catalog is preliminary and subject to change."


def build_courses_dataset(
    latest_season: str = LATEST_SEASON,
    verbose: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Build the full `courses.json` payload and return (payload, raw_courses).
    `raw_courses` retains the full `description` string for downstream embeddings.
    """
    raw_courses, all_seasons = load_all_courses(verbose=verbose)
    all_regular_seasons = [s for s in all_seasons if is_regular_season(s)]

    output_courses: list[dict[str, Any]] = []
    for c in raw_courses:
        classification = classify_course(
            regular_seasons=c["seasons"],
            summer_seasons=c["summer"],
            latest_season=latest_season,
            is_listed_in_target=(latest_season in c["seasons"]),
        )
        output_courses.append(
            {
                "id": c["id"],
                "title": c["title"],
                "codes": c["codes"],
                "hist_codes": c["hist_codes"],
                "subjects": c["subjects"],
                "first_seen": c["first_seen"],
                "last_offered": c["last_offered"],
                "s27": c["s27"],
                "seasons": c["seasons"],
                "summer": c["summer"],
                "term": classification["term"],
                "freq": classification["freq"],
                "conf": classification["conf"],
                "risk": classification["risk"],
                "evidence": classification["evidence"],
                "summer_note": classification["summer_note"],
                "desc": c["desc"],
                "similar": [],
            }
        )

    spring_2027_count = sum(1 for c in output_courses if c["s27"])
    payload = {
        "meta": {
            "snapshot_date": SNAPSHOT_DATE,
            "latest_season": latest_season,
            "latest_season_label": format_season_label(latest_season),
            "preliminary_note": PRELIMINARY_NOTE,
            "earliest_season": all_seasons[0] if all_seasons else "",
            "total_courses": len(output_courses),
            "spring_2027_count": spring_2027_count,
            "all_regular_seasons": all_regular_seasons,
        },
        "courses": output_courses,
    }
    return payload, raw_courses


def print_summary(payload: dict[str, Any], output_path: Path) -> None:
    """Print verification stats and spot-check examples."""
    meta = payload["meta"]
    courses = payload["courses"]

    print("\n=== Dataset Summary ===")
    print(f"Total YC courses:   {meta['total_courses']:,}")
    print(f"Spring 2027 count:  {meta['spring_2027_count']:,}")
    raw_bytes = output_path.read_bytes()
    size_mb = len(raw_bytes) / (1024 * 1024)
    gzip_mb = len(gzip.compress(raw_bytes, compresslevel=6)) / (1024 * 1024)
    print(f"Output file:        {output_path} ({size_mb:.2f} MB raw, {gzip_mb:.2f} MB gzipped)")

    for label, key in [
        ("Risk Tier", "risk"),
        ("Term Pattern", "term"),
        ("Frequency", "freq"),
        ("Confidence", "conf"),
    ]:
        counts = collections.Counter(c[key] for c in courses)
        print(f"\n--- {label} ---")
        for val, cnt in counts.most_common():
            pct = 100.0 * cnt / len(courses)
            print(f"  {val:28s}: {cnt:6,d} ({pct:5.1f}%)")

    # Spot-check CPSC 3660
    print("\n=== Spot-Check: CPSC 3660 ===")
    cpsc_3660 = [
        c for c in courses if "CPSC 3660" in c["codes"] or "CPSC 366" in c["hist_codes"]
    ]
    for c in cpsc_3660:
        print(json.dumps(c, indent=2))

    # Example 1: Newly created course (New Class)
    new_ex = next(
        (
            c
            for c in courses
            if c["s27"]
            and c["first_seen"] == "202701"
            and c["risk"] == "New Class"
        ),
        None,
    )
    print("\n=== Example: Newly Created Course (New Class) ===")
    print(json.dumps(new_ex, indent=2) if new_ex else "None found")

    # Example 2: Stopped course (Appears stopped)
    stopped_ex = next(
        (
            c
            for c in courses
            if c["risk"] == "Appears stopped" and len(c["seasons"]) >= 5
        ),
        None,
    )
    print("\n=== Example: Stopped Course ===")
    print(json.dumps(stopped_ex, indent=2) if stopped_ex else "None found")

    # Example 3: Returning rare course (Potential Risk)
    rare_ex = next(
        (
            c
            for c in courses
            if c["risk"] == "Potential Risk" and c["freq"] == "Rare" and len(c["seasons"]) >= 2
        ),
        None,
    )
    print("\n=== Example: Returning Rare Course (Potential Risk) ===")
    print(json.dumps(rare_ex, indent=2) if rare_ex else "None found")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build courses.json for the Y/CS Catalyst Sprint 4 Demo."
    )
    parser.add_argument(
        "--skip-embeddings",
        action="store_true",
        help="Skip computing semantic similarity embeddings.",
    )
    parser.add_argument(
        "--skip-backtest",
        action="store_true",
        help="Skip running historical backtest.",
    )
    parser.add_argument(
        "--static-dir",
        type=Path,
        default=None,
        help=(
            "Path to CourseTable's api/static directory "
            "(or set COURSETABLE_STATIC). Only needed when rebuilding data."
        ),
    )
    args = parser.parse_args()

    if args.static_dir is not None:
        configure_static_dir(args.static_dir)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload, raw_courses = build_courses_dataset(latest_season=LATEST_SEASON, verbose=True)

    # Optional hook: embeddings (plugged in by embeddings.py when available)
    if not args.skip_embeddings:
        try:
            from embeddings import populate_similar_courses  # type: ignore

            populate_similar_courses(payload["courses"], raw_courses)
        except ImportError:
            pass
    elif COURSES_JSON_PATH.exists():
        # Preserve precomputed `similar` course recommendations when skipping embeddings
        with COURSES_JSON_PATH.open("r", encoding="utf-8") as f:
            existing_payload = json.load(f)
        existing_similar = {
            c["id"]: c.get("similar", [])
            for c in existing_payload.get("courses", [])
            if c.get("similar")
        }
        for c in payload["courses"]:
            if c["id"] in existing_similar:
                c["similar"] = existing_similar[c["id"]]

    # Write compact JSON
    with COURSES_JSON_PATH.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))

    # Optional hook: backtest (plugged in by backtest.py when available)
    if not args.skip_backtest:
        try:
            from backtest import run_backtest  # type: ignore
            from loader import load_seasons

            run_backtest(raw_courses, load_seasons(), output_path=DATA_DIR / "backtest.json")
        except ImportError:
            pass

    print_summary(payload, COURSES_JSON_PATH)


if __name__ == "__main__":
    main()
