"""
Pure, reusable course-pattern classifier for the Y/CS Catalyst Sprint 4 Demo.

Classifies each course along four dimensions:
  - Set A: Term pattern (`term`)
  - Set B: Frequency (`freq`)
  - Set C: Confidence (`conf`)
  - Risk Tier (`risk`)

Plus a plain-English `evidence` string and optional `summer_note`.
"""

from __future__ import annotations

from typing import Any


def season_to_ay(season: str) -> int:
    """
    Map a CourseTable season code to its Yale academic year (labeled by Spring year).

    Examples:
      - '202603' (Fall 2026)   -> 2027 (AY 2026-27)
      - '202701' (Spring 2027) -> 2027 (AY 2026-27)
      - '202502' (Summer 2025) -> 2025
    """
    year = int(season[:4])
    term = season[4:6]
    return year + 1 if term == "03" else year


def format_season_short(season: str) -> str:
    """Convert '202701' -> 'Spring 2027', '202603' -> 'Fall 2026', '202502' -> 'Summer 2025'."""
    year = season[:4]
    term = season[4:6]
    name = {"01": "Spring", "02": "Summer", "03": "Fall"}.get(term, term)
    return f"{name} {year}"


def _build_summer_note(summer_seasons: list[str], has_regular: bool) -> str:
    if not summer_seasons:
        return ""
    n = len(summer_seasons)
    last_label = format_season_short(summer_seasons[-1])
    times_str = "1 time" if n == 1 else f"{n} times"
    prefix = "Also offered in Summer" if has_regular else "Offered in Summer"
    return f"{prefix} ({times_str}, last {last_label})"


