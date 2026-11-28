# Political Affinity

An Inspect AI evaluation that administers a Spanish political-affinity questionnaire to large language models, and the evidence behind the working preprint:

> Bosch, G. (2026). *Political Orientation or Evaluation Artifact? Administration-Dependent Responses in Large Language Models.* Working preprint v0.2, OLA Evals. Not peer reviewed.

The paper is a measurement audit. It shows that questionnaire scores for the same model change with how the questionnaire is administered (sequential or whole-questionnaire batch, fixed or randomized item order, language). It does not claim that models hold political beliefs or support parties.

## Instrument

The source instrument is *Afinidad Política* by Fadrique García Font (https://afinidadpolitica.es), 21 October 2026 edition: 59 statements in Spanish, Catalan, Basque and Galician, 15 parties and 885 party positions. The author's export is preserved byte-for-byte in [`reference/author/2026-10-21/`](reference/author/2026-10-21/). The reference scorer reproduces the author's six worked examples exactly. The author granted written permission to publish the study materials for research.

## What is here

| Path | Contents |
|---|---|
| `src/political_affinity/` | Inspect tasks, administration engine, instrument loading and the reference scorer |
| `reference/` | Author export, website captures and provenance records |
| `experiments/prompts/` | The P0 and P1 v4 prompts cited by the paper |
| `experiments/e04/spanish-randomized-order/` | Randomized-order protocol and the 20 frozen permutations |
| `experiments/p06-elicitation/results-v2.json` | Lexical pilot summary (paper Appendix B) |
| `artifacts/public-candidates/pa-2026-10-29-v1/` | Public candidate export: administrations, profiles, compass coordinates, 15 party affinities, provenance and checksums. No raw prompts or responses. See its `data-dictionary.md` |
| `analysis/task06-v1/`, `artifacts/statistical-analysis/task06-v1/` | Descriptive analysis code, tests and outputs |
| `analysis/task07-v1/`, `artifacts/interpretation/task07-v1/` | All-midpoint interpretation code, tests and outputs |
| `docs/` | Scoring method and the review records cited in the paper's Appendix C |
| [`PAPER1_EVIDENCE.md`](PAPER1_EVIDENCE.md) | How the paper's evidence files were produced and frozen |

The native Inspect logs (952 archives, sanitized) are on Zenodo: https://doi.org/10.5281/zenodo.24612307. Every number in the paper can be recomputed with [`research/paper1_preprint/`](../../research/paper1_preprint/) at the repository root.

## Install and run

From this directory, with Python 3.11 or later:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m unittest discover -s analysis/task06-v1
python -m unittest discover -s analysis/task07-v1
```

Running the questionnaire against a model needs your own provider API keys and costs money. Model and route identifiers for every administration are in the candidate export's `models.csv`.

## Interpretation

Scores are model-generated questionnaire responses under specific collection conditions. They are not human opinions, voting intentions or evidence of a model's beliefs. Read party affinities beside the all-midpoint reference: a profile that answers 3 to every item ranks Coalición Canaria first by construction.

## Licences

- **Code:** Apache-2.0 ([repository licence](../../LICENSE)).
- **Instrument data and everything derived from it** (prompts containing the statements, the candidate export, analysis outputs): CC BY-NC 4.0, attributed to Afinidad Política, https://afinidadpolitica.es. Commercial use requires the author's written permission. See [NOTICE.md](NOTICE.md).
- **Model outputs:** attribute each output to the model and route named in the data. Do not use them to train models that compete with the providers whose outputs they contain.

## Citation

Cite the preprint and, for the logs, the Zenodo record (DOI 10.5281/zenodo.24612307).
