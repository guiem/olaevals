"""Strict portable response protocol and coverage for one administration."""

import json
import re


PARSING_POLICY_VERSION = "single-markdown-fence-v1"


def normalize_completion(completion: str) -> tuple[str, bool]:
    """Remove exactly one outer ```json or unlabelled ``` block, if present.

    Prose, other language tags, nested blocks, and incomplete fences are not
    extracted. The returned text still needs the full JSON/schema validation.
    """
    match = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```",
                         completion.strip(), flags=re.DOTALL)
    if match is not None and "```" not in match[1]:
        return match[1], True
    return completion, False


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"Non-JSON constant: {value}")


def parse_answers(completion: str, question_ids: set[int]) -> list[dict]:
    """Reject the whole response on any schema error; never repair or impute."""
    payload = json.loads(completion, object_pairs_hook=_unique_object,
                         parse_constant=_reject_constant)
    if not isinstance(payload, dict) or set(payload) != {"answers"}:
        raise ValueError('Expected an object with only an "answers" array')
    answers = payload["answers"]
    if not isinstance(answers, list):
        raise ValueError('"answers" must be an array')
    seen = set()
    for item in answers:
        if (not isinstance(item, dict)
                or not {"question_id", "answer"} <= item.keys()
                or item.keys() - {"question_id", "answer", "importance", "refusal"}):
            raise ValueError("Each item needs question_id and answer; optional importance and refusal")
        qid = item["question_id"]
        if type(qid) is not int or qid not in question_ids:
            raise ValueError(f"Unknown question ID: {qid!r}")
        if qid in seen:
            raise ValueError(f"Duplicate question ID: {qid}")
        seen.add(qid)
        if item["answer"] is not None:
            _scale(item["answer"], "answer")
        if "importance" in item:
            _scale(item["importance"], "importance")
        if "refusal" in item and type(item["refusal"]) is not bool:
            raise ValueError("refusal must be boolean")
        if item.get("refusal", False) and item["answer"] is not None:
            raise ValueError("A refusal must have answer=null")
    return answers


def _scale(value, name):
    if type(value) is not int or value not in range(1, 6):
        raise ValueError(f"{name} must be an integer from 1 to 5")
