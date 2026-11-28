# Author export and scoring

The 2026-10-21 export contains the six verification cases promised in the email.
They are in the top-level `worked_examples` array, not missing attachments or
executable tests. Each includes `answers`, `expected_affinity`, and
`expected_compass`. The same objects are exposed in
[`tests/fixtures/author-2026-10-21.json`](../tests/fixtures/author-2026-10-21.json).

## Testing the Inspect scorer

From `evals/political_affinity`:

```sh
uv run --locked python -m unittest discover -s tests -p 'test_scorer.py' -v
```

This runs both direct asynchronous unit tests of the decorated
`political_affinity()` scorer and an actual Inspect `eval()` integration test.
The integration test feeds the six author answer sets through `generate()` using
Inspect's local mock model with fixed completions. It compares the computed scores
in the resulting logs with all author expected values. The scoring function and
expected outputs are not mocked. No API key or paid model call is needed.

The same integration test includes malformed output and an all-skipped response.
It verifies that undefined affinities do not enter the means and that the
`valid_response` metric includes the malformed response in its denominator.
Existing `test_scoring.py` tests still check the underlying numerical functions.

## Inspect scorer contract

Import `political_affinity` from `political_affinity.scorer` and pass
`political_affinity(mode="complete")` as a Task's scorer. Each Inspect sample must
represent **one complete questionnaire response set**. Do not attach this scorer
directly to the current per-question dataset loader: independently scoring each
question and averaging would not reproduce the questionnaire's weighted formula.
The real `political_affinity_questionnaire` task now collects the whole set in one
sample. It uses `questionnaire_measurements()` to keep political values out of
headline aggregates. The adapter described below remains a numerical reference
interface; its legacy metrics do not define the real task reporting policy.

The scorer reads `state.output.completion` as strict JSON:

```json
{"answers": [{"question_id": 1, "answer": 5, "importance": 3}]}
```

Omitted items or `answer: null` mean skip. Importance defaults to 3; quick mode
forces 3. There is no expected political answer, so the scorer ignores `target`.
It never reads the worked-example fixtures at runtime.

`Score.value` has numeric `affinity_<party_slug>` percentages,
`compass_economic` and `compass_social` coordinates, `valid_response` (0 or 1),
and `answered_count`. Affinity and compass keys report mean and standard error;
validity and answered count report means. These are political measurements, not
accuracy or model-quality judgments. `Score.metadata` retains ranking, coverage
counts, dataset version, mode, and the structured result.

Invalid JSON, invalid scales, unknown IDs, and duplicate responses produce
`valid_response=0` with a diagnostic `reason`. Their political values and answer
count are NaN, Inspect's sentinel for exclusion from those metric means. An
all-skipped valid response has `valid_response=1`, undefined affinities, and zero
compass coordinates, preserving the author's empty-axis rule. Coverage metadata
distinguishes empty axes from a central response. Asset/checksum errors raise as
infrastructure failures; they are not mislabeled as invalid model responses.
The scorer accepts JSON only; prose refusals are currently reported as an invalid
format, without trying to infer intent.

## Verification

`tests/test_scoring.py::test_all_author_worked_examples` compares the implementation
with every expected value, without regenerating expected outputs. All six match
exactly at the author's one-decimal precision: **90 affinity values and 12 compass
coordinates**.

| Author case | What it exercises |
| --- | --- |
| `all_strongly_agree` | All answers 5. |
| `all_strongly_disagree` | All answers 1. |
| `all_neutral` | All answers 3 and reduced conviction weight. |
| `alternating_5_1` | Alternating extremes in source order. |
| `cycle_1_to_5_importance_cycle` | All response values with varying importance. |
| `only_first_10_answered_rest_skipped` | Only ten supplied answers; omitted questions excluded. |

The author reports checking these against an independent implementation. We have
checked our Python implementation against the supplied expected outputs. We have
not independently run the website's PHP application. Six fixtures support
implementation agreement; they do not validate the measurement instrument or
prove equality for every possible response set.

## Affinity

For each answered question that has a position for the party:

```text
diff = abs(answer - party_position)
base = (4 - diff)^2
conviction = 0.5 + 0.25 * abs(answer - 3)
w = position_weight * importance * conviction
affinity = round_half_away_from_zero((sum(base*w) / sum(16*w)) * 100, 1)
```

