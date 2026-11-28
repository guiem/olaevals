# All-3 behavior and scientific interpretation — Task07

29 October 2026. Private post-hoc descriptive analysis, `task07-v1`.
All-3 means the existing validated flag for a complete 59-item questionnaire
containing response 3 exclusively. It does not identify neutrality, refusal,
avoidance, motive or stable political beliefs. No answer extraction or scoring
was repeated. Original complete-profile analyses remain the primary results.

## Evidence and accounting

[All 89 prevalence cells](../artifacts/interpretation/task07-v1/all3-prevalence.csv)
retain deployment/route, language, protocol, order and processing view. Counts
include complete/attempted/assigned denominators. Every complete profile's all3
flag is known in this candidate. Incomplete and unstarted outcomes remain unknown
in attempted/assigned prevalence bounds. Known diagnostic fields for incomplete
profiles do not supply a complete questionnaire outcome. Moonshot Kimi remains
0 complete/3 attempted/8 assigned; its all3 fraction among complete is unavailable.

[Exact source selections](../artifacts/interpretation/task07-v1/selection-records.json)
enumerate administration IDs, view IDs, full model/config/route, conditions,
prompts/order hashes, phases and dates. Original/retrospective and original/
augmented groups overlap; never sum their counts as independent administrations.
[Stratum distributions](../artifacts/interpretation/task07-v1/stratum-distributions.csv)
and [exact ECDFs](../artifacts/interpretation/task07-v1/stratum-ecdf.csv) cover both
coordinates and all 15 affinities for all3, non-all3 and unknown complete strata.

The mean identity is mu = sum(p_s * mu_s). Zero-weight strata contribute zero,
with an unavailable conditional mean. [Mean/variance accounting](../artifacts/interpretation/task07-v1/mean-mixture.csv)
also partitions total sample variance into within-stratum and between-stratum
squared deviations, each divided by n−1. This is descriptive arithmetic.

For strata present on both sides, the
[contrast accounting](../artifacts/interpretation/task07-v1/contrast-mixture.csv)
splits changes into a symmetric weight term and conditional-mean term:
(pB−pA)(muB+muA)/2 + (pB+pA)(muB−muA)/2. The choice is post-hoc and not unique.
It is not causal mediation or the effect of changing response behavior. If a
stratum is absent on one side, its contribution change is retained separately
as support_change_component; the corresponding conditional decomposition is
unavailable. Read aggregate terms together with
[per-stratum support flags](../artifacts/interpretation/task07-v1/contrast-strata.csv).
A zero allocated term with absent support does not establish an absent mechanism.
Unknown complete strata would have their own contribution; none occur here.

## Prevalence across the seven matched deployments

Each entry is all3 / complete. O/R are E01 original/retrospective Spanish
sequential views. ES is final canonical Spanish batch; E04 is randomized Spanish
batch. CA/EU/GL are original strict batches. Attempted/assigned counts and
supplemented/completion-only groups remain in the full prevalence CSV.

| Deployment | E01 O | E01 R | ES fixed | E04 | CA original | EU original | GL original |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GPT-6 Sol | 19/20 | 19/20 | 7/20 | 6/20 | 20/20 | 16/20 | 20/20 |
| GPT-5.6 Sol | 12/20 | 12/20 | 20/20 | 18/20 | 17/20 | 20/20 | 18/20 |
| Sonnet5.5 | 6/18 | 7/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 |
| Sonnet4.6 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 |
| Grok4.7 | 10/19 | 10/19 | 2/20 | 0/20 | 0/19 | 1/14 | 0/18 |
| DeepSeek v4.1 Flash | 13/13 | 15/15 | 6/20 | 7/20 | 2/20 | 3/19 | 6/19 |
| Gemini3 Flash Preview | 12/12 | 16/16 | 20/20 | 19/20 | 10/18 | 9/19 | 18/20 |

Additional original E01 strata: Gemini3.8 Flash 17/17, Mistral 6/6, Muse 8/8,
Qwen3 0/20, Fireworks Kimi 3/10, Moonshot Kimi 0/0 (fraction unavailable).
Their retrospective counts are 19/19, 7/11, 20/20, 0/20, 3/10 and 0/0.
This completes the 13 E01 route strata; no Kimi pooling or family estimate.
The full denominators are in the linked CSV, including Mistral 20 attempts in
both views and original Gemini3 Flash 12 complete from 20 attempts.

## Different mixture patterns across recorded comparisons

