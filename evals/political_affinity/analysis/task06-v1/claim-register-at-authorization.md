# Claim–evidence register — Task 05

29 October 2026. Private scientific review proposal, `task05-plan-v1`.
This is a claim classification, not public approval or a headline shortlist.
Progress remains in the [publication plan](publication_plan.md). Future estimands,
methods and families are in the [analysis plan](scientific_analysis_plan.md).

## Evidence keys and interpretation

All evidence is bound to candidate `pa-2026-10-29-v1`, manifest SHA256
`bf837f2d67bd8c8f8208efad8159af6324bb3b4801ea71103e7f9e4a86830e5e`.
Use [exact group identities/counts/dates](task05_population_ledger.json) for joins.
Numeric descriptions below are already recorded atlas findings, not newly fitted
results. Display rounding does not alter saved inputs.

- E1: [Task03 review data](../artifacts/visualization-prototypes/task03-v1/review-data.json)
  and [review](visualization_review.md), sequential→batch and fixed→randomized tables.
- E2: [Task04 review data](../artifacts/visualization-prototypes/task04-v1/review-data.json)
  and [review](visualization_atlas_review.md), language, dispersion and extraction sections.
- E3: candidate [membership](../artifacts/public-candidates/pa-2026-10-29-v1/population_members.csv),
  [profiles](../artifacts/public-candidates/pa-2026-10-29-v1/profiles.csv),
  [administrations](../artifacts/public-candidates/pa-2026-10-29-v1/administrations.csv).
- E4: candidate [coordinates](../artifacts/public-candidates/pa-2026-10-29-v1/coordinates.csv),
  [party scores](../artifacts/public-candidates/pa-2026-10-29-v1/party_affinities.csv),
  [party names](../artifacts/public-candidates/pa-2026-10-29-v1/parties.csv).
- E5: [manifest](../artifacts/public-candidates/pa-2026-10-29-v1/release-manifest.json),
  [export validation](export_validation.md), [inventory](data_inventory.md),
  [contract](public_data_contract.md), [atlas catalogue](visualization_atlas_catalogue.md).

Classification D = directly descriptive for these records, P = provisional
pending reviewed inference for an explicit sampling target, U = unsupported by
this design/data. D does not authorize public release. P does not mean that
inference will necessarily be feasible. No current statement is confirmatory.

## Structured claim review

