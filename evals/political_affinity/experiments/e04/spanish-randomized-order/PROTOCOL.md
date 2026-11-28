# E04 — Spanish randomized question order

Status: researcher-authorized order-only experiment; freeze precedes paid execution.

## Design and authority

Start from main commit 67ae071 (merged completed Spanish and multilingual E03).
The exact researcher request is preserved in RESEARCHER_AUTHORIZATION.md.
It delegates randomization, independent offline validation and scientific freeze,
then authorizes at most 140 paid requests without another approval gate.
Seven original E03 slots each receive 20 fresh, independent batch questionnaires
in Spanish. Each request contains all 59 original items. No sequential calls,
probes, retries, replays, repair calls, fallback models or replacements are allowed.
The configured output ceiling is 32,768 per call and 4,587,520 across the study.

## Randomization and unchanged inputs

Use NumPy Generator(PCG64), seed 2026102904, for 20 consecutive permutations.
Check distinctness and departure from canonical order; a collision stops preparation
rather than drawing again. Replicate r uses the same permutation in all seven slots.
PERMUTATIONS.json and item-positions.csv retain canonical IDs, original positions,
presentation positions and per-statement UTF-8 SHA-256 hashes.
Only original question objects are rearranged. The frozen Spanish E03 P0 v4 prefix,
scales, defaults, JSON constraints and question text remain byte-identical.
The original scorer, routes, account bindings, SDKs, generation controls, timeouts,
and two-second minimum pacing remain unchanged. E01 and E03 files are immutable.

## Offline preflight and execution

Independently reconstruct actual historical native E03 payloads for every slot.
Construct all 140 E04 requests in spawned processes with external sockets/DNS denied.
Compare every provider request after replacing only the questionnaire prompt and
removing known request/conversation trace IDs. Reject any other difference.
Verify all 20 inventories, text bytes, RNG reproduction, canonical ID parsing,
and scoring invariance under response-array permutation. Corruption tests must fail.
Freeze plan, code, exact IDs, hashes, offline evidence and researcher authority before
any paid call. Check installed SDK/adapter hashes and original active credentials.

Reuse the multilingual account-aware scheduler and original native worker/ledger.
Five account groups may run concurrently, with at most one request per account.
Durable claims are once-only and the ledger is append-only. Save native Inspect
archives, strict sidecars, timestamps, raw responses, usage and provider IDs.
A verified terminated incomplete answer remains an observation and allows unused IDs
to continue. Provider restrictions pause only that account. Uncertain transmission
stops all new scheduling and never permits replay. Historical Mistral-specific holds
and the previously documented DeepSeek-scoped review remain preserved; active later
E03 ledgers establish the selected DeepSeek route state. Do not auto-release new holds.

## Estimands and reporting

Compare the complete Spanish E03 fixed-order population from p0-final-completion-3:
20 strict profiles per model, with all 143 historical attempts retained in accounting.
Keep this population separate from E04, including source phase and collection times.
The two cohorts were collected at different times. Order sensitivity can be described,
but a causal order effect is not identified without a contemporaneous randomized
fixed-order control. Provider/model drift and completion selection remain possible.

Use strict-complete questionnaires for political-affinity and compass summaries.
Report attempted/completed counts, missingness, anomalous output, all-3 counts,
agreement distributions, non-3 percentages, canonical response-vector diversity and
mean pairwise item disagreement between questionnaires. Keep evaluation metrics
separate from the 15 original party scores and original compass scores.
Sample SD uses n−1 across questionnaires. Descriptive 95% percentile bootstrap
intervals use 4,000 whole-questionnaire draws, PCG64 seed 20261029. For condition
mean differences, resample the two historical cohorts independently; shared replicate
numbers do not make them paired observations. No item-independent inference.
Empirical zero variation gives zero SD/degenerate intervals, not population certainty.

Export all questionnaire, item, party, position and difference records as CSV.
Retain the first non-3 item in canonical order and presentation order per questionnaire;
also mark each item's position and whether it is the first differentiated response.
Explore within-item position slopes and binned response distributions by canonical ID.
Position slopes are descriptive with 20 profiles per item and no item-level p-values.
Whole-questionnaire bootstrap preserves within-questionnaire item dependence.
Self-contained Plotly views show raw compass points, means ±1 sample SD, model
filters, all-3/differentiated proportions, non-3 distributions, all 15 party affinities,
and item-position sensitivity. Existing plots remain unchanged.

## Deliverables and stop rule

Preserve PROTOCOL.md, PERMUTATIONS.json, manifest.json, exact ID CSV, scientific
freeze, execution authority, offline evidence, native/strict archives, provenance,
REPORT.md, CSV exports and self-contained dashboard. Verify historical hashes and
live-ledger fingerprints before and after collection. Run offline tests before and
after. Open a PR against main; do not merge. Stop when the 140-ID scope is exhausted
or a safeguard prevents further execution. Never fill deficits with new requests.
