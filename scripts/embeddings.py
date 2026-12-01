"""
Description-embedding similar-course recommender for the Y/CS Catalyst Sprint 4 Demo.

Encodes each Yale College course's `"{title}. {description}"` using
`sentence-transformers` (`all-MiniLM-L6-v2`), L2-normalizes embeddings, and
computes the top-5 most similar courses via batched cosine similarity while
filtering out self-matches, cross-listed courses (current or historical codes),
and generic administrative course titles.
"""

from __future__ import annotations

import re
import time
from typing import Any

import numpy as np

DEFAULT_MODEL = "all-MiniLM-L6-v2"

# Generic / administrative course title patterns to exclude from recommendations.
_GENERIC_PHRASE_RE = re.compile(
    r"\b("
    r"directed reading|directed research|"
    r"independent study|independent research|individual study|"
    r"senior essay|senior thesis|senior project|"
    r"special investigations|reading course|reading and research|"
    r"doctoral|dissertation|internship"
    r")\b",
    re.IGNORECASE,
)

# Titles starting or ending with "tutorial(s)" (e.g. "Senior Tutorial", "Tutorial in ...")
_GENERIC_TUTORIAL_RE = re.compile(r"^(tutorials?\b)|(\btutorials?)$", re.IGNORECASE)

# Generic standalone colloquium titles (avoids filtering topical colloquiums)
_GENERIC_COLLOQUIUM_RE = re.compile(
    r"^(senior|junior|graduate|research|department|departmental|faculty|major|honors|thesis|essay|capstone)?\s*colloquium$",
    re.IGNORECASE,
)


def is_generic_title(title: str) -> bool:
    """Return True if a course title is empty or a generic administrative title."""
    cleaned = (title or "").strip()
    if not cleaned:
        return True
    if _GENERIC_PHRASE_RE.search(cleaned):
        return True
    if _GENERIC_TUTORIAL_RE.search(cleaned):
        return True
    if _GENERIC_COLLOQUIUM_RE.match(cleaned):
        return True
    return False


def _build_course_text(course: dict[str, Any]) -> str:
    title = (course.get("title") or "").strip()
    desc = (course.get("description") or "").strip()
    if title and desc:
        return f"{title}. {desc}"
    return title or desc


def compute_similar_courses(
    raw_courses: list[dict[str, Any]],
    top_k: int = 5,
    model_name: str = DEFAULT_MODEL,
    batch_size: int = 1024,
    verbose: bool = True,
) -> dict[int, list[dict[str, Any]]]:
    """
    Compute top-K similar courses for every course in `raw_courses`.

    Returns:
        Mapping of `same_course_id` -> list of up to `top_k` dicts:
        `{"id": int, "code": str, "title": str, "score": float}`
    """
    from sentence_transformers import SentenceTransformer

    n = len(raw_courses)
    if n == 0:
        return {}

    t0 = time.perf_counter()
    texts = [_build_course_text(c) for c in raw_courses]

    if verbose:
        print(f"[embeddings] Loading model '{model_name}' and encoding {n:,} courses...")

    model = SentenceTransformer(model_name, device="cpu")
    embeddings = model.encode(
        texts,
        batch_size=128,
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    embeddings = np.asarray(embeddings, dtype=np.float32)

    t_enc = time.perf_counter() - t0
    if verbose:
        print(f"[embeddings] Encoded {n:,} courses in {t_enc:.1f}s (shape={embeddings.shape}).")

    # Precompute metadata arrays for fast filtering
    ids = [int(c["id"]) for c in raw_courses]
    titles = [(c.get("title") or "").strip() for c in raw_courses]
    primary_codes = [
        (c["codes"][0] if c.get("codes") else (c["hist_codes"][0] if c.get("hist_codes") else ""))
        for c in raw_courses
    ]
    all_codes = [
        set(c.get("codes") or ()) | set(c.get("hist_codes") or ())
        for c in raw_courses
    ]
    generic_mask = np.array([is_generic_title(t) for t in titles], dtype=bool)
    if verbose:
        print(f"[embeddings] Marked {int(generic_mask.sum()):,} generic/administrative titles as excluded candidates.")

    t_sim_start = time.perf_counter()
    similar_map: dict[int, list[dict[str, Any]]] = {}
    cand_pool = min(n, max(64, top_k * 12))

    for start in range(0, n, batch_size):
        end = min(start + batch_size, n)
        # Cosine similarity since embeddings are L2-normalized
        sims = embeddings[start:end] @ embeddings.T

        for row_idx in range(end - start):
            i = start + row_idx
            row = sims[row_idx]
            src_id = ids[i]
            src_codes = all_codes[i]

            # Fast partial top-k selection
            if cand_pool < n:
                part_idx = np.argpartition(-row, cand_pool - 1)[:cand_pool]
                ordered_idx = part_idx[np.argsort(-row[part_idx])]
            else:
                ordered_idx = np.argsort(-row)

            recs: list[dict[str, Any]] = []
            for j in ordered_idx:
                j_int = int(j)
                if j_int == i or ids[j_int] == src_id:
                    continue
                if generic_mask[j_int]:
                    continue
                if src_codes and (src_codes & all_codes[j_int]):
                    continue
                recs.append(
                    {
                        "id": ids[j_int],
                        "code": primary_codes[j_int],
                        "title": titles[j_int],
                        "score": round(float(row[j_int]), 3),
                    }
                )
                if len(recs) == top_k:
                    break

            # Fallback to full sort if the candidate pool didn't yield enough valid matches
            if len(recs) < top_k and cand_pool < n:
                seen = {r["id"] for r in recs}
                for j in np.argsort(-row):
                    j_int = int(j)
                    if j_int == i or ids[j_int] == src_id or ids[j_int] in seen:
                        continue
                    if generic_mask[j_int]:
                        continue
                    if src_codes and (src_codes & all_codes[j_int]):
                        continue
                    recs.append(
                        {
                            "id": ids[j_int],
                            "code": primary_codes[j_int],
                            "title": titles[j_int],
                            "score": round(float(row[j_int]), 3),
                        }
                    )
                    seen.add(ids[j_int])
                    if len(recs) == top_k:
                        break

            similar_map[src_id] = recs

    t_sim = time.perf_counter() - t_sim_start
    if verbose:
        print(f"[embeddings] Computed top-{top_k} neighbors in {t_sim:.1f}s (total {time.perf_counter() - t0:.1f}s).")

    return similar_map


def populate_similar_courses(
    output_courses: list[dict[str, Any]],
    raw_courses: list[dict[str, Any]],
    top_k: int = 5,
    model_name: str = DEFAULT_MODEL,
    verbose: bool = True,
) -> None:
    """Attach `similar` recommendations in-place to each entry in `output_courses`."""
    similar_map = compute_similar_courses(
        raw_courses=raw_courses,
        top_k=top_k,
        model_name=model_name,
        verbose=verbose,
    )
    for course in output_courses:
        course["similar"] = similar_map.get(int(course["id"]), [])