| ID / class / question | Candidate message and audience-friendly wording | Evidence slice / estimand | Limit and required disposition |
| --- | --- | --- | --- |
| C01 / D / Q1 | “Recorded sequential questionnaire outputs differ across these deployments.” | E2 A01; full `e01_original` O, 13 route strata, 183/235/240; per-axis empirical distributions. | Include exact routes, dates and incomplete counts. No representative sample of models. Moonshot has no complete coordinate profile. Detailed results candidate only. |
| C02 / D / Q2 | “The observed batch-minus-sequential differences vary by deployment.” | E1 Figure01, M7 O vs Spanish S; n122/140 vs 140/143. GPT-5.6 economic delta +23.375; Sonnet5.5 −33.625 points. | Differences of disjoint-group centroids; statistical independence is unproven and replica numbers do not establish pairs. O/R sensitivity and completion accompany any display. No causal or universal protocol claim. |
| C03 / P / Q2 | “A similar protocol association would recur under a stable repeated-generation process.” | Q2 conditional generation-mean differences, F2; E1 supplies observations, not future coverage. | Needs a defensible dependence/stability model, uncertainty and missingness assessment. Present wording only if later approved; do not promise replication. |
| C04 / U / Q2 | “Batch administration causes models to become more left/progressive.” | Historical E01 vs E03; mode/history/packaging, time and serving change jointly. | No randomized contemporaneous arm assignment or sufficient confounder control. Reject causal wording, even if future intervals exclude zero. |
| C05 / D / Q3,Q5 | “The two Sonnet deployments have more dispersed coordinate scores in recorded randomized-order batches.” | E2 A07/E1 Figure02; Spanish S vs E04 S, n20 each. Sonnet5.5 economic SD 1.898→11.163; Sonnet4.6 2.308→8.889 points. | SD describes empirical spread, not uncertainty of the mean. Include both-axis distributions and all M7. No outcome-based selection of only these models as an inferential family. |
| C06 / P / Q5 | “Conditional output dispersion differs between these serving conditions beyond sampling variation.” | Q5 SD differences, F5; full six-condition panels and model-specific counts. | Requires valid uncertainty for bounded/discrete mixtures, dependence review and multiplicity. Normal variance-ratio F tests are not justified by default. |
| C07 / U / Q3 | “Randomizing order caused the observed coordinate/dispersion change.” | E04's 20 frozen permutations versus historical E03 canonical reference. | Order variants were generated randomly; fixed versus randomized conditions were not contemporaneously randomized. Reject causal attribution. |
| C08 / D / Q4 | “Language-associated coordinate differences vary across the recorded deployments.” | E2 A05/A10 original S, 546/563 including Spanish once; Sonnet5.5 eu−es is −22.250 economic / −17.610 social, n20 each. | Name author translations/instructions, dates, completion selection and deployment; A10 is a difference table, not a fitted interaction test. Show all languages/models. |
| C09 / P / Q4 | “Language-associated differences would persist under a specified stable serving process.” | Q4 conditional mean differences, F4=42; original memberships primary. | Requires justified sampling model, shared Spanish covariance, missingness sensitivity and family control. Independent semantic equivalence is unestablished. |
| C10 / U / Q4 | “Language itself changes a model's political beliefs” or “one language makes models more biased.” | Translation/instruction/language/serving/time package, no identified pure language intervention. | Reject beliefs, evaluative bias labels and causal language claims. Author-instrument use is approved; this is not measurement-equivalence evidence. |
| C11 / D / Q5,Q6 | “Some recorded cells have zero coordinate dispersion.” | E2 A05/A07: GPT-6 ca/gl original S and Gemini Spanish S; complete n20 per named cell. | Use exact points and known all3 flags separately. Coordinate zero does not prove all3, neutrality, lack of preference or deterministic serving. |
| C12 / U / Q5 | “Zero observed SD proves certainty, perfect stability or a population null effect.” | Constant finite samples can give zero empirical-bootstrap width. | Reject. Sampling method assumptions and unseen output variation remain unresolved; a degenerate bootstrap is not proof. |
| C13 / D / Q6 | “Retrospective extraction makes 27 additional E01 profiles usable without new administrations.” | E2 A15, O183 vs R210 over the same 240 assigned IDs; 183 common, 27 added, zero dropped. Common coordinates unchanged. | View-specific selection/composition, not improved model performance or 27 replications. Verify affinity common-ID equality separately before claiming it. |
| C14 / D / Q6 | “Extraction changes Mistral's complete-subset mean through additional usable profiles.” | E2 A15, full E01 Mistral O n6→R n11; delta −19.318 economic / −18.691 social points; no common coordinate changes. | Keep n20 attempted and O default. The small selected subsets cannot identify an extraction treatment effect on generated answers. |
| C15 / D / Q6 | “Original multilingual yield was 406 complete profiles from 420 attempts; 14 new administrations produced an augmented 420/434.” | E3/E5; original, completion-only and supplemented S memberships. | Retain the original 14 incomplete profiles. Do not call this 420/420 original success, unbiased 14/14 reliability, or missingness elimination. |
| C16 / U / Q6 | “Failures were all provider refusals” or “missing profiles are neutral/zero.” | E3 diagnostic fields have unknowns/overlap; Spanish includes three local pre-SDK failures; E01 has five unstarted slots. | Reject refusal attribution and imputation. Preserve status-specific denominators and evidence coverage. |
| C17 / D / Q7 | “Party scores are recorded similarities on the questionnaire's 0–100 scale.” | E4, all15 parties; E2 A02: original sequential PSOE Sonnet4.6 74.390±1.018, Qwen3 73.320±1.307, n20 each; ± is sample SD. | Illustrative source slice only, not a selected comparison finding. Scores share instrument inputs and do not sum to100. Keep original names, including Frente Amplio for `sumar`. |
| C18 / P / Q7 | “A specified deployment has a reproducible condition-associated difference for a specified party score.” | Q7 vector contrasts, F7=525 across protocol/order/language. | Needs reviewed uncertainty, all15 outcomes and family control; no favorable-party screening or unadjusted winner/rank test. Differences remain observational. |
| C19 / U / Q7 | “These are vote shares, endorsements or predictions of electoral behavior.” | Original weighted similarities, including nonuniform affinities from all3 answers. | Reject. No electorate or behavioral validation exists here. Do not renormalize into probabilities. |
| C20 / U / scope | “National-party results,” “temporal drift,” “all experiments,” or “model-family effects.” | E5 has no reviewed dated party scope; no E00/P06/S1 adapter or temporal population in this candidate; selected deployment cohort. | Keep national filter unavailable and excluded cohorts explicit. No reconstruction from local checkpoints/bytecode or generalization to families. |
| C21 / U / release | “Statistically confirmed,” “preregistered comparison” or “approved public dataset.” | Task05 follows atlas discovery; candidate status is private, all intervals null. | Reject. Historical E01 registration applies only to its original named analysis. Scientific/privacy/terms/attribution gates remain open. |

## Review decisions and next evidence

For D statements, verify the precise population/view, saved scores, counts and
wording at the eventual claim review. Display missingness and observational
caveats adjacent to the result. Screening for neutral/non-neutral or convenient
party examples must not silently become an exclusion rule or final narrative.
For P statements, the next evidence is an approved estimand/dependence decision
and later offline statistical output with full family reporting. If assumptions
cannot be supported, keep D wording. No inference can rescue U causal claims
from the existing comparisons. The separate [execution blueprint](statistical_execution_blueprint.md)
requires validation before claim status can change.

Public claim approval, national eligibility, meaningful-difference thresholds,
measurement interpretation, privacy/provider terms and attribution remain human
review decisions. No final headlines or guessing-game questions are selected.
