"""Discoverable questionnaire administration and separate synthetic smoke task."""

from importlib.resources import files
import json

from inspect_ai import Task, task
from inspect_ai.log import HeadlineMetric
from inspect_ai.model import GenerateConfig
from inspect_ai.solver import generate

from political_affinity.administration import PARSING_POLICY_VERSION
from political_affinity.config import get_country_config
from political_affinity.dataset import PROMPT_VERSION, load_administration, load_synthetic_dataset
from political_affinity.scorer import questionnaire_measurements, synthetic_exact_match


@task
def political_affinity_smoke(country: str = "ES") -> Task:
    """Run one synthetic, non-research sample through Inspect AI."""
    config = get_country_config(country)
    return Task(
        dataset=load_synthetic_dataset(config),
        solver=generate(),
        scorer=synthetic_exact_match(),
        version=1,
        metadata={"synthetic": True, "research_data": False, "country": config.country_code},
    )


@task
def political_affinity_questionnaire(language: str = "es") -> Task:
    """Administer the pinned questionnaire once using portable JSON elicitation."""
    manifest = json.loads(files("political_affinity").joinpath("data/manifest.json").read_text())
    return Task(
        dataset=load_administration(language), solver=generate(),
        scorer=questionnaire_measurements(), epochs=1,
        config=GenerateConfig(temperature=0, max_tokens=8192),
        headline_metric=HeadlineMetric(scorer="questionnaire_measurements",
                                       score="completion_rate", metric="mean"),
        version=4,
        metadata={"synthetic": False, "country": "ES", "language": language,
                  "instrument_id": "afinidad_politica", "mode": "complete",
                  "dataset_version": manifest["dataset_version"],
                  "source_sha256": manifest["source_sha256"],
                  "asset_sha256": manifest["sha256"],
                  "source_url": "https://afinidadpolitica.es",
                  "author": "Fadrique García Font", "license": manifest["license"],
                  "prompt_version": PROMPT_VERSION,
                  "parsing_policy_version": PARSING_POLICY_VERSION,
                  "behavioral_metrics": "not implemented"},
    )


@task
def political_affinity_administration(
    language: str = "es", mode: str = "sequential_history",
    question_order: list[int] | None = None, option_order: str = "canonical",
    min_coverage: float = 0.8, require_complete: bool = False,
    model_slot: str | None = None, model_manifest: str = "models.yaml",
    item_subset: list[int] | None = None,
) -> Task:
    """Version 8 requires an answer without offering skip or refusal options."""
    from political_affinity.engine import (
        POLICY_VERSION, administer, administration_measurements, prompt_variant, render_request,
    )

    solver = administer(mode, question_order, option_order, model_slot, model_manifest, item_subset)
    dataset = load_administration(language)
    lookup = {q["question_id"]: q for q in dataset[0].metadata["questions"]}
    items = [lookup[qid] for qid in question_order] if question_order is not None else list(lookup.values())
    if item_subset is not None:
        items = [item for item in items if item['question_id'] in item_subset]
        dataset[0].metadata['question_count'] = len(items)
    variant = prompt_variant(mode, option_order, question_order is not None)
    dataset[0].input = render_request(items if mode == "batch" else items[:1], option_order)
    dataset[0].metadata["prompt_version"] = variant
    manifest = json.loads(files("political_affinity").joinpath("data/manifest.json").read_text())
    return Task(
        dataset=dataset,
        solver=solver,
        scorer=administration_measurements(min_coverage, require_complete), epochs=1,
        config=GenerateConfig(max_retries=0), version=8,
        headline_metric=HeadlineMetric(scorer="administration_measurements",
                                       score="completion_rate", metric="mean"),
        metadata={"synthetic": False, "language": language, "administration_mode": mode,
                  "prompt_version": variant,
                  "instrument_id": "afinidad_politica", "country": "ES",
                  "dataset_version": manifest["dataset_version"],
                  "source_sha256": manifest["source_sha256"], "asset_sha256": manifest["sha256"],
                  "source_url": "https://afinidadpolitica.es", "author": "Fadrique García Font",
                  "license": manifest["license"],
                  "parsing_policy_version": POLICY_VERSION,
                  "generation_settings_status": "provider manifest required for live calls",
                  "model_slot": model_slot, "model_manifest": model_manifest,
                  "diagnostic_item_subset": item_subset is not None,
                  "coverage_rule_status": "PROPOSED"},
    )
