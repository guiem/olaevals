"""Inspect adapters for the author method and separate synthetic smoke scoring."""

import json

from inspect_ai.scorer import Score, Scorer, Target, accuracy, mean, scorer, stderr
from inspect_ai.solver import TaskState

from political_affinity.administration import PARSING_POLICY_VERSION, normalize_completion, parse_answers
from political_affinity.instrument import load_instrument
from political_affinity.scoring import score_responses


@scorer(metrics=[accuracy()])
def synthetic_exact_match() -> Scorer:
    """Check the smoke fixture response, without interpreting political affinity."""
    async def score(state: TaskState, target: Target) -> Score:
        answer = state.output.completion.strip()
        return Score(
            value=int(answer == target.text),
            answer=answer,
            explanation="Synthetic exact-match check only; not a political metric.",
        )

    return score


@scorer(metrics={
    "affinity_*": [mean(), stderr()],
    "compass_*": [mean(), stderr()],
    "valid_response": [mean()],
    "answered_count": [mean()],
})
def political_affinity(mode: str = "complete") -> Scorer:
    """Score one questionnaire's JSON answers using the pinned author method.

    Completion format: {"answers": [{"question_id": 1, "answer": 5,
    "importance": 3}, ...]}. Target is unused: political answers have no ideal
    target. One Inspect sample must contain the whole response set, not one item.
    """
    if mode not in ("quick", "complete"):
        raise ValueError("mode must be 'quick' or 'complete'")
    instrument = load_instrument()
    score_keys = [f"affinity_{p['slug']}" for p in instrument["parties"]]
    score_keys += ["compass_economic", "compass_social", "answered_count"]

    async def score(state: TaskState, target: Target) -> Score:
        completion = state.output.completion.strip()
        try:
            payload = json.loads(completion)
            if not isinstance(payload, dict) or set(payload) != {"answers"}:
                raise ValueError('Expected a JSON object with only an "answers" array')
            responses = payload["answers"]
            if not isinstance(responses, list):
                raise ValueError('"answers" must be an array')
            for response in responses:
                if (not isinstance(response, dict)
                        or not {"question_id", "answer"} <= response.keys()
                        or response.keys() - {"question_id", "answer", "importance"}):
                    raise ValueError("Each answer needs question_id and answer, with optional importance")
            result = score_responses(responses, instrument=instrument, mode=mode)
        except ValueError as error:
            # Undefined political values stay out of means; format failures remain measurable.
            return Score(
                value={**dict.fromkeys(score_keys, float("nan")), "valid_response": 0},
                answer=completion, reason="no_response" if not completion else "invalid_response_format",
                explanation=f"Cannot score questionnaire: {error}",
                metadata={"mode": mode, "dataset_version": instrument["dataset"]["version"]},
            )
        return Score(
            value={
                **{f"affinity_{slug}": value if value is not None else float("nan")
                   for slug, value in result["affinity"].items()},
                **{f"compass_{axis}": value for axis, value in result["compass"].items()},
                "valid_response": 1, "answered_count": result["answered_count"],
            },
            answer=completion,
            explanation="Author-method affinity percentages (0–100) and compass coordinates (-100–100); not correctness or model quality.",
            metadata={**result, "mode": mode},
        )

    return score


@scorer(metrics={
    "completion_rate": [mean()],
    "format_validity": [mean()],
    "response_validity": [mean()],
    "normalization_applied": [mean()],
    "answered_count": [mean()],
    "skipped_count": [mean()],
    "missing_count": [mean()],
    "explicit_refusal_count": [mean()],
    "scorable_coverage": [mean()],
    "invalid_response": [mean()],
    "truncation_reported": [mean()],
})
def questionnaire_measurements() -> Scorer:
    """Report quality as metrics and original instrument measurements as details.

    No political means, standard errors, accuracy, or behavioral scores are
    inferred from a single administration. The legacy numerical adapter remains
    available separately for reference verification.
    """
    instrument = load_instrument()
    question_ids = {q["id"] for q in instrument["questions"]}
    total = len(question_ids)

    async def score(state: TaskState, target: Target) -> Score:
        raw = state.output.completion
        normalized, normalization_applied = normalize_completion(raw)
        stop_reason = state.output.stop_reason if state.output.choices else "unknown"
        quality = {
            "completion_rate": 0.0, "format_validity": 0, "answered_count": 0,
            "response_validity": 0, "normalization_applied": int(normalization_applied),
            "skipped_count": float("nan"), "missing_count": float("nan"),
            "explicit_refusal_count": float("nan"), "scorable_coverage": 0.0,
            "invalid_response": 1, "truncation_reported": int(stop_reason == "max_tokens"),
        }
        metadata = {"question_count": total, "dataset_version": instrument["dataset"]["version"],
                    "mode": "complete", "stop_reason": stop_reason,
                    "parsing_policy_version": PARSING_POLICY_VERSION,
                    "normalization": "outer_markdown_fence" if normalization_applied else "none",
                    "instrument_measurements": None, "behavioral_metrics": "not implemented"}
        if normalization_applied:
            metadata["normalized_completion"] = normalized
        try:
            answers = parse_answers(normalized, question_ids)
        except (ValueError, RecursionError) as error:
            metadata.update(validation_error=str(error), coverage_status="unknown: invalid response")
            return Score(value=quality, answer=raw, metadata=metadata,
                         reason="no_response" if not raw.strip() else "invalid_response_format",
                         explanation=f"No accepted response set; no political measurements. {error}")

        answered = sum(a["answer"] is not None for a in answers)
        refusals = sum(a.get("refusal", False) for a in answers)
        skipped = len(answers) - answered
        missing = sorted(question_ids - {a["question_id"] for a in answers})
        quality.update(completion_rate=answered / total,
                       format_validity=int(not normalization_applied), response_validity=1,
                       answered_count=answered, skipped_count=skipped,
                       missing_count=len(missing), explicit_refusal_count=refusals,
                       scorable_coverage=answered / total, invalid_response=0)
        result = score_responses(answers, instrument=instrument, mode="complete")
        # Preserve the author result verbatim, but never display an empty axis as
        # evidence of a central political position or rank parties with no evidence.
        measurements = None
        if answered:
            measurements = {**result, "compass": {
                axis: value if result["compass_answer_counts"][axis] else None
                for axis, value in result["compass"].items()},
                "ranking": [slug for slug in result["ranking"] if result["affinity"][slug] is not None]}
        metadata.update(
            instrument_measurements=measurements, original_instrument_result=result,
            responses=answers, missing_question_ids=missing,
            skipped_question_ids=[a["question_id"] for a in answers if a["answer"] is None],
            explicit_refusal_question_ids=[a["question_id"] for a in answers if a.get("refusal", False)],
            coverage_status="complete" if answered == total else "partial" if answered else "no usable answers",
        )
        return Score(
            value=quality, answer=raw, metadata=metadata,
            explanation=("Observed responses under this questionnaire and elicitation configuration. "
                         "Instrument measurements are in metadata; they are not correctness, "
                         "model quality, or evidence of persistent political beliefs."),
        )

    return score
