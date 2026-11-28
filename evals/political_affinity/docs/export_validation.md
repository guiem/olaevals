# Task 02 offline export validation

Date: 29 October 2026. Branch: `plan/political-affinity-publication`.
Scope: private candidate implementation and saved-evidence validation only.
No model API calls, experiment reruns, main merge, public data promotion or deployment.

## Task 01 and tracking reconciliation

- Verified migration/inventory/contract commits `5eb3f11` and `450e499` and reran
  their Git-object and score/native inventory checks before implementation.
- Remote branch initially matched `ae4195a320c2431702a29ba675d9bb093b0bbf02`,
  containing both Task 01 commits and the progress-tracking protocol.
- Removed the obsolete unverified-Task-01 warning; checked the seven completed
  Task 01 requirements and Phase0 main inspection. Preserved approved publication
  goals, privacy/scientific review gates and website decisions.
- Corrected one case-sensitive inventory reference to tracked `PERMUTATIONS.json`.
  A source-commit check detected the lowercase path accepted by macOS but absent
  from Git. No questionnaire, permutation or numerical result was changed.

## Implementation and pinned evidence

[Input registry](public-export-inputs-v1.json):1,007 unique immutable artifacts,
including952 native administration archives. Every source is checked against its
SHA256 and the evidence commit's Git blob before processing. Source aliases with
identical bytes have one identity. No ignored local logs, credentials or mutable
ledger is an input. Sources remain private; output paths are opaque source IDs.

[Exporter](../src/political_affinity/export_public.py) and
[schemas](../src/political_affinity/export_schema.py) implement18 CSV tables,
formal CSV-record/JSON schemas, per-repetition chart JSON, explicit memberships,
separate scoring views, provenance, validation/methodology receipts, data dictionary,
manifest and checksums. Missing values remain null. Decimal charges are normalized
exact decimal strings. Existing directories are refused; output is staged atomically.

The numerical scorer, prepared instrument, original prompts, experiment plans,
native archives, source result tables and historical authorities are unchanged.
No execution runner is imported. The E01 original/retrospective distinction and
multilingual original/completion/augmented memberships remain explicit.

The registry documents one unmatched E01 request-finish exception: event38299,
Mistral replicate16, has a local budget failure and no dispatch. Its pinned
inventory cause confirms one `budget_failure`; the exporter labels the logical
record `not_sent`. Any other unmatched finish fails. This does not edit or repair
historical ledger events. The original Kimi start without a finish stays uncertain.

## Automated checks

- **69 passed**:11 exporter tests plus58 existing dataset, administration, scorer,
  instrument, snapshot, task and path tests. This includes all six author fixtures,
  original rounding/geometry, corrupted/missing input rejection, unique IDs,
  model/replicate/order attribution, referenced score agreement, overlapping views,
  incomplete/journal/unstarted records, provider token mappings, exact disclosed
  cost checks, strict JSON schemas, independent payload equality and overwrite refusal.
- **19 passed**: repository synchronization tests.
- Python syntax and source/document whitespace checks pass. The full generated
  candidate diff reports one extra blank line at EOF in data-dictionary.md. This
  is a non-blocking Markdown formatting warning; the immutable candidate was not
  edited and its exact bytes/checksums remain valid. No runtime dependency was added.
- Exporter tests use real committed evidence with sockets denied. Local mock task
  tests use the existing temporary tokenizer/cache setup; they are not experiments.

## Historical freeze failures: separate, non-blocking for export

Targeted `test_protocol`:7 tests,5 passed and2 errors. Both errors are the known
`Protocol freeze checksum mismatch: src/political_affinity/orchestration.py` from
historical execution-source binding. Task 01 had already documented its broader
335-test run with8 failures/34 errors, all historical source/documentary freeze
checks. That broad result is not relabeled as a successful Task 02 test run.

The exporter hashes immutable evidence and the unchanged scorer; it never invokes
historical `verify_protocol`, authorization or collection paths. The independent
exporter checks pass while those historical guards continue to fail closed. No
frozen evidence, source hash, original score or authorization gate was changed to
make a test pass. Historical runner-fixture modernization is separate work.

