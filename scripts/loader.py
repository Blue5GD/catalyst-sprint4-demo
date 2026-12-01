"""
Data loader for the Y/CS Catalyst Sprint 4 Demo.

Reads Yale CourseTable public catalog snapshots (read-only) from
`coursetable/api/static/` and groups sections across all 53 seasons
by `same_course_id`, keeping any course with at least one Yale College (YC)
listing.

The demo ships with prebuilt `data/courses.json`, so these paths are only
needed when rebuilding from CourseTable snapshots.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

# This repo lives on its own; CourseTable catalogs are an optional rebuild input.
_HOME = Path.home()
_CANDIDATE_STATIC_DIRS = (
    # Explicit override: COURSETABLE_STATIC=/path/to/coursetable/api/static
    Path(os.environ["COURSETABLE_STATIC"]) if os.environ.get("COURSETABLE_STATIC") else None,
    # Sibling layout (older Course-Table-System workspace)
    Path(__file__).resolve().parents[2] / "coursetable" / "api" / "static",
    # Common local clone location on this machine
    _HOME / "Documents" / "VScode" / "Course-Table-System" / "coursetable" / "api" / "static",
)


def resolve_static_dir(static_dir: Path | str | None = None) -> Path:
    """Return the CourseTable `api/static` directory used for rebuilds."""
    if static_dir is not None:
        return Path(static_dir).expanduser().resolve()

    for candidate in _CANDIDATE_STATIC_DIRS:
        if candidate is None:
            continue
        candidate = candidate.expanduser()
        if candidate.is_dir() and (candidate / "seasons.json").is_file():
            return candidate.resolve()

    # Fall back to the sibling-layout path so error messages stay clear.
    return (Path(__file__).resolve().parents[2] / "coursetable" / "api" / "static").resolve()


STATIC_DIR = resolve_static_dir()
SEASONS_PATH = STATIC_DIR / "seasons.json"
CATALOGS_DIR = STATIC_DIR / "catalogs" / "public"


def configure_static_dir(static_dir: Path | str | None = None) -> Path:
    """Point the loader at a CourseTable static directory (used by rebuild CLI)."""
    global STATIC_DIR, SEASONS_PATH, CATALOGS_DIR
    STATIC_DIR = resolve_static_dir(static_dir)
    SEASONS_PATH = STATIC_DIR / "seasons.json"
    CATALOGS_DIR = STATIC_DIR / "catalogs" / "public"
    return STATIC_DIR


def season_term_code(season: str) -> str:
    """Return the 2-digit term suffix: '01' (Spring), '02' (Summer), '03' (Fall)."""
    return season[4:6]


def is_regular_season(season: str) -> bool:
    """Return True if season is Fall ('03') or Spring ('01')."""
    return season_term_code(season) in ("01", "03")


def is_summer_season(season: str) -> bool:
    """Return True if season is Summer ('02')."""
    return season_term_code(season) == "02"


def format_season_label(season: str) -> str:
    """Convert '202701' -> 'Spring 2027', '202603' -> 'Fall 2026', '202502' -> 'Summer 2025'."""
    year = season[:4]
    term = season_term_code(season)
    term_name = {"01": "Spring", "02": "Summer", "03": "Fall"}.get(term, term)
    return f"{term_name} {year}"


def make_desc_snippet(description: str | None, max_len: int = 240) -> str:
    """Create a clean, whitespace-normalized ~240-char snippet for courses.json."""
    if not description:
        return ""
    cleaned = re.sub(r"\s+", " ", description).strip()
    if len(cleaned) <= max_len:
        return cleaned
    # Cut at the last space before max_len - 1 so we don't chop a word in half
    cut = cleaned[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{cut}…"


def load_seasons(seasons_path: Path = SEASONS_PATH) -> list[str]:
    """Load all season codes sorted oldest-to-newest (e.g. '200903' .. '202701')."""
    with seasons_path.open("r", encoding="utf-8") as f:
        seasons: list[str] = json.load(f)
    return sorted(seasons)


def load_all_courses(
    seasons_path: Path = SEASONS_PATH,
    catalogs_dir: Path = CATALOGS_DIR,
    verbose: bool = True,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Load and group all Yale College (YC) courses across all catalog snapshots.

    Returns:
        (courses, all_seasons_sorted)
        Each course dict contains:
            id, title, description, desc, codes, hist_codes, subjects,
            seasons, summer, first_seen, last_offered, s27
    """
    all_seasons = load_seasons(seasons_path)
    cancelled_skipped = 0
    total_sections_read = 0

    # Accumulator per same_course_id
    grouped: dict[int, dict[str, Any]] = {}

    for season in all_seasons:
        catalog_file = catalogs_dir / f"{season}.json"
        if not catalog_file.exists():
            if verbose:
                print(f"[loader] Warning: missing catalog file {catalog_file}")
            continue

        with catalog_file.open("r", encoding="utf-8") as f:
            sections: list[dict[str, Any]] = json.load(f)

        total_sections_read += len(sections)

        for sec in sections:
            extra_info = sec.get("extra_info")
            if isinstance(extra_info, str) and "CANCELLED" in extra_info.upper():
                cancelled_skipped += 1
                continue

            cid = sec.get("same_course_id")
            if cid is None:
                continue
            cid = int(cid)

            entry = grouped.get(cid)
            if entry is None:
                entry = {
                    "id": cid,
                    "has_yc": False,
                    "title": "",
                    "description": "",
                    "regular_seasons": set(),
                    "summer_seasons": set(),
                    # Track listings per season so we can separate latest vs historical codes
                    "season_listings": {},  # season -> list of (course_code, subject, school)
                    "all_yc_subjects": set(),
                }
                grouped[cid] = entry

            # Record season offering (deduplicated via set)
            if is_regular_season(season):
                entry["regular_seasons"].add(season)
            elif is_summer_season(season):
                entry["summer_seasons"].add(season)

            # Since we iterate oldest-to-newest, overwriting with non-empty values
            # naturally keeps the latest non-empty title and description.
            title = (sec.get("title") or "").strip()
            if title:
                entry["title"] = title

            desc = (sec.get("description") or "").strip()
            if desc:
                entry["description"] = desc

            listings = sec.get("listings") or []
            s_list = entry["season_listings"].setdefault(season, [])
            for lst in listings:
                school = (lst.get("school") or "").strip()
                code = (lst.get("course_code") or "").strip()
                subject = (lst.get("subject") or "").strip()
                if school == "YC":
                    entry["has_yc"] = True
                    if subject:
                        entry["all_yc_subjects"].add(subject)
                if code:
                    s_list.append((code, subject, school))

    if verbose:
        print(
            f"[loader] Read {total_sections_read:,} sections across {len(all_seasons)} seasons; "
            f"skipped {cancelled_skipped:,} CANCELLED sections."
        )

    # Filter to courses with at least one YC listing and build final records
    courses: list[dict[str, Any]] = []
    for entry in grouped.values():
        if not entry["has_yc"]:
            continue

        regular = sorted(entry["regular_seasons"])
        summer = sorted(entry["summer_seasons"])
        all_offered = sorted(entry["regular_seasons"] | entry["summer_seasons"])
        if not all_offered:
            continue

        first_seen = all_offered[0]
        last_offered = all_offered[-1]

        # Latest season's codes (prefer YC listings first, then alphabetical).
        # If the very latest season has no course_codes in its listings, fall back
        # to the most recent season that does.
        code_season = last_offered
        for s in reversed(all_offered):
            if entry["season_listings"].get(s):
                code_season = s
                break

        latest_listings = entry["season_listings"].get(code_season, [])
        yc_codes_latest = sorted({c for c, _, sch in latest_listings if sch == "YC"})
        other_codes_latest = sorted(
            {c for c, _, sch in latest_listings if sch != "YC" and c not in yc_codes_latest}
        )
        codes = yc_codes_latest + other_codes_latest
        codes_set = set(codes)

        # Historical codes from earlier seasons not in latest codes
        hist_codes_set: set[str] = set()
        for s, lsts in entry["season_listings"].items():
            if s == code_season:
                continue
            for c, _, _ in lsts:
                if c not in codes_set:
                    hist_codes_set.add(c)
        hist_codes = sorted(hist_codes_set)

        # Subjects from latest season + all YC subjects
        latest_subjects = {subj for _, subj, _ in latest_listings if subj}
        subjects = sorted(latest_subjects | entry["all_yc_subjects"])

        full_desc = entry["description"]
        courses.append(
            {
                "id": entry["id"],
                "title": entry["title"],
                "description": full_desc,
                "desc": make_desc_snippet(full_desc, max_len=240),
                "codes": codes,
                "hist_codes": hist_codes,
                "subjects": subjects,
                "seasons": regular,
                "summer": summer,
                "first_seen": first_seen,
                "last_offered": last_offered,
                "s27": "202701" in entry["regular_seasons"] or "202701" in entry["summer_seasons"],
            }
        )

    # Deterministic ordering by primary code then id
    before_dedup = len(courses)
    courses = _merge_duplicate_courses(courses)
    if verbose:
        print(
            f"[loader] Deduplicated {before_dedup:,} -> {len(courses):,} YC courses "
            f"(merged {before_dedup - len(courses):,} duplicate records)."
        )
    courses.sort(key=lambda c: (c["codes"][0] if c["codes"] else "", c["id"]))
    return courses, all_seasons