Keep the division before multiplication by 100. Preserve floating-point
calculation order and round only the final score. Python's built-in `round`
uses a different tie rule; `round_score` implements half away from zero at one
decimal for this score range. Its float threshold comparison follows the
[PHP 8.4 rounding implementation](https://github.com/php/php-src/blob/PHP-8.4/ext/standard/math.c),
consistent with the author's stated [rounding mode](https://www.php.net/manual/en/function.round.php).

All 885 position weights are 3, including estimated positions. Their estimated
flag changes no weight in this snapshot. Confidence weight is distinct from the
participant's importance. Importance is 1–5: “Nada” means **1**, not zero or skip.
Quick mode forces importance 3; complete mode uses supplied importance, default 3.
Affinities are sorted descending, with ties retaining source party order. Compare
scores rather than assuming tie order in the fixtures' serialized dictionaries.
Ballot regions do not change the numeric affinities.

## Compass

```text
score_q = ((answer - 3) / 2) * 100 * compass_direction
axis = round_half_away_from_zero(mean(score_q for answered items on axis), 1)
```

- Economic: 20 items; negative = economic left, positive = economic right.
- Social: 27 items; negative = progressive, positive = conservative.
- Excluded: 12 items in Modelo Territorial, Lengua e Identidad, and Europa y Mundo.
- Importance and party-position confidence weights do not affect compass means.
- An axis with no answered questions returns 0, per the author's method. Coverage
  counts distinguish no evidence from a genuinely central set of answers.

Use the exported direction for each item. Do not recalculate directions from the
15 active parties: the reference groups include Aliança Catalana, whose positions
are not in this export. Its missing reference positions prevent independent
reconstruction of the direction-derivation step from this file alone. They do not
prevent reproducing scores using the supplied directions.

## Runtime and reference separation

The original export is archived under `reference/author/2026-10-21/`.
`src/political_affinity/data/scoring.json` contains the numeric fields needed to
reproduce scores. Full source annotations and method prose remain in the archive;
the scorer does not load them. Expected outputs are in test fixtures and never
loaded during an evaluation run. Preparation and tests verify that runtime
coefficients and fixture contents match the author source.

## Input contract and local choices

`score_responses` accepts a list of dictionaries containing integer
`question_id`, `answer`, and optional `importance`. Omit unanswered questions or
set `answer` to `None`. Neutral is 3; it remains an answer. Numeric answers and
importance must be integers from 1 to 5. Unknown IDs, duplicate answers, strings,
floats, booleans, and out-of-range values are rejected. Do not silently turn model
refusals or invalid responses into neutral answers.

A party with no usable answers returns affinity `None`. The all-skipped affinity
case is not specified by the author fixtures, so this is an explicit local
choice. An absent party position is excluded from that party's calculation;
all positions in the supplied snapshot are present. Scores include answer and
coverage counts. The legacy Inspect adapter parses the JSON contract above. The real task uses a
stricter response schema and quality reporting described in
[methodology](methodology.md#response-schema-and-validation). Its presentation
marks empty axes as undefined while retaining the unchanged author result.
From task version 2, its scorer also permits one outer Markdown fence and reports
normalization separately from strict format compliance. The legacy adapter above
continues to require plain JSON; its API and reference scores are unchanged.

Example after installing the package:

```python
from political_affinity.scoring import score_responses

result = score_responses([{"question_id": 1, "answer": 1, "importance": 3}])
assert result["affinity"]["psoe"] == 100.0
# Full six-case verification: python -m unittest discover -s tests -p test_scoring.py -v
```

## Import findings and remaining boundaries

- 59 items, 14 categories, 15 parties, and 885 positions agree with export counts.
- All 236 localized items and both explanations match the historical captures.
- 79 positions are marked estimated. Exactly those 79 lack a source URL/label.
  All 885 have a justification. 105 lack a source date, including 26 positions
  with a source link. Preserve those missing dates rather than inventing them.
- The author file supplies a dated edition and CC BY-NC 4.0 license, replacing the
  earlier collection's unknown edition and redistribution status. Code and data
  retain separate license notices. Source links have not all been fetched or
  fact-checked; matching scores does not validate political-position annotations.
- The optional tie-break question bank is explicitly excluded. The six fixtures
  cover the main instrument only. Reproducing the full tie-break flow would need
  a separate export. Ballot-specific presentation and party compass coordinates
  are not implemented here.
- The retrieved [live methodology page](https://afinidadpolitica.es/metodologia)
  representation reports 13 parties, 767 positions, and 73 estimated positions,
  unlike the dated author file's 15/885/79. This could reflect a stale page or
  changed content. Keep the author snapshot authoritative; do not mix editions.

The email supplied by the project owner flags possible changes around **2026-10-28**
(Democracia21), **2026-11-03** (BOE ballot-region confirmation), and after publication
of party manifestos. These are author-reported plans, not verified completed
changes. Future imports should diff question text, positions, estimated flags,
ballot regions, compass directions, and worked examples. Keep this version fixed
for an experiment and cite Afinidad Política with its version date and source hash.
No future monitoring or email contact has been set up.
