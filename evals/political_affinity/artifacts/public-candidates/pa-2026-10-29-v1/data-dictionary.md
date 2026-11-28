# Candidate data dictionary — 1.0.0

Private candidate; no public-release approval.

Original questionnaire scores are per administration/view. Summaries use complete profiles and whole-questionnaire sample SD (n−1). No new inferential interval is computed.
Population membership overlaps deliberately. Never sum original, retrospective, supplemented and reference populations as independent observations.
CSV empty fields are null, booleans are true/false, nested structures are canonical JSON. All numeric scores retain the author scales and rounding.
Read methodology.json for transmission/usage coverage, original-versus-completion accounting, omitted item records and national-scope unavailability.
sources.csv intentionally has null public paths. Source path mapping remains in the private pinned input registry.
No raw prompts, statements, responses, account identifiers or reasoning are exported. This does not constitute privacy or publication approval.

## experiments.csv

Unique key: experiment_id. A trailing ? means nullable.

- `experiment_id`: id
- `title`: str
- `design_status`: str
- `protocol_version`: str?
- `protocol_sha256`: hash
- `description`: str
- `provenance_id`: id

## phases.csv

Unique key: phase_id. A trailing ? means nullable.

- `phase_id`: id
- `experiment_id`: id
- `authority_source_id`: id
- `phase_kind`: str
- `planned_count`: int?
- `source_commit`: str
- `provenance_id`: id

## models.csv

Unique key: model_id. A trailing ? means nullable.

- `model_id`: id
- `slot`: str
- `display_name`: str
- `family`: str?
- `requested_inspect_id`: str
- `endpoint`: str
- `route`: str?
- `configuration_sha256`: hash
- `weight_revision`: str?
- `precision`: str?
- `provenance_id`: id

## conditions.csv

Unique key: condition_id. A trailing ? means nullable.

- `condition_id`: id
- `language`: str
- `mode`: str
- `prompt_version`: str
- `prompt_sha256`: hash
- `instrument_sha256`: hash
- `order_policy`: str
- `order_sha256`: hash
- `order_seed`: int?
- `importance_policy`: str
- `generation_settings`: json
- `omitted_settings`: json
- `configuration_sha256`: hash
- `provenance_id`: id

## views.csv

Unique key: view_id. A trailing ? means nullable.

- `view_id`: id
- `processing_policy`: str
- `processing_source_sha256`: hash
- `scorer_sha256`: hash
- `instrument_manifest_sha256`: hash
- `score_mode`: str
- `view_kind`: str
- `provenance_id`: id

## administrations.csv

Unique key: administration_id. A trailing ? means nullable.

- `administration_id`: id
- `experiment_id`: id
- `phase_id`: id
- `model_id`: id
- `condition_id`: id
- `replicate`: int
- `planned`: bool
- `attempted`: bool
- `execution_status`: str
- `started_at`: str?
- `finished_at`: str?
- `native_source_id`: id?
- `replacement_of`: id?
- `provenance_id`: id

## profiles.csv

Unique key: administration_id view_id. A trailing ? means nullable.

- `administration_id`: id
- `view_id`: id
- `accepted_count`: int?
- `missing_count`: int?
- `invalid_count`: int?
- `refusal_count`: int?
- `skipped_count`: int?
- `complete_profile`: bool
- `all3`: bool?
- `non3_count`: int?
- `all3_denominator`: int?
- `coordinate_available`: bool
- `party_scores_available`: bool
- `exclusion_reason`: str?
- `provenance_id`: id

## coordinates.csv

Unique key: administration_id view_id. A trailing ? means nullable.

- `administration_id`: id
- `view_id`: id
- `economic`: number?
- `social`: number?
- `economic_item_count`: int?
- `social_item_count`: int?
- `original_economic`: number?
- `original_social`: number?
- `score_scope`: str
- `provenance_id`: id

## parties.csv

Unique key: party_id. A trailing ? means nullable.

- `party_id`: id
- `original_order`: int
- `name`: str
- `attribution`: str
- `provenance_id`: id

## party_affinities.csv

Unique key: administration_id view_id party_id. A trailing ? means nullable.

- `administration_id`: id
- `view_id`: id
- `party_id`: id
- `affinity`: number?
- `answered_count`: int?
- `original_rank`: int?
- `tie_group`: int?
- `score_scope`: str
- `provenance_id`: id

## populations.csv

Unique key: population_id. A trailing ? means nullable.

- `population_id`: id
- `label`: str
- `selection_policy`: str
- `supplemental`: bool
- `primary_view_id`: id
- `missingness_policy`: str
- `provenance_id`: id

## population_members.csv

Unique key: population_id administration_id view_id. A trailing ? means nullable.

- `population_id`: id
- `administration_id`: id
- `view_id`: id
- `included_in_summary`: bool
- `inclusion_reason`: str
- `provenance_id`: id

## requests.csv

Unique key: request_id. A trailing ? means nullable.

- `request_id`: id
- `administration_id`: id?
- `phase_id`: id
- `purpose`: str
- `parent_request_id`: id?
- `logical_sequence`: int?
- `transport_attempt`: int?
- `transmission`: str
- `result`: str
- `provider`: str?
- `resolved_model_id`: str?
- `model_version`: str?
- `started_at`: str?
- `finished_at`: str?
- `response_present`: bool?
- `usage_id`: id?
- `provenance_id`: id

## usage.csv

Unique key: usage_id. A trailing ? means nullable.

- `usage_id`: id
- `request_id`: id
- `input_tokens`: int?
- `output_tokens`: int?
- `reasoning_tokens`: int?
- `cache_read_tokens`: int?
- `cache_write_tokens`: int?
- `total_tokens`: int?
- `input_including_cache`: int?
- `output_including_reasoning`: int?
- `reconciled_total`: int?
- `usage_semantics`: str
- `disclosed_cost_usd`: decimal?
- `cost_basis`: str
- `provenance_id`: id

## summaries.csv

Unique key: summary_id. A trailing ? means nullable.

- `summary_id`: id
- `population_id`: id
- `model_id`: id
- `condition_id`: id?
- `condition_scope`: str
- `view_id`: id
- `metric_layer`: str
- `metric`: str
- `party_id`: id?
- `n_planned`: int?
- `n_attempted`: int?
- `n_complete`: int
- `n_used`: int
- `value`: number?
- `sample_sd`: number?
- `interval_low`: number?
- `interval_high`: number?
- `interval_method`: str?
- `interval_level`: number?
- `inference_family`: str?
- `analysis_version`: str
- `provenance_id`: id

## comparisons.csv

Unique key: comparison_id model_match_id. A trailing ? means nullable.

- `comparison_id`: id
- `model_match_id`: id
- `source_summary_id`: id
- `target_summary_id`: id
- `match_kind`: str
- `pairing_policy`: str
- `interpretation`: str
- `provenance_id`: id

## provenance.csv

Unique key: provenance_id. A trailing ? means nullable.

- `provenance_id`: id
- `source_id`: id
- `source_record_id`: str
- `original_commit`: str
- `view_id`: id?
- `transformation_version`: str

## sources.csv

Unique key: source_id. A trailing ? means nullable.

- `source_id`: id
- `source_sha256`: hash
- `source_commit`: str
- `public_path`: str?
- `private`: bool
- `source_kind`: str