def normalize_title(title: str) -> str:
    """Normalize a course title for deduplication (lowercase, alphanumeric + single spaces)."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", title.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _merge_duplicate_courses(courses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Merge duplicate `same_course_id` records that represent the exact same course.

    Two records are merged if they share:
      - the same (primary_subject, normalized_title), OR
      - an identical (course_code, normalized_title).
    """
    n = len(courses)
    if n <= 1:
        return courses

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    seen_subj_title: dict[tuple[str, str], int] = {}
    seen_code_title: dict[tuple[str, str], int] = {}

    for i, c in enumerate(courses):
        nt = normalize_title(c["title"])
        if not nt:
            continue

        codes = c["codes"]
        primary_subject = (
            codes[0].split()[0]
            if codes and codes[0].split()
            else (c["subjects"][0] if c["subjects"] else "")
        )
        if primary_subject:
            key = (primary_subject, nt)
            if key in seen_subj_title:
                union(seen_subj_title[key], i)
            else:
                seen_subj_title[key] = i

        for code in codes:
            ckey = (code, nt)
            if ckey in seen_code_title:
                union(seen_code_title[ckey], i)
            else:
                seen_code_title[ckey] = i

    groups: dict[int, list[dict[str, Any]]] = {}
    for i, c in enumerate(courses):
        groups.setdefault(find(i), []).append(c)

    merged: list[dict[str, Any]] = []
    for group in groups.values():
        if len(group) == 1:
            merged.append(group[0])
            continue

        # Canonical record: most recently offered; break ties by richest history, then lowest id
        group_sorted = sorted(
            group,
            key=lambda c: (
                c["last_offered"],
                len(c["seasons"]) + len(c["summer"]),
                bool(c["description"]),
                -c["id"],
            ),
            reverse=True,
        )
        canonical = group_sorted[0]

        all_regular = sorted({s for c in group for s in c["seasons"]})
        all_summer = sorted({s for c in group for s in c["summer"]})
        all_offered = sorted(set(all_regular) | set(all_summer))

        # Most recent record's codes/title, and most recent non-empty description
        codes = list(canonical["codes"])
        codes_set = set(codes)
        title = canonical["title"]
        description = next((c["description"] for c in group_sorted if c["description"]), "")

        # Collect all older/other codes into hist_codes (excluding current codes)
        hist_codes_set: set[str] = set()
        for c in group:
            for code in c["codes"]:
                if code not in codes_set:
                    hist_codes_set.add(code)
            for code in c["hist_codes"]:
                if code not in codes_set:
                    hist_codes_set.add(code)

        subjects = sorted({subj for c in group for subj in c["subjects"]})

        merged.append(
            {
                "id": canonical["id"],
                "title": title,
                "description": description,
                "desc": make_desc_snippet(description, max_len=240),
                "codes": codes,
                "hist_codes": sorted(hist_codes_set),
                "subjects": subjects,
                "seasons": all_regular,
                "summer": all_summer,
                "first_seen": all_offered[0],
                "last_offered": all_offered[-1],
                "s27": "202701" in all_offered,
            }
        )

    return merged


def slice_course_before_season(
    course: dict[str, Any],
    max_season: str,
) -> dict[str, Any] | None:
    """
    Return a copy of `course` containing only offerings on or before `max_season`.
    Returns None if the course had no offerings on or before `max_season`.

    Useful for historical backtesting so the classifier only sees data
    available up to `max_season`.
    """
    reg = [s for s in course["seasons"] if s <= max_season]
    summ = [s for s in course["summer"] if s <= max_season]
    if not reg and not summ:
        return None

    all_off = sorted(set(reg) | set(summ))
    sliced = dict(course)
    sliced["seasons"] = reg
    sliced["summer"] = summ
    sliced["first_seen"] = all_off[0]
    sliced["last_offered"] = all_off[-1]
    sliced["s27"] = "202701" in all_off
    return sliced


def load_courses_up_to(
    all_courses: list[dict[str, Any]],
    max_season: str,
) -> list[dict[str, Any]]:
    """Return all courses sliced to offerings on or before `max_season`."""
    result: list[dict[str, Any]] = []
    for c in all_courses:
        sliced = slice_course_before_season(c, max_season)
        if sliced is not None:
            result.append(sliced)
    return result
