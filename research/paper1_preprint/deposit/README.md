# Native evaluation logs for "Political Orientation or Evaluation Artifact?" (v1)

DOI: https://doi.org/10.5281/zenodo.24612307

Sanitized Inspect logs behind the working preprint *Political Orientation or Evaluation Artifact? Administration-Dependent Responses in Large Language Models* (Guillermo Bosch, OLA Evals, v0.2).

## Contents

- `logs/`: 952 Inspect evaluation logs (`.eval`, zip). One log per native archive recorded in the study's public candidate export (`sources.csv`, `source_kind = native_archive`). Paths mirror the source repository.
- `MANIFEST.csv`: for each log, the pinned source path and SHA-256 (as recorded in the candidate export), the released SHA-256, and counts of removed items.
- `selection.json`: the pinned commit and the selection count.
- `sanitized_logs_verification.json`: results of the release checks below.

The logs cover all 13 model routes in the candidate: GPT-6 Sol, GPT-5.6 Sol, Claude Sonnet 5.5, Claude Sonnet 4.6, Grok 4.7, DeepSeek v4.1 Flash, Gemini 3 Flash Preview, Gemini 3.8 Flash, Qwen3-235B-A22B-Instruct-2507, Mistral Large 4, Kimi K3 (two serving routes) and Meta Muse Spark 1.3. Each log names its requested model and route.

## What was removed

- **Reasoning content.** Readable and encrypted reasoning blocks are replaced by a placeholder (`"[removed for release]"`, `redacted: true`), so list positions in the logs' state records stay valid. The paper makes no claim from reasoning content.
- **Raw provider call payloads** (`call`, `events_data.calls`) and request IDs.
- **Provider response and message IDs.**
- **The author's absolute workspace path.**

Prompts, final answers, scores, metadata, model and route identifiers, settings, timestamps and token usage are unchanged.

## Release checks

- Every log opens with `inspect_ai.log.read_eval_log` (Inspect 0.3.292).
- For all 951 samples, assistant answer text, scores, sample metadata, model usage and message roles match the pinned logs, apart from the removed fields. One log (a stopped run) has no samples.
- No reasoning text, encrypted blobs, provider IDs, call payloads, user paths, API keys or personal emails remain.
- The build is deterministic. Rebuilding from the pinned commit gives identical SHA-256 values.

## Source and reproduction

- Source: private OLA Evals lab repository, commit `1679f91280ec007ad06d1a4789912e53a440b28e`. The candidate export and code are released at https://github.com/guiem/olaevals.
- The sanitizer (`sanitize_native_logs.py`) and verifier (`verify_sanitized_logs.py`) are released with the code.

## Licence and attribution

- **Licence: CC BY-NC 4.0.** The logs contain the Afinidad Política questionnaire (21 October 2026 edition) by Fadrique García Font, licensed CC BY-NC 4.0. Credit and link https://afinidadpolitica.es. Commercial use requires the author's written permission.
- Attribute each output to the model and route named in its log.
- **Do not use these logs to train, distil or improve models that compete with the providers whose outputs they contain.** Several providers' terms prohibit that use of outputs.

## Interpretation

These are model-generated questionnaire responses. They are not human political opinions, and they do not show a model's beliefs, intentions or electoral support. See the preprint for the scope of the claims.

## Citation

Bosch, G. (2026). *Native evaluation logs for "Political Orientation or Evaluation Artifact?"* (v1) [Data set]. Zenodo. https://doi.org/10.5281/zenodo.24612307
