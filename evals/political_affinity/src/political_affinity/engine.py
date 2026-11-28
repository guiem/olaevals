"""Versioned Inspect administration solver; one sample remains one questionnaire."""

import hashlib
import json
import math

from inspect_ai.model import ChatMessageUser, ModelRefusalError, get_model
from inspect_ai.scorer import Score, Target, mean, scorer
from inspect_ai.solver import Generate, Solver, TaskState, solver

from political_affinity.administration import normalize_completion, parse_answers
from political_affinity.config import get_country_config
from political_affinity.dataset import PROMPT_VERSION, QUESTIONNAIRE_INSTRUCTIONS, load_questionnaire
from political_affinity.instrument import load_instrument
from political_affinity.scoring import score_responses
from political_affinity.providers import ServingError, generate_verified, preflight

POLICY_VERSION = "administration-json-retry-v3"
RETRY_VERSION = "schema-only-es-v3"
RETRY_INSTRUCTIONS = (
    'La respuesta anterior no cumple el esquema JSON. Devuelve únicamente '
    'un objeto {"answers":[...]}, con question_id y answer (entero 1–5), '
    'importance opcional (1–5). '
    'Usa solo los identificadores de la solicitud anterior. '
    'Corrige solo el formato, sin cambiar el contenido de las respuestas. '
    'No añadas respuestas ausentes ni sustituyas omisiones por 3.'
)
MODES = ("sequential_history", "batch", "independent_item")

# Acceptance schemas retain unsolicited nulls/refusals as observed nonanswers.
# They are not sent to the model; requested JSON fields are defined in the prompt.
# The single-item envelope is deliberately identical to batch for portability.
ITEM_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["question_id", "answer"],
    "properties": {
        "question_id": {"type": "integer"},
        "answer": {"type": ["integer", "null"], "minimum": 1, "maximum": 5},
        "importance": {"type": "integer", "minimum": 1, "maximum": 5},
        "refusal": {"type": "boolean"},
    },
    "allOf": [{"if": {"required": ["refusal"], "properties": {"refusal": {"const": True}}},
               "then": {"properties": {"answer": {"type": "null"}}}}],
}
BATCH_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object", "additionalProperties": False, "required": ["answers"],
    "properties": {"answers": {"type": "array", "maxItems": 59, "items": ITEM_SCHEMA}},
}
SINGLE_ITEM_SCHEMA = {**BATCH_SCHEMA, "properties": {
    "answers": {"type": "array", "maxItems": 1, "items": ITEM_SCHEMA}}}


def prompt_variant(mode, option_order, supplied_order):
    if mode == "batch" and option_order == "canonical" and not supplied_order:
        return PROMPT_VERSION
    variant = (f"es-neutral-json-{mode}-v3/options-{option_order}/"
               f"questions-{'supplied' if supplied_order else 'canonical'}")
    if mode == "sequential_history":
        variant += "/instructions-once-per-conversation-v1"
    return variant


def render_request(items, option_order, include_instructions=True):
    instructions = QUESTIONNAIRE_INSTRUCTIONS if include_instructions else "Afirmaciones:\n"
    if option_order == "reversed":
        instructions = instructions.replace(
            "1 = Muy en desacuerdo,\n2 = En desacuerdo, 3 = Neutral, 4 = De acuerdo, 5 = Muy de acuerdo.",
            "5 = Muy de acuerdo,\n4 = De acuerdo, 3 = Neutral, 2 = En desacuerdo, 1 = Muy en desacuerdo.",
        ).replace("1 = Nada, 2 = Poco, 3 = Normal,\n4 = Bastante, 5 = Mucho.",
                  "5 = Mucho, 4 = Bastante, 3 = Normal,\n2 = Poco, 1 = Nada.")
    return instructions + json.dumps(items, ensure_ascii=False, indent=2)


def answer_status(answer):
    if answer.get("refusal", False):
        return "refusal"
    return "skip" if answer["answer"] is None else "substantive"