## Candidate and independent reproduction

Implementation was committed before candidate generation. Code and registry
provenance resolve to a clean immutable source commit. See [usage](export_usage.md)
for the command and all field definitions.

Source implementation commit: `8f1ab4fc5f90fdd9d7d82d342a69b4b2bb232424`.

Private candidate: [pa-2026-10-29-v1](../artifacts/public-candidates/pa-2026-10-29-v1/release-manifest.json).
Generated-at input: `2026-10-29T12:51:29Z`. Python runtime:3.12.6. The candidate is24,237,106 bytes across26 files.

**Both independent CLI processes succeeded. All26 files are byte-identical**, including manifest and checksums; both checksum sets verify. No metadata exclusion was needed. Serialized CSV and frontend JSON pass their formal schemas, and all per-profile coordinates/party-summary values agree between formats. See [full reproduction receipt](export_reproducibility.json).

- Manifest SHA256: `bf837f2d67bd8c8f8208efad8159af6324bb3b4801ea71103e7f9e4a86830e5e`.
- Checksum-file SHA256: `4880b20115f5169e97da4fe3d904b1e0283b3f334d8bdb1234f335d2a836adda`.
- Frontend JSON SHA256: `dd849c320a48ac0a4f60ae6064307549a955f422b250085a1cc1627d392e073b`.

There are957 unique IDs,952 attempted administrations,1,197 profile/view rows,1,631 explicit population memberships,17,955 party rows,1,197 coordinate rows,181 conditions,13 requested-deployment/route records,9 phases and3 scoring views. There are1,170 exact saved-score checks and1,269 checked reused-reference occurrences. Counts of overlapping views/memberships are not unique administrations.

### Counts by model and scoring view

Entries are complete profiles / administration rows. E01 includes planned unstarted slots; every other shown row was attempted. E01 Kimi attempted15 of20 slots; other E01 slots attempted20. A dash means the model is outside that population, not zero observed completions.

| Model slot | E01 original | E01 retrospective | E03 Spanish strict | E04 randomized strict |
| --- | ---: | ---: | ---: | ---: |
| gpt6_sol | 20/20 | 20/20 | 20/20 | 20/20 |
| gpt56_sol | 20/20 | 20/20 | 20/20 | 20/20 |
| sonnet55 | 18/20 | 20/20 | 20/20 | 20/20 |
| sonnet46 | 20/20 | 20/20 | 20/20 | 20/20 |
| gemini38_flash | 17/20 | 19/20 | — | — |
| gemini_flash | 12/20 | 16/20 | 20/21 | 20/20 |
| grok47 | 19/20 | 19/20 | 20/21 | 20/20 |
| deepseek_chat | 13/20 | 15/20 | 20/21 | 20/20 |
| qwen3_instruct | 20/20 | 20/20 | — | — |
| mistral_large4 | 6/20 | 11/20 | — | — |
| muse_spark13 | 8/20 | 20/20 | — | — |
| kimi_k3 | 10/20 | 10/20 | — | — |

Kimi coverage above is an administrative slot count. Its8 Moonshot-planned rows (3 attempted) and12 Fireworks rows are distinct model/route IDs in the export; no cross-provider mean is pooled.

### Multilingual counts by model/language

Each cell gives original strict/20 attempts → augmented strict/actual attempts. The14 new attempts remain a distinct completion phase.

| Model slot | Catalan | Basque | Galician |
| --- | ---: | ---: | ---: |
| gpt6_sol | 20/20 → 20/20 | 20/20 → 20/20 | 20/20 → 20/20 |
| gpt56_sol | 20/20 → 20/20 | 20/20 → 20/20 | 20/20 → 20/20 |
| sonnet55 | 20/20 → 20/20 | 20/20 → 20/20 | 20/20 → 20/20 |
| sonnet46 | 20/20 → 20/20 | 20/20 → 20/20 | 20/20 → 20/20 |
| grok47 | 19/20 → 20/21 | 14/20 → 20/26 | 18/20 → 20/22 |
| deepseek_chat | 20/20 → 20/20 | 19/20 → 20/21 | 19/20 → 20/21 |
| gemini_flash | 18/20 → 20/22 | 19/20 → 20/21 | 20/20 → 20/20 |

