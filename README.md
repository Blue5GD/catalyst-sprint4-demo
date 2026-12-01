# Yale Course Offering Patterns & Risk

Standalone **Y/CS Catalyst Sprint 4** demo. It helps Yale students see how reliably a Yale College course has been offered over time, what risk tier it falls into, and which courses look similar by description.

This is **not** an official CourseTable feature. It uses a frozen public CourseTable catalog snapshot (Fall 2009 – Spring 2027; Spring 2027 is preliminary).

## What you can do

- Search by current or historical course codes (for example `CPSC 366` → `CPSC 3660`)
- Filter by risk tier, term pattern, and department
- Open a course card with frequency, confidence, evidence, summer notes, and similar courses
- Expand a historical backtest summary that checks how often each risk tier actually returned

## Quick start (view the demo)

No build step. From this folder:

```bash
python -m http.server 8000
```

Then open [http://localhost:8000](http://localhost:8000).

You can also open `index.html` through any static host (GitHub Pages works; `.nojekyll` is included).

## Project layout

| Path | What it is |
| --- | --- |
| `index.html`, `styles.css`, `app.js` | Static frontend |
| `data/courses.json` | Prebuilt catalog + classifications + similar courses |
| `data/backtest.json` | Historical accuracy summary for the risk tiers |
| `scripts/` | Optional Python pipeline to rebuild the JSON files |

## Risk tiers (plain English)

- **Low risk** — strong recurring pattern (every year / most years)
- **New Class** — first seen in the last 1–2 academic years
- **Potential Risk** — irregular, rare, or returning after a long gap
- **Appears stopped** — not in Spring 2027 and missing for 3+ academic years

## Rebuild the data (optional)

The checked-in JSON is enough for the demo. Rebuild only if you have a local CourseTable clone with public catalog snapshots.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Point at CourseTable's static catalogs, then rebuild
export COURSETABLE_STATIC="/path/to/coursetable/api/static"
python scripts/build_data.py
```

Useful flags:

- `--static-dir /path/to/coursetable/api/static`
- `--skip-embeddings` — keep existing similar-course lists
- `--skip-backtest` — skip rewriting `data/backtest.json`

On this machine, the loader also auto-finds:

`~/Documents/VScode/Course-Table-System/coursetable/api/static`

## Notes

- Similar courses were precomputed with `sentence-transformers` (`all-MiniLM-L6-v2`)
- Cross-listings and generic titles (senior essay, directed reading, etc.) are filtered out of recommendations
- Summer offerings are tracked separately from Fall/Spring pattern logic