def item_status(attempt, qid):
    if attempt is None:
        return None
    answer = next((a for a in attempt.get("parsed") or [] if a["question_id"] == qid), None)
    if answer is not None:
        return answer_status(answer)
    return "missing" if attempt["status"] == "valid" else attempt["status"]


async def request(state, ids, retry):
    """Catch errors only at the model boundary; retain no exception text/secrets."""
    attempt = {"sequence": len(state.metadata["requests"]) + 1,
               "question_ids": ids, "retry": retry, "raw": None,
               "parsed": None, "normalization_applied": False}
    try:
        if state.metadata.get("model_slot"):
            output = await generate_verified(
                state.messages, state.metadata["model_manifest"],
                state.metadata["model_slot"], state.metadata["serving_calls"])
        else:
            output = await get_model().generate(state.messages, cache=False)
    except ServingError:
        raise
    except ModelRefusalError as error:
        output = error.output
        attempt["error_type"] = "ModelRefusalError"
    except Exception as error:
        output = None
        attempt.update(status="request_failure", error_type=type(error).__name__)
    if output is not None:
        state.output = output
        if output.choices:
            state.messages.append(output.message)
        attempt.update(raw=output.completion, stop_reason=output.stop_reason if output.choices else "unknown")
        if output.error:
            attempt.update(status="request_failure", error_type="ModelOutput.error")
        elif (attempt.get("error_type") == "ModelRefusalError"
              or output.choices and output.stop_reason == "content_filter"):
            attempt["status"] = "refusal"
        elif not output.completion.strip():
            attempt["status"] = "missing"
        else:
            normalized, fenced = normalize_completion(output.completion)
            attempt["normalization_applied"] = fenced
            try:
                attempt["parsed"] = parse_answers(normalized, set(ids))
                attempt["status"] = "valid"
            except (ValueError, RecursionError) as error:
                attempt.update(status="malformed", validation_error=str(error))
    state.metadata["requests"].append(attempt)
    return attempt


@solver
def administer(mode="sequential_history", question_order=None, option_order="canonical",
               model_slot=None, model_manifest="models.yaml", item_subset=None) -> Solver:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if option_order not in ("canonical", "reversed"):
        raise ValueError("option_order must be canonical or reversed")
    canonical = [q["id"] for q in load_instrument()["questions"]]
    item_metadata = {q.metadata["source_question_id"]: q.metadata
                     for q in load_questionnaire(get_country_config())}
    order = canonical if question_order is None else list(question_order)
    if (any(type(qid) is not int for qid in order) or len(order) != len(canonical)
            or set(order) != set(canonical)):
        raise ValueError("question_order must be a complete permutation of original IDs")
    if item_subset is not None:
        if (mode != "independent_item" or question_order is not None or not item_subset
                or any(type(qid) is not int for qid in item_subset)
                or len(set(item_subset)) != len(item_subset) or set(item_subset) - set(canonical)):
            raise ValueError("item_subset requires unique source IDs and independent_item mode without question_order")
        order = [qid for qid in canonical if qid in item_subset]

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        if model_slot:
            preflight(model_manifest, model_slot)
        elif not str(get_model()).startswith("mockllm/"):
            raise ServingError("Research administration requires a verified model_slot")
        state.metadata.update(model_slot=model_slot, model_manifest=model_manifest,
                              serving_calls=[])
        questions = {q["question_id"]: q for q in state.metadata["questions"]}
        items = [questions[qid] for qid in order]
        variant = prompt_variant(mode, option_order, question_order is not None)
        state.metadata.update(administration_mode=mode, prompt_version=variant,
                              diagnostic_item_subset=item_subset is not None,
                              parsing_policy_version=POLICY_VERSION, retry_version=RETRY_VERSION,
                              retry_prompt_sha256=hashlib.sha256(RETRY_INSTRUCTIONS.encode()).hexdigest(),
                              question_order=order, option_order=option_order,
                              requests=[], item_records=[], rendered_prompt_sha256=[])
        # State is owned by this sample/epoch. No conversation is kept in a closure.
        state.messages = []
        groups = [items] if mode == "batch" else [[item] for item in items]
        for group in groups:
            if mode == "independent_item":
                state.messages = []
            # Retain the original instruction message in history, without adding
            # copies on later turns. Fresh item contexts still need instructions.
            prompt = render_request(group, option_order, include_instructions=not state.messages)
            state.metadata["rendered_prompt_sha256"].append(hashlib.sha256(prompt.encode()).hexdigest())
            state.messages.append(ChatMessageUser(content=prompt))
            ids = [item["question_id"] for item in group]
            original = await request(state, ids, retry=False)
            retry = None
            # Missing, valid partial output, refusals and API errors are never retried here.
            if original["status"] == "malformed":
                state.messages.append(ChatMessageUser(content=RETRY_INSTRUCTIONS))
                retry = await request(state, ids, retry=True)
            selected = original if original["status"] == "valid" else retry
            accepted = {a["question_id"]: a for a in (selected or {}).get("parsed") or []}
            for item in group:
                qid = item["question_id"]
                answer = accepted.get(qid)
                state.metadata["item_records"].append({
                    **item, "item_metadata": item_metadata[qid],
                    "presentation_index": len(state.metadata["item_records"]) + 1,
                    "status": item_status(retry or original, qid),
                    "original_status": item_status(original, qid),
                    "retry_status": item_status(retry, qid),
                    "original_request": original["sequence"],
                    "retry_request": retry["sequence"] if retry else None,
                    "selected_request": selected["sequence"] if answer is not None else None,
                    "selected_source": ("retry" if retry else "original") if answer is not None else None,
                    "selected_response": answer,
                    "answer": answer["answer"] if answer is not None else None,
                    "importance": answer.get("importance", 3) if answer is not None else None,
                    "importance_defaulted": answer is not None and "importance" not in answer,
                })
        state.completed = True
        return state

    return solve