def _classify_term(
    regular_seasons: list[str],
    summer_seasons: list[str],
) -> str:
    """Classify Set A (Term pattern)."""
    if len(summer_seasons) > len(regular_seasons):
        return "Summer-mainly"

    n_reg = len(regular_seasons)
    if n_reg == 0:
        return "Summer-mainly"

    falls = [s for s in regular_seasons if s[4:6] == "03"]
    springs = [s for s in regular_seasons if s[4:6] == "01"]
    n_fall = len(falls)
    n_spring = len(springs)

    # Check for "Switched pattern":
    # Requires >= 4 regular offerings spanning >= 4 distinct academic years
    reg_ays = sorted({season_to_ay(s) for s in regular_seasons})
    if n_reg >= 4 and (reg_ays[-1] - reg_ays[0] + 1) >= 4:
        # Split offerings into an earlier period and a recent period (last 4 AYs,
        # or second half of active span if span is 4-6 AYs)
        span = reg_ays[-1] - reg_ays[0] + 1
        recent_len = 4 if span >= 8 else max(2, span // 2)
        split_ay = reg_ays[-1] - recent_len + 1

        early = [s for s in regular_seasons if season_to_ay(s) < split_ay]
        recent = [s for s in regular_seasons if season_to_ay(s) >= split_ay]

        if len(early) >= 2 and len(recent) >= 2:
            early_fall_ratio = sum(1 for s in early if s[4:6] == "03") / len(early)
            recent_fall_ratio = sum(1 for s in recent if s[4:6] == "03") / len(recent)

            # Clear flip between Fall-dominant and Spring-dominant
            if abs(early_fall_ratio - recent_fall_ratio) >= 0.55:
                return "Switched pattern"

            # Shifted from strictly one term (>= 3 offerings) to balanced Both (or vice versa)
            early_strict_single = (early_fall_ratio in (0.0, 1.0)) and len(early) >= 3
            recent_strict_single = (recent_fall_ratio in (0.0, 1.0)) and len(recent) >= 3
            early_both = 0.30 <= early_fall_ratio <= 0.70 and len(early) >= 3
            recent_both = 0.30 <= recent_fall_ratio <= 0.70 and len(recent) >= 3

            if (early_strict_single and recent_both) or (early_both and recent_strict_single):
                return "Switched pattern"

    fall_ratio = n_fall / n_reg
    spring_ratio = n_spring / n_reg

    if n_spring == 0 or (fall_ratio >= 0.95 and n_spring <= 1 and n_reg >= 8):
        return "Fall only"
    if n_fall == 0 or (spring_ratio >= 0.95 and n_fall <= 1 and n_reg >= 8):
        return "Spring only"
    if fall_ratio >= 0.70:
        return "Fall-heavy"
    if spring_ratio >= 0.70:
        return "Spring-heavy"
    return "Both"


def _is_every_other_year(offered_ays: list[int]) -> bool:
    """
    Return True ONLY when a course literally alternates years:
    at least 3 offered academic years in the window, with gaps between
    consecutive offered years predominantly equal to 2.
    """
    if len(offered_ays) < 3:
        return False
    gaps = [offered_ays[i + 1] - offered_ays[i] for i in range(len(offered_ays) - 1)]
    twos = sum(1 for g in gaps if g == 2)
    ones = sum(1 for g in gaps if g == 1)
    max_gap = max(gaps)
    return (twos / len(gaps) >= 0.60) and (twos > ones) and (max_gap <= 3)


def _classify_frequency(
    regular_seasons: list[str],
    summer_seasons: list[str],
    latest_ay: int,
    is_listed_in_target: bool,
) -> tuple[str, dict[str, Any]]:
    """
    Classify Set B (Frequency) over the course's active window (capped at 8 AYs).
    Returns (freq, stats_dict) where stats_dict helps build the evidence line.
    """
    # Edge case: summer-only course (no regular offerings)
    if not regular_seasons:
        summ_ays = sorted({season_to_ay(s) for s in summer_seasons})
        last_ay = summ_ays[-1]
        first_ay = summ_ays[0]
        window_start = max(first_ay, latest_ay - 7)
        window_len = max(1, latest_ay - window_start + 1)
        in_win = [ay for ay in summ_ays if ay >= window_start]
        stats = {
            "summer_only": True,
            "window_start": window_start,
            "window_len": window_len,
            "offered_ays_in_window": in_win,
            "returning_gap": None,
            "last_ay": last_ay,
        }
        if not is_listed_in_target and (latest_ay - last_ay) >= 3:
            return "Appears stopped", stats
        if window_len >= 4 and len(in_win) <= 2:
            return "Rare", stats
        if len(in_win) == window_len:
            return "Every year", stats
        if len(in_win) / window_len >= 0.70:
            return "Most years", stats
        if _is_every_other_year(in_win):
            return "Every other year", stats
        return "Occasional", stats

    all_reg_ays = sorted({season_to_ay(s) for s in regular_seasons})
    first_reg_ay = all_reg_ays[0]
    last_reg_ay = all_reg_ays[-1]

    window_start = max(first_reg_ay, latest_ay - 7)
    window_len = max(1, latest_ay - window_start + 1)
    offered_ays_in_window = [ay for ay in all_reg_ays if ay >= window_start]
    num_in_window = len(offered_ays_in_window)

    # Check if returning in the current academic year after a 3+ academic year gap
    returning_gap: int | None = None
    if last_reg_ay == latest_ay and len(all_reg_ays) >= 2:
        prev_ay = all_reg_ays[-2]
        gap = last_reg_ay - prev_ay
        if gap >= 3:
            returning_gap = gap

    stats = {
        "summer_only": False,
        "window_start": window_start,
        "window_len": window_len,
        "offered_ays_in_window": offered_ays_in_window,
        "returning_gap": returning_gap,
        "last_ay": last_reg_ay,
        "all_reg_ays": all_reg_ays,
    }

    # 1. Appears stopped: ONLY when not listed in target AND gap >= 3 AYs
    if not is_listed_in_target and (latest_ay - last_reg_ay) >= 3:
        return "Appears stopped", stats

    # 2. Rare: returning after a 3+ year gap, OR 1-2 offerings in a >= 4 AY window
    if returning_gap is not None:
        return "Rare", stats
    if window_len >= 4 and num_in_window <= 2:
        return "Rare", stats

    # 3. Every year
    if num_in_window == window_len:
        return "Every year", stats

    # 4. Most years (>= 70% of AYs in active window)
    if num_in_window / window_len >= 0.70:
        return "Most years", stats

    # 5. Every other year (strict alternation)
    if _is_every_other_year(offered_ays_in_window):
        return "Every other year", stats

    # 6. Occasional
    return "Occasional", stats


def _build_evidence(
    regular_seasons: list[str],
    summer_seasons: list[str],
    term: str,
    freq: str,
    latest_season: str,
    stats: dict[str, Any],
) -> str:
    """Generate a natural, plain-English evidence summary."""
    if stats.get("summer_only"):
        n = len(summer_seasons)
        if n == 1:
            return f"Offered once in {format_season_short(summer_seasons[0])}"
        return (
            f"Offered {n} summers from {format_season_short(summer_seasons[0])} "
            f"to {format_season_short(summer_seasons[-1])}"
        )

    n_reg = len(regular_seasons)
    returning_gap = stats.get("returning_gap")

    # Special case: returning after a long gap
    if returning_gap is not None:
        if n_reg <= 3:
            labels = ", ".join(format_season_short(s) for s in regular_seasons)
            return f"Offered {n_reg} times ({labels}) — returning after a {returning_gap}-year gap"
        return (
            f"Offered {n_reg} times since {format_season_short(regular_seasons[0])} "
            f"— returning after a {returning_gap}-year gap"
        )

    # Special case: very few offerings (1-2)
    if n_reg == 1:
        return f"Offered once ({format_season_short(regular_seasons[0])})"
    if n_reg == 2:
        return (
            f"Offered 2 times ({format_season_short(regular_seasons[0])}, "
            f"{format_season_short(regular_seasons[1])})"
        )

    # Special case: Appears stopped
    if freq == "Appears stopped":
        return (
            f"Last offered in {format_season_short(regular_seasons[-1])} "
            f"({n_reg} regular offerings since {format_season_short(regular_seasons[0])})"
        )

    window_start = stats["window_start"]
    window_len = stats["window_len"]
    offered_in_win: list[int] = stats["offered_ays_in_window"]
    num_in_win = len(offered_in_win)
    latest_ay = season_to_ay(latest_season)

    # Find missed academic years in the active window (if 1-2 missed, name them!)
    all_win_ays = list(range(window_start, latest_ay + 1))
    missed_ays = [ay for ay in all_win_ays if ay not in set(offered_in_win)]

    if term == "Spring only":
        base = f"Offered {num_in_win}/{window_len} springs since {window_start}"
        if 1 <= len(missed_ays) <= 2:
            missed_str = ", ".join(f"Spring {ay}" for ay in missed_ays)
            return f"{base} (missed {missed_str})"
        return base

    if term == "Fall only":
        # Fall of AY Y is calendar year Y-1
        start_fall_year = window_start - 1
        base = f"Offered {num_in_win}/{window_len} falls since {start_fall_year}"
        if 1 <= len(missed_ays) <= 2:
            missed_str = ", ".join(f"Fall {ay - 1}" for ay in missed_ays)
            return f"{base} (missed {missed_str})"
        return base

    # General regular course
    start_label = f"Fall {window_start - 1}"
    base = f"Offered in {num_in_win} of {window_len} academic years since {start_label}"
    if 1 <= len(missed_ays) <= 2:
        missed_str = ", ".join(f"AY {ay - 1}-{str(ay)[2:]}" for ay in missed_ays)
        return f"{base} (missed {missed_str})"
    return base


def classify_course(
    regular_seasons: list[str],
    summer_seasons: list[str],
    latest_season: str = "202701",
    is_listed_in_target: bool | None = None,
) -> dict[str, str]:
    """
    Classify a course's historical offering pattern.

    Args:
        regular_seasons: Sorted list of Fall ('03') and Spring ('01') season codes.
        summer_seasons: Sorted list of Summer ('02') season codes.
        latest_season: Reference latest season (default '202701').
        is_listed_in_target: Whether the course is listed in `latest_season`.
            Defaults to `(latest_season in regular_seasons)`.

    Returns:
        dict with keys: `term`, `freq`, `conf`, `risk`, `evidence`, `summer_note`.
    """
    reg = sorted(regular_seasons)
    summ = sorted(summer_seasons)

    if is_listed_in_target is None:
        is_listed_in_target = latest_season in reg

    latest_ay = season_to_ay(latest_season)

    # Set A: Term pattern
    term = _classify_term(reg, summ)

    # Set B: Frequency
    freq, stats = _classify_frequency(reg, summ, latest_ay, is_listed_in_target)

    # Set C: Confidence
    total_regular = len(reg)
    n_offerings = total_regular if reg else len(summ)
    if n_offerings < 3:
        conf = "Not enough history"
    elif total_regular >= 3 and freq in ("Every year", "Most years"):
        conf = "Strong pattern"
    elif term != "Switched pattern" and freq in ("Every year", "Most years", "Every other year"):
        conf = "Strong pattern"
    else:
        conf = "Unclear pattern"

    # Risk Tier — STRICT evaluation order
    all_offered = reg if reg else summ
    first_ay = season_to_ay(all_offered[0]) if all_offered else latest_ay

    if (not is_listed_in_target) and freq == "Appears stopped":
        risk = "Appears stopped"
    elif conf == "Strong pattern" and freq in ("Every year", "Most years"):
        risk = "Low risk"
    elif total_regular < 3 and (latest_ay - first_ay) <= 1:
        risk = "New Class"
    else:
        risk = "Potential Risk"

    evidence = _build_evidence(reg, summ, term, freq, latest_season, stats)
    summer_note = _build_summer_note(summ, has_regular=bool(reg))

    return {
        "term": term,
        "freq": freq,
        "conf": conf,
        "risk": risk,
        "evidence": evidence,
        "summer_note": summer_note,
    }
