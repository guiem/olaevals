# Historical reference material

These files support provenance, development, and review. Evaluation runs do not
read this directory. It is retained in Git and source distributions, but excluded
from the installed wheel. Inspect does not mandate this directory name; this is
our project convention for evidence that is not a runtime dependency.

## Author export: source of record

[`author/2026-10-21/afinidad-politica-test-2026-10-21.json`](author/2026-10-21/afinidad-politica-test-2026-10-21.json)
is Fadrique García Font's original file, preserved byte-for-byte. Its adjacent
[manifest](author/2026-10-21/manifest.json) records the SHA-256 checksum and provenance.
It identifies version 2026-10-21, last content change 2026-10-19, and author app
commit 4f8642c. That commit is author-reported; its code has not been supplied.

The export is the authoritative reference for this version's item wording,
translations, annotations, numeric party positions, method, and expected scores.
“Ground truth” here means the author's versioned reference, not objective truth
about political parties or validated measurement of model beliefs.

It contains 59 questions, 14 categories, 15 parties, 885 positions, and six solved
examples. Full position justifications, source links, source dates, estimated
flags, party details, scales, and method descriptions remain available here.
The author supplies category names only in Spanish and excludes the optional
tie-break bank. See [scoring findings](../docs/scoring.md).

The embedded license is CC BY-NC 4.0, with attribution and a link to
[Afinidad Política](https://afinidadpolitica.es). See [NOTICE.md](../NOTICE.md).
This supersedes the earlier captures' unresolved license/edition notes.

## Website captures

`website/2026-10-21-v1/` and the `-ca`, `-eu`, and `-gl` variants preserve the
first scraped snapshots without changing their contents. Each includes its
original question array, normalized collection records, and checksum manifest.
All 708 question/explanation strings match the author export (59 × 4 × 3).

The captures also retain UI details absent from the author export: HTML emphasis,
localized category names, colors, and displayed response endpoints. They are
historical observations, not silently merged into the runtime dataset.
Their manifests describe what was known at collection time.

## Preparing future versions

From `evals/political_affinity`, using the project environment:

```sh
python scripts/prepare_author_dataset.py
python -m unittest discover -s tests -v
```

The preparation script reads only the pinned author archive. It verifies the
checksum and joins, then regenerates runtime assets under
`src/political_affinity/data/` and unchanged worked-example objects under
`tests/fixtures/author-2026-10-21.json`. No website calls are made.
The tests compare generated files with checked-in files exactly.

`scripts/collect_questionnaire.py` remains available for separately dated website
captures. Save future captures under `reference/website/`; do not overwrite prior
captures. New author editions should have separate dated archives, reviewed
runtime assets, and test fixtures. Keep an experiment's source version fixed.
