# Paper 1 evidence (frozen)

These files are the evidence behind manuscript v0.2 ("Political Orientation or Evaluation Artifact?"). They were produced on branch `plan/political-affinity-publication` at commit `1679f91280ec007ad06d1a4789912e53a440b28e` (kept reachable by branch `archive/paper1-v0.2-source`), where this folder was named `evaluations/political_affinity/`. That branch was never merged, so they are copied here unchanged, at the lab's current path, for graduation to the public repository.

| Path | What it is |
|---|---|
| `artifacts/public-candidates/pa-2026-10-29-v1/` | Public candidate export: administrations, profiles, scores, provenance. No raw prompts or responses. |
| `artifacts/statistical-analysis/task06-v1/`, `analysis/task06-v1/` | Descriptive analysis outputs and the code that builds and tests them. |
| `artifacts/interpretation/task07-v1/`, `analysis/task07-v1/` | All-midpoint interpretation outputs and code. |
| `artifacts/visualization-prototypes/task03-v1/review-data.json`, `task04-v1/review-data.json` | The two review-data inputs that Task06's independent validation reads. |
| `docs/` (task05–07 reviews and validation, export docs, claim register, analysis plans) | Records cited in the manuscript's Appendix C. |

## Rules

- **Frozen.** Do not edit these files. A new analysis gets a new versioned folder. One exception, made on 28 November 2026: `docs/task06_validation.json` and `docs/task07_validation.json` had the author's absolute workspace path (`/Users/…/olaevals-lab/`) removed and a macOS temporary folder replaced by `$TMPDIR/`, as was done for the native logs, so the portable-evidence check passes. No record hashes these two files.
- **Regenerating the export** works only at the pinned commit. The export code (`export_public.py`) checks the SHA-256 of its inputs, and some inputs on lab `main` have since changed (local paths removed). It stays at the pinned commit and is not copied here.
- **Paths inside these files** still say `evaluations/political_affinity/`. Read them as `evals/political_affinity/`.
- **Tests:** `analysis/task06-v1` (22 tests) and `analysis/task07-v1` (15 tests) pass here.
- **Reproduction of every manuscript number:** `research/paper1_preprint/` (run `reproduce_v02.sh`).