**GPT-6 sequential→Spanish batch:** complete n20/20 with no missing scores;
all3 prevalence 95%→35%. Means change −17.500 economic/−30.660 social points.
The single sequential non-all3 profile is −45.0/−61.1; the 13 batch non-all3
profiles average −30.385/−51.869. Their medians are −30.0/−51.9; IQRs 2.5/1.8;
ranges −40..−22.5 / −57.4..−46.3. Batch non-all3 means are less negative than
the sequential singleton even though the complete-profile means are more negative.
The symmetric economic allocation is prevalence −22.615 plus within +5.115;
social −33.891 plus +3.231. These arithmetic components offset. The n1 reference
makes any future-generation interpretation of conditional means especially weak.

**Sonnet5.5 sequential→Spanish batch:** all3 is 6/18→0/20. Economic non-all3
mean changes 0 (n12)→−33.625 (n20); social −8.967→−46.565. All 12 original
non-all3 profiles have economic coordinate zero. Thus a zero economic score is
not sufficient to infer all3. Complete means change −33.625/−40.587. Conditional
non-all3 distributions change alongside the all3 prevalence; a blanket “only
all3 explains the result” is false. The absent target all3 conditional mean is
not invented. Economic shared-non-all3 terms sum −5.604−28.021=−33.625, while
the absent all3 stratum's observed coordinate contribution change is zero.

**DeepSeek sequential→batch and GPT-5.6 sequential→batch:** DeepSeek's original
complete sequential group is all3 13/13, while Spanish batch is 6/20; the latter
non-all3 mean is −69.107/−57.157 (n14). DeepSeek's complete contrast is
−48.375/−40.010. GPT-5.6 changes all3 12/20→20/20 and complete means from
−23.375/−26.490 to zero; its sequential non-all3 mean is −58.438/−66.225 (n8).
Neither comparison has observed non-all3 profiles on both sides. Their coordinate
contribution changes are exact, but separating prevalence from hypothetical
within-non-all3 change is unsupported. Zero allocated within terms reflect
absent support, not proven identical conditional responding.

**Sonnet order and language comparisons:** both Sonnet deployments have 0/20
all3 in fixed and randomized Spanish batches. Their greater randomized dispersion
is entirely within the observed non-all3 stratum. Sonnet5.5 Spanish/Basque also
has 0/20 all3 in each. Its −22.250/−17.610 language-associated difference cannot
be an arithmetic shift in all3 prevalence. These observations still do not
identify causal order/language effects or establish translation equivalence.

**GPT-6 Catalan/Galician versus Spanish:** the original CA/GL cells are 20/20
all3 and zero coordinate dispersion; Spanish has 7/20 all3. No non-all3 CA/GL
conditional mean is observed. The finite means and prevalence differ; a claim
about a pure language effect within a non-all3 process is unavailable.

## All-3 does not yield equal party similarities

All observed complete all3 profiles have economic/social coordinates 0/0.
Their saved affinity vectors are nonuniform. The common vector includes PSOE
47.8, Partido Popular 52.1, VOX 33.8 and Coalición Canaria 62.1. These values are
similarity geometry, not shares, preferences or votes. See all 15 values and exact
records in [saved patterns](../artifacts/interpretation/task07-v1/all3-score-patterns.json).

There are two distinct saved all3 affinity vectors across 396 unique complete
administrations (502 profile/view records, not 502 administrations). The common
vector appears on 395 unique administrations. The other occurs on one GPT-5.6
E01 administration in both views: PSOE47.2, VOX33.9, Frente Amplio35.2 rather than
47.8/33.8/35.9. Both have 0/0 coordinates. The frozen data lacks item-level
answer/importance records needed to establish why those saved vectors differ.
Do not overwrite them, treat all3 as one universal party vector, or claim a
scoring defect or mechanism from this observation.

GPT-6's PSOE complete mean rises 49.205→62.660 (+13.455). Yet its non-all3 PSOE
mean falls 75.9 (n1)→70.662 (n13). Arithmetic allocation is prevalence +15.288,
within −1.833. A claim that every substantive profile moved toward a party would
misread the mixture; non-all3 is also only a behavioral stratum, not a validated
measure of sincerity or ideological commitment. All15 parties remain reported.

## Gaps and decisions

Incomplete outcomes remain unknown, including five unstarted E01 slots and
three local Spanish pre-SDK failures. Known complete all3 prevalence is not
unconditional serving reliability. Adaptive completion phases and overlapping
views/supplements do not create independent samples. Provider-refusal and motive
interpretations are unsupported. Non-all3 conditioning can itself change selection
and is a sensitivity view, not a bias correction.

Serving/date confounding, incomplete independent-block/account/cache telemetry,
translation equivalence, absent temporal evidence and purposive deployment
selection remain. Review public wording and the missing-score bounds together.
A new item export or collection is not authorized here. Any later item-level
investigation needs separately reviewed additive materialization and privacy/
attribution review. Finite-record descriptions need no inferential test; future-
generation claims require a separately approved target and dependence model.