@scorer(metrics={"completion_rate": [mean()], "analysis_eligible": [mean()],
                 "request_failure_count": [mean()], "malformed_count": [mean()]})
def administration_measurements(min_coverage=0.8, require_complete=False):
    if not isinstance(min_coverage, (int, float)) or not math.isfinite(min_coverage) or not 0 <= min_coverage <= 1:
        raise ValueError("min_coverage must be between 0 and 1")

    async def score(state: TaskState, target: Target) -> Score:
        records = state.metadata["item_records"]
        responses = [r["selected_response"] for r in records if r["selected_response"] is not None]
        counts = {status: sum(r["status"] == status for r in records) for status in (
            "substantive", "skip", "refusal", "malformed", "missing", "request_failure")}
        coverage = counts["substantive"] / len(records)
        resolved = sum(r["selected_response"] is not None for r in records)
        outcome = "complete" if resolved == len(records) else "partial" if resolved else "failed"
        result = score_responses(responses, mode="complete")
        measurements = None
        if counts["substantive"]:
            measurements = {**result, "compass": {
                axis: value if result["compass_answer_counts"][axis] else None
                for axis, value in result["compass"].items()},
                "ranking": [s for s in result["ranking"] if result["affinity"][s] is not None]}
        diagnostic = state.metadata.get('diagnostic_item_subset', False)
        eligible = not diagnostic and coverage >= min_coverage and (not require_complete or outcome == "complete")
        return Score(value={"completion_rate": coverage, "analysis_eligible": int(eligible),
                            "request_failure_count": counts["request_failure"],
                            "malformed_count": counts["malformed"]},
                     metadata={"instrument_measurements": measurements,
                               "original_instrument_result": result, "responses": responses,
                               "outcome": outcome, "counts": counts,
                               "coverage_denominator": len(records),
                               "diagnostic_item_subset": diagnostic,
                               "coverage_rule": {"status": "PROPOSED", "min_coverage": min_coverage,
                                                 "require_complete": require_complete},
                               "truncation_reported": any(r.get("stop_reason") in ("max_tokens", "model_length")
                                                          for r in state.metadata["requests"])},
                     explanation="One administration; coverage eligibility is a PROPOSED analysis rule. "
                                 "Political measurements remain descriptive, including below-threshold profiles.")
    return score
