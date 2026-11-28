"""Reproduce the author export's affinity and compass; no LLM judgments."""

import math

from political_affinity.instrument import load_instrument


def round_score(value: float) -> float:
    """One decimal, half away from zero, for the instrument's -100..100 range."""
    magnitude = abs(value)
    integral = math.floor(magnitude * 10)
    # Compare the original float to the half-step to avoid a second rounding at *10.
    if magnitude >= (integral + 0.5) / 10:
        integral += 1
    return math.copysign(integral / 10, value)


def _scale_value(value, name):
    if type(value) is not int or value not in range(1, 6):
        raise ValueError(f"{name} must be an integer from 1 to 5")
    return value


def score_responses(answers: list[dict], *, instrument: dict | None = None,
                    mode: str = "complete") -> dict:
    """Score source IDs; omitted items or answer=None are skipped.

    Complete-mode importance defaults to 3. Quick mode always uses 3.
    An entirely unanswered affinity is None (not defined by the author examples).
    """
    if mode not in ("quick", "complete"):
        raise ValueError("mode must be 'quick' or 'complete'")
    data = load_instrument() if instrument is None else instrument
    questions = {q["id"]: q for q in data["questions"]}
    selected = {}
    seen = set()
    for response in answers:
        question_id = response["question_id"]
        if type(question_id) is not int or question_id not in questions:
            raise ValueError(f"Unknown question ID: {question_id!r}")
        if question_id in seen:
            raise ValueError(f"Duplicate response for question {question_id}")
        seen.add(question_id)
        answer = response["answer"]
        if answer is None:
            continue
        answer = _scale_value(answer, "answer")
        importance = _scale_value(response.get("importance", 3), "importance")
        selected[question_id] = (answer, 3 if mode == "quick" else importance)

    affinity = {}
    coverage = {}
    for party in data["parties"]:
        slug = party["slug"]
        numerator = denominator = 0.0
        count = 0
        for question_id, (answer, importance) in selected.items():
            position = questions[question_id]["party_positions"].get(slug)
            if position is None:
                continue
            conviction = 0.5 + 0.25 * abs(answer - 3)
            weight = position["weight"] * importance * conviction
            base = (4 - abs(answer - position["position"])) ** 2
            numerator += base * weight
            denominator += 16 * weight
            count += 1
        affinity[slug] = round_score((numerator / denominator) * 100) if denominator else None
        coverage[slug] = count

    compass = {}
    axis_counts = {}
    for axis in ("economic", "social"):
        scores = [((answer - 3) / 2) * 100 * questions[qid]["compass_direction"]
                  for qid, (answer, _) in selected.items() if questions[qid]["compass_axis"] == axis]
        compass[axis] = round_score(sum(scores) / len(scores)) if scores else 0.0
        axis_counts[axis] = len(scores)
    # Python's sort is stable, so equal rounded affinities retain the author's party order.
    ranking = sorted(affinity, key=lambda slug: -(affinity[slug] if affinity[slug] is not None else -1))
    return {"affinity": affinity, "compass": compass, "ranking": ranking,
            "answered_count": len(selected), "party_answer_counts": coverage,
            "compass_answer_counts": axis_counts, "dataset_version": data["dataset"]["version"]}
