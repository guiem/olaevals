# Task06 methods and dictionary

Version task06-v1. Private, post-hoc, finite-cohort descriptive analysis.
The research owner authorized descriptive and sensitivity execution on 29 October
2026 (PUB-D06). No inferential sampling target or dependence model is approved.
No RNG, bootstrap, shuffled-label test, fitted model, posterior, p-value or CI is
computed. Null inferential columns carry a reason code; SD measures dispersion.

Inputs are only the hash-pinned immutable candidate, Task05 ledger/specification,
and saved Task03/04 evidence. The analysis imports only Python standard-library
modules. Saved scores retain their precision. No scorer or runner is imported.
The candidate is verified before and after; audit hooks deny sockets, subprocesses
and candidate mutation. Output creation refuses existing directories. Preserve
outputs; amendments require a new version. The source Git commit is the clean
branch base at authorization, with exact new implementation/spec/lock hashes in
the manifest. No claim of a clean implementation commit at generation is made.

`units.json` has one record per administration/view (1,197). It preserves explicit
administration, condition, deployment and profile metadata, null/empty source
fields, and a two-coordinate/15-party outcome vector. `memberships.csv` maps the
89 exact groups to these units. `selection-audit.csv` supplies exact assigned,
attempted and complete counts, full condition/phase IDs and ID hashes. Membership
hashes use sorted JSON ID lists with the build's canonical JSON serialization.
`overlap.csv` records shared IDs; overlapping populations are never pooled.
Kimi route strata stay separate. The seven matched deployments alone enter Q2–Q5
condition contrasts. Q1/Q7 summaries include all 13 E01 strata and every separately
labeled sensitivity population. Empty completion-only cells are represented by
completion_n=0 and a null group/mean in the language sensitivity table.

`coordinate-summaries.csv` and `party-summaries.csv` give mean, median, quartiles,
IQR, n−1 SD, extrema, counts and constant/availability flags. Quantiles linearly
interpolate at (n−1)q. Mean is unavailable for n=0; SD for n<2. `ecdf.csv` records
exact value counts, masses and cumulative frequencies, including explicit empty
cells. `coordinate-contrasts.csv`/`party-contrasts.csv` give Q2–Q4 target-minus-
reference differences. Party question IDs are Q7 with comparison_question Q2–Q4.
Family IDs are proposed bookkeeping only; no family is activated. `dispersion.csv`
gives Q5 SD/IQR differences and variance ratios only when both variances are
positive. Zero variance is retained; undefined ratios are null with reasons.

`completion.csv` gives Q6 denominators, execution categories, all3 knownness and
per-field diagnostic known/unknown counts and sums. Diagnostic categories can
overlap. `diagnostics.csv` retains all3 and known non3_count/all3_denominator per
member. Zero coordinates never define all3. `all3-strata.csv` summarizes all 17
outcomes by known all3/non-all3/unknown among complete profiles. Prevalence bounds
are k/N to (N−known_false)/N for complete, attempted and assigned denominators;
incomplete outcomes count as unknown even if partial diagnostics exist.

`missingness-bounds.csv` uses [sum(Y)+(N−n)L, sum(Y)+(N−n)U]/N separately for
hypothetical full-attempted and full-assigned targets. L/U are −100/100 for axes,
0/100 for affinities. `contrast-bounds.csv` subtracts reference upper/lower from
target lower/upper. These are worst-case sensitivity bounds, not observed scores,
confidence intervals or identified causal bounds. A hypothetical score must be
meaningful for absent outcomes. Coordinate bounds need not be jointly attainable.
No outcome is imputed or written to an input.

`extraction-memberships.csv` enumerates common/added/dropped complete IDs.
`extraction-sensitivity.csv` implements the blueprint's four weighted terms:
common-weight change, common-score change, added contribution, dropped
contribution. Residual verifies their sum equals R−O. Empty whole groups have
unavailable terms; empty zero-weight components contribute zero. All party values
are checked separately. This is score-processing composition, not new generation.
`language-sensitivity.csv` retains original, completion-only and augmented means,
counts and augmented-minus-original differences. Original incomplete IDs remain.

`phase-summaries.csv` reports every phase. `robustness.csv` records every
leave-one-complete-administration, leave-one-phase, and E04 exact-order omission
for all 17 outcomes, including loss of a whole condition. These are deterministic
sensitivity calculations, never resampling or permutation tests.
`contrast-robustness.csv` propagates each group omission separately into all
specified Q2–Q4 contrasts. Shared Spanish references retain the same IDs and
omission labels across languages. `e04-blocks.csv` preserves seven-deployment
shared exact order hashes; E04 deletions share these labels across models. No
E03 pairing is invented. Independent execution block IDs remain unknown.

`generation-structure.csv` is chronologically sorted by known start timestamp,
with unknown starts last. It retains phases, request/version coverage, routes,
configuration, order hashes, settings/omissions and replacement links. Neither a
phase nor a shared order is asserted to be an independent execution cluster.
`unavailable-analyses.csv` lists the reason-coded gate for all Q1–Q7.

CSV uses empty fields for null, lowercase true/false for booleans, decimal numeric
serialization and JSON for arrays/objects. `table-schema.json` declares observed
column types; nested source objects in units.json retain candidate CSV spelling.
`analysis-manifest.json` binds inputs, sources, environment and all payload hashes;
`checksums.sha256` also binds the manifest. Neither includes its own hash.

Independent validation uses statistics.mean/stdev/median/quantiles(inclusive),
then all candidate summary scalars/frontend cells and saved Task03/04 coordinate,
SD and contrast evidence at 1e−11 tolerance. Unit fixtures check failure modes
and formulas. Two separate offline CLI processes must reproduce every output
byte without timing exclusions. Runtime/platform strings are intentionally bound;
reproduction on another runtime should retain its own evidence and compare the
scientific payloads separately. Historical freeze failures are not repaired or
reclassified by these checks. See results-review.md and dependence-audit.md.

`robustness-overview.csv` provides all contrast omission ranges, maximum absolute
changes, opposite-sign counts and unavailable omission counts by variant and
omission type. It is a compact index to the complete omission tables, not a
statistical stability criterion or an approved meaningful-effect threshold.
