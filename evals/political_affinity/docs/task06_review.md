# Task06 verification and methodological review

29 October 2026. Private descriptive/sensitivity execution of Q1–Q7 is complete.
No inference, scientific claim approval or public release follows from this work.
Progress is recorded only in [publication_plan.md](publication_plan.md).

## Evidence package

- [Generated results review](../artifacts/statistical-analysis/task06-v1/results-review.md),
  [methods/dictionary](../artifacts/statistical-analysis/task06-v1/methods.md),
  [dependence audit](../artifacts/statistical-analysis/task06-v1/dependence-audit.md).
- [Output manifest](../artifacts/statistical-analysis/task06-v1/analysis-manifest.json),
  [checksums](../artifacts/statistical-analysis/task06-v1/checksums.sha256),
  [process/input-preservation receipt](task06_validation.json),
  [22-test log](task06-test-results.txt), [reproduction commands](../analysis/task06-v1/README.md).
- [Frozen specification](../analysis/task06-v1/analysis-spec.json), decision PUB-D06
  in [research register](research-decision-register.md).

The 33 write-once output files total 38,666,703 bytes. They include all 89 exact
ledger groups, 178 coordinate summaries, 1,335 party summaries, 12,924 ECDF rows,
126 coordinate differences and 945 party differences including all variants.
Primary party contrasts number 525; primary coordinate contrasts number 70.
Q5 has 70 primary SD/IQR comparisons plus labeled sensitivities. No all-pairwise
Q1 or model-interaction extension was activated; those are optional in the plan.

## Major finite-record findings

- Q1/Q2: full original E01 has 183 complete profiles across 13 route strata;
  matched M7 has 122. Batch-minus-sequential economic differences range from
  DeepSeek −48.375 to GPT-5.6 +23.375. Directions differ across deployments.
- Q3/Q5: Sonnet5.5 economic sample SD is 1.898 in fixed Spanish batches and
  11.163 in randomized batches. Sonnet4.6 is 2.308 versus 8.889. These are
  historical condition associations, with 20 complete profiles per named cell.
- Q4: Sonnet5.5 Basque-minus-Spanish is −22.250 economic/−17.610 social.
  Complete-profile means, medians, IQRs and exact ECDFs disclose flat and mixture
  cells; no semantic-equivalence or pure language-effect claim is supported.
- Q6: original→retrospective E01 yields 183→210 complete profiles on the same
  240 IDs, with 183 common, 27 added, zero dropped. All common coordinates and
  all 15 affinities remain identical. Mistral's composition change moves its
  mean −19.318 economic/−18.691 social (n6→11); empty Moonshot stays unavailable.
- Q6: original multilingual yield is 406/420, augmented 420/434. The 14 new
  administrations are disjoint additions; original incomplete IDs remain.
- Q7: all 15 parties retain their saved similarity scales and names. For an
  illustrative slice, GPT-6 PSOE is 49.205 sequential versus 62.660 Spanish
  batch (+13.455). This is not an endorsement or vote probability.

## Sensitivities, including unfavorable results

[All omission ranges](../artifacts/statistical-analysis/task06-v1/robustness-overview.csv)
index every [individual contrast omission](../artifacts/statistical-analysis/task06-v1/contrast-robustness.csv).
The following counts refer to the original primary coordinate contrasts only.
Opposite sign means a strictly positive baseline becomes strictly negative or
vice versa; zero is not counted. Counts are omission outcomes, not independent
trials or numbers of inferential findings.

| Sensitivity | Q2 (14 axes) | Q3 (14 axes) | Q4 (42 axes) |
| --- | ---: | ---: | ---: |
| Maximum absolute contrast change after one complete administration is omitted | 3.070 | 2.733 | 3.395 |
| Opposite-sign leave-one-administration outcomes | 0 | 0 | 9 |
| Maximum available phase-omission contrast change | 14.208 | 14.208 | 14.208 |
| Opposite-sign phase-omission outcomes | 0 | 5 | 5 |
| Unavailable phase omissions because a whole condition disappears | 16 | 16 | 48 |
| Hypothetical full-assigned marginal bounds spanning zero | 3/14 | 4/14 | 15/42 |

