# Task07 descriptive interpretation evidence

Run from the repository root with Python 3.14.5 and the standard library:

```sh
python3 -m unittest discover -s evaluations/political_affinity/analysis/task07-v1 -v
python3 evaluations/political_affinity/analysis/task07-v1/build.py --output /private/tmp/task07-a
python3 evaluations/political_affinity/analysis/task07-v1/build.py --output /private/tmp/task07-b
diff -rq /private/tmp/task07-a /private/tmp/task07-b
```

Use new output directories. Never overwrite the frozen candidate, Task06 or
Task07 output. Runtime hooks deny network/subprocesses and writes to the two input
directories. Checksums and exact candidate/Task06 manifests are checked before
and after. No scorer, model runner or inferential method is imported.

The build uses materialized Task06 units, ledger selections, all3 strata,
robustness and missingness tables. Every stratum summary is checked independently
against Task06 (40,817 scalar checks). All means/variances and contribution sums
reconcile. A stratum is observed all3, observed non-all3 or unknown. Incomplete
profiles remain in exact source memberships and attempted/assigned bounds.
A zero-weight stratum contributes zero; its conditional mean remains null.

For total complete-profile mean, sum p_s*mu_s across observed strata. For sample
variance, within-stratum and between-stratum squared deviations each divide by
n−1, and sum to the total sample variance. These are descriptive identities.
For a stratum present in both groups, split its contribution difference into
(pB−pA)*(muB+muA)/2 + (pB+pA)/2*(muB−muA). This symmetric allocation is an editorial
accounting convention, not a causal or unique mechanistic decomposition. If a
stratum is present on only one side, its entire observed contribution difference
is labeled support_change_component. Conditional prevalence/within components
for that stratum are unavailable; no absent conditional mean is imputed.
Absent-both strata contribute zero. Whole-group empty comparisons are unavailable.

The aggregate prevalence/within columns sum only supported stratum terms; always
read them with support_change_component and per-stratum status. A zero allocated
component does not establish an absent mechanism. Known complete unknown strata
are retained as their own component. Filtering to non-all3 is a descriptive
conditioning choice on observed behavior, not correction for bias or a new primary
estimand. Primary complete-profile results remain unchanged.

`selection-records.json` supplies full administration/view/condition/phase/model
identities, exact all3/non-all3/incomplete IDs, dates, route, endpoint and config.
`finding-evidence.json` indexes all126 coordinate contrasts with original mean,
median/IQR/SD/range, completion and all3 counts, omission ranges and missing-score
bounds. `all3-prevalence.csv` covers all89 groups and three denominator targets.
`stratum-distributions.csv` and `stratum-ecdf.csv` retain all17 outcomes.
`mean-mixture.csv` has weighted contributions and within/between sample variance.
`contrast-mixture.csv` and `contrast-strata.csv` cover every Task06 comparison,
13 O/R comparisons and21 overlapping original/augmented language comparisons.
`all3-score-patterns.json` deduplicates administration IDs within each saved score
pattern while preserving separate view records. Counts across populations/views
must not be summed. Manifest/checksums bind every output and source/spec file.

Spec.json binds the post-hoc convention and editorial evidence selections.
Validation receipts and manuscript-style interpretation are separate docs.
No p-values, intervals, resampling, hypothesis tests or new model evaluations.