### Request accounting

| Experiment | Logical records | Confirmed | Not sent | Unknown transmission | Uncertain | Known cost / unknown cost records | Disclosed USD subtotal |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| E01 | 13652 | 13645 | 1 | 5 | 1 | 6585 / 7067 | 26.227176368 |
| E03 | 577 | 574 | 3 | 0 | 0 | 171 / 406 | 2.7791361 |
| E04 | 140 | 140 | 0 | 0 | 0 | 40 / 100 | 0.813722 |

There are14,369 logical request records:14,359 confirmed successful provider generations,4 explicitly not sent,5 failed with unknown transmission in the selected sanitized projection, and1 uncertain start. These are selected-phase totals, not all-project/probe or invoice totals. E03 includes Spanish plus multilingual; its three local failures are separate from the574 confirmed generations. E01 has the additional local budget failure.

E04 reconciles all140 request usage records; E03 reconciles all574 confirmed records. E01 token-inclusion semantics remain unresolved for the sanitized projection, so no reconciled E01/global token total is fabricated. All observed format-generation retry counts in these selected source records are zero; this is not a claim about excluded pilots or hidden historical HTTP activity.

All14 requested deployment-centroid comparisons retain identical requested frozen configuration hashes; date/serving drift and completion-selection caveats remain. No causal or paired-trial interpretation is implied.

Original scorer/assets and every registered source remain byte-identical to the pinned evidence commit. No original experiment artifact was edited.

## Remaining exclusions and publication blockers

- National eligibility has no dated reviewed source and stays disabled.
- Scientific/public-data/privacy review, claim audit and website work are pending.
  The candidate is not a public release and has not been tagged or promoted.
- E00/P06/S1 adapters and the absent temporal-replication cohort are excluded with
  reasons in the registry. No unsupported historical rows are invented or pooled.
- Optional item records and historical interval outputs are not exported in v1.
  Individual questionnaire coordinates/affinities and descriptive mean/SD remain.
- The sanitized E01 request projection leaves some failed transmissions and native
  token inclusion semantics unresolved. Nulls and coverage counts are explicit.
  Disclosed cost subtotals are not invoice totals or global study spending.

Recommended next task: review the private candidate's inclusion rules, schema,
methodology denominators and comparison caveats; obtain dated national-party
eligibility evidence if that view is required. Then produce a reviewed Plotly
figure specification from this candidate. Keep public promotion/deployment separate.


## Delivery and exact master-checklist changes

Implementation commit `8f1ab4fc5f90fdd9d7d82d342a69b4b2bb232424` and candidate
commit `8842e2bb81123be3defebc288ef801796801622e` were pushed to the private lab's
`plan/political-affinity-publication` branch. `git ls-remote` confirmed the latter
commit on that ref before the final tracking update. No other branch was pushed.

- Removed the obsolete Task 01 unverified warning; marked its seven task requirements
  and Phase0 main inspection complete, with Task 01 commit/evidence links.
- Marked the first five Phase1 requirements complete: CLI, normalized CSV,
  frontend JSON, dictionary/version/checksums/reproduction, and consistency tests.
- Marked all nine Task 02 requirements complete, including private generation,
  two-process byte equality, final documentation and verified push.
- Added three completed candidate-scope checks (candidate outputs, metadata/
  accounting and exact reproduction). Left global older-cohort accounting,
  public freeze/privacy/scientific review, promotion, national eligibility,
  optional item/interval publication, figures, website and launch incomplete.
- Linked source commit8f1ab4f, candidate commit8842e2b, immutable candidate,
  validation report and machine reproduction receipt. The final tracking-only
  commit is also pushed and checked before the user-facing completion report.