E04's 20 exact order hashes form seven-deployment design blocks; omission of one
order changes Q3 coordinate contrasts by at most 2.733 points, with no strict
sign reversals. This is deletion sensitivity, not a permutation test, proof of
independence or evidence for a future population. Q4's nine sign reversals and
phase changes caution against universal directional narratives. No meaningful-
effect margin is approved, so no numeric threshold is called negligible.

The largest original→augmented coordinate change is Grok Basque social −2.734.
DeepSeek Basque economic changes +2.730. All language/party/coordinate variants
remain available in [language sensitivity](../artifacts/statistical-analysis/task06-v1/language-sensitivity.csv).
Extraction's four composition terms reconcile within 1e−11 for every available
outcome; zero-weight empty components contribute zero, empty whole groups null.

All3 flags are known for all complete profiles: original E01 106/183,
retrospective 128/210, Spanish 55/140, E04 50/140, original multilingual 160/406,
augmented 163/420. These overlapping selections must not be summed. Incomplete
and unstarted outcomes remain unknown in attempted/assigned prevalence bounds.
Item-diagnostic unknownness is tabulated separately. Zero coordinates do not
imply all3, and all3 is not classified as refusal or neutral political belief.

[Missing-score bounds](../artifacts/statistical-analysis/task06-v1/missingness-bounds.csv)
and [difference bounds](../artifacts/statistical-analysis/task06-v1/contrast-bounds.csv)
use distinct hypothetical full-attempted/full-assigned targets. Their assumptions
must accompany any use. They are neither confidence intervals nor input imputation;
coordinate marginal extremes need not be jointly achievable.

## Verification and limits

- 22 new offline tests pass, including null/zero/ties, n0/n1, wrong views/routes,
  duplicate/subset failures, Kimi strata, shared references, overlapping cohorts,
  unknown all3 fixture, missing-outcome bounds, composition identities, local
  failures, missing slots, E04 blocks, inference gate and input/network protection.
- Independent scalar reference calculations, candidate CSV/frontend and Task03/04
  evidence agree in 14,709 comparisons; maximum absolute difference is
  1.4210854715202004e−14 against tolerance 1e−11. See generated validation.json.
- Two fresh isolated CLI processes match all 33 files byte for byte with no
  timing exclusions. All 26 candidate hashes match before and after. Source,
  lock/spec and output hashes are recorded. Execution uses separate Python
  3.14.5 with standard library only; no package/network install was required.
- 11 unchanged exporter tests and seven unchanged original-scoring tests pass
  in the existing experimental environment. The initial pytest command found
  no installed pytest; existing unittest invocation succeeded without installing
  dependencies. Historical broad documentary/source-freeze failures remain open;
  they were not rerun, weakened or claimed repaired.
- No scored input, extraction, original experiment, candidate or previous output
  changed. Pre-existing untracked OPEN/checkpoint/SQLite work remains excluded.

Known starts cover 952/957 administrations; finishes 514/957. Request-level
model_version is present in 14,359 records and absent in 10. Presence does not
prove stable weights. Independent execution-block identities are unknown.
Fresh contexts, same requested configuration, shared orders and disjoint IDs do
not establish independence. Account/cache/session and serving drift remain
incompletely observed. Historical condition/date confounding, completion
selection, purposive deployment selection and translation equivalence remain.
National-party eligibility, temporal/item evidence, excluded cohorts, global
telemetry, historical freezes and public permission gates are unresolved.

## Decisions before any inference

1. Retain finite-record description, or name a meaningful future-generation
   target with explicit serving/stability and missingness assumptions.
2. Establish defensible dependence units and eligible cells, including reused
   Spanish references, common O/R IDs, augmented overlap and E04 order blocks.
   If evidence is insufficient, keep inference unavailable.
3. Review a separately versioned inferential specification: named families,
   multiplicity, degeneracy handling and any externally justified effect margin.
4. Review claim wording and public narrative, privacy/provider terms/attribution
   and release permissions separately. No future inference can identify the
   unsupported causal or model-family claims in the claim register.
