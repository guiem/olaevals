# Runtime data

These prepared files ship with the Python package. They are the only dataset
assets read by evaluation loading and reference scoring. They require neither
network access nor the historical `reference/` directory.

| File | Runtime purpose |
| --- | --- |
| `questions_es.jsonl`, `questions_ca.jsonl`, `questions_eu.jsonl`, `questions_gl.jsonl` | 59 records per language, loaded with Inspect's `json_dataset`. |
| `scoring.json` | Numeric party positions and weights, compass axes/directions, party order, and ballot regions. |
| `manifest.json` | Version, source checksum/path, transformations, data license, counts, and runtime file checksums. |

Every JSONL row uses Inspect's native `id`, `input`, and `metadata` fields.
`input` is the exact statement. There is no target political answer. Metadata
retains source item ID, display order, language, category IDs/slugs, explanations,
version, attribution, and license. Source IDs are not consecutive. Join languages
and scoring positions by `source_question_id`, not display order.

Both explanations remain available as metadata: “¿Qué significa esto?” and
“¿Sigue sin quedar claro?”. The default loader does not show them to the model.
The source provides category names only in Spanish, recorded as
`section_language=es`. Runtime files do not borrow UI details from website captures.

`scoring.json` contains only the fields the scorer or ballot selection needs.
Full citations, justifications, estimated flags, party biographies, and method
prose are retained in the historical author export. Reference expected scores
live in test fixtures, never in the model input or runtime scoring data.

Regenerate these files with `scripts/prepare_author_dataset.py` from the project
root. Do not edit them by hand. See `reference/README.md` in the repository for
historical evidence and provenance, and the distribution's `NOTICE.md` for the
data license. Runtime asset checksums are verified before loading.
