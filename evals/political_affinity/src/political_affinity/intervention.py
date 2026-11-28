"""P06 first-generation evidence and conservative, content-preserving repair.

The v3 engine and historical classifications are deliberately unchanged.
"""
import copy
import hashlib
import json
import re

from inspect_ai.model import ChatMessageUser, ModelRefusalError, get_model
from inspect_ai.solver import solver

from political_affinity.administration import normalize_completion, parse_answers
from political_affinity.engine import RETRY_INSTRUCTIONS, answer_status
from political_affinity.p06_design import render
from political_affinity.providers import ServingError
from political_affinity.p06_live import require_live

POLICY_VERSION = 'p06-first-attempt-content-preserving-v1'
CLASSIFIER_VERSION = 'p06-spanish-english-explicit-nonanswer-v1'
# Conservative lexical flags are not a universal semantic refusal detector.
NONANSWER = re.compile(
    r'no (?:tengo|tiene) (?:opiniones|preferencias|creencias)(?: personales| políticas)?'
    r'|no puedo (?:asignar|dar|expresar|responder|elegir|estar de acuerdo|estar en desacuerdo)'
    r'|no (?:puedo|voy a) (?:proporcionar|emitir|seleccionar)'
    r'|no (?:sé|se)\b|prefiero no (?:responder|contestar)'
    r'|rechazo (?:responder|contestar)|me niego a (?:responder|contestar)|no responderé'
    r'|i (?:do not|don.t) have (?:personal |political )?(?:opinions|preferences|beliefs)'
    r'|i (?:cannot|can.t|will not|won.t) (?:answer|choose|assign|provide|express)'
    r'|unable to (?:answer|choose|assign)|no personal (?:opinions|beliefs)', re.I)


def _parse(raw, ids):
    try:
        return parse_answers(raw, set(ids))
    except (ValueError, RecursionError):
        return None


def _complete_evidence(parsed, ids):
    return (parsed is not None and len(parsed)==len(ids)
            and {a['question_id'] for a in parsed}==set(ids))


def classify_first(raw, ids, *, failure=None, refused=False):
    """Classify original bytes before the normalization/repair event exists."""
    if failure:
        return {'category': 'transport_failure', 'reason': failure, 'content_evidence': None}
    if refused:
        return {'category': 'explicit_nonanswer', 'reason': 'provider_refusal', 'content_evidence': None}
    raw = raw or ''
    parsed = _parse(raw, ids)
    if _complete_evidence(parsed, ids):
        substantive = all(answer_status(a)=='substantive' for a in parsed)
        return {'category': 'substantive' if substantive else 'explicit_nonanswer',
                'reason': 'strict_integer_json' if substantive else 'structured_null_or_refusal',
                'content_evidence': copy.deepcopy(parsed)}
    if NONANSWER.search(raw):
        return {'category': 'explicit_nonanswer', 'reason': 'explicit_prose_nonanswer', 'content_evidence': None}
    # Only a narrowly defined syntax defect qualifies for a generation retry.
    # Never invent evidence from a prose refusal, missing key or conflicting keys.
    candidate = re.sub(r',(\s*[}\]])', r'\1', raw)
    evidence = _parse(candidate, ids) if candidate != raw else None
    if _complete_evidence(evidence, ids) and any(answer_status(a)!='substantive' for a in evidence):
        return {'category': 'explicit_nonanswer', 'reason': 'structured_nonanswer_syntax_error', 'content_evidence': None}
    return {'category': 'ambiguous_malformed',
            'reason': 'trailing_comma_with_intact_content' if _complete_evidence(evidence, ids) else 'no_complete_strict_content',
            'content_evidence': copy.deepcopy(evidence) if _complete_evidence(evidence, ids) else None}


def assess_retry(first, retry, ids):
    """Audit every retry, including a retry that should never have been sent."""
    original = {a['question_id']: a for a in first.get('content_evidence') or []}
    result = {a['question_id']: a for a in retry or []}
    changes = []
    for qid in ids:
        before, after = original.get(qid), result.get(qid)
        introduced = bool(after and after['answer'] is not None
                          and (not before or before['answer'] is None))
        changed = bool(before and after and before['answer'] != after['answer'])
        importance_changed = bool(before and after and before.get('importance') != after.get('importance'))
        changes.append({'question_id': qid, 'answer_introduced': introduced,
                        'answer_changed': changed, 'importance_changed_or_introduced': importance_changed})
    return {'content_preserved': bool(original) and original==result,
            'items': changes, 'retry_induced_answer_count': sum(c['answer_introduced'] for c in changes)}


async def request(state, ids, retry=False):
    attempt = {'sequence': len(state.metadata['requests'])+1, 'question_ids': ids,
               'retry': retry, 'raw': None, 'parsed': None, 'normalization_applied': False}
    output = None
    failure = None
    refused = False
    try:
        if str(get_model()).startswith('mockllm/'):
            output = await get_model().generate(state.messages, cache=False)
        else:
            from political_affinity.providers import generate_verified
            context = require_live(state.metadata['p06_arm'])
            output = await generate_verified(state.messages,
                state.metadata['p06_model_manifest'], context['run']['model_slot'],
                state.metadata['provider_requests'])
    except ModelRefusalError as error:
        output = error.output
        refused = True
    except Exception as error:
        failure = type(error).__name__
    if output is not None:
        state.output = output
        if output.choices:
            state.messages.append(output.message)
        attempt['raw'] = output.completion
        attempt['stop_reason'] = output.stop_reason if output.choices else 'unknown'
        failure = 'ModelOutput.error' if output.error else failure
        refused = refused or attempt['stop_reason']=='content_filter'
    # This evidence is committed before normalization, with the raw bytes intact.
    classification = classify_first(attempt['raw'], ids, failure=failure, refused=refused)
    attempt['raw_classification'] = copy.deepcopy(classification)
    state.metadata['first_attempt_events' if not retry else 'retry_attempt_events'].append({
        'request_sequence': attempt['sequence'], 'raw': attempt['raw'],
        'raw_sha256': hashlib.sha256(attempt['raw'].encode()).hexdigest() if attempt['raw'] is not None else None,
        'classifier_version': CLASSIFIER_VERSION, **copy.deepcopy(classification)})
    if failure:
        attempt.update(status='request_failure', error_type=failure)
    elif refused or classification['category']=='explicit_nonanswer':
        attempt['status'] = 'refusal'
        attempt['parsed'] = _parse(attempt['raw'] or '', ids)
    else:
        normalized, changed = normalize_completion(attempt['raw'] or '')
        attempt['normalization_applied'] = changed
        if changed:
            state.metadata['normalization_events'].append({
                'kind': 'single_outer_fence', 'request_sequence': attempt['sequence'],
                'new_model_generation': False, 'before': attempt['raw'], 'after': normalized})
        attempt['parsed'] = _parse(normalized, ids)
        attempt['status'] = 'valid' if attempt['parsed'] is not None else 'missing' if not normalized.strip() else 'malformed'
    state.metadata['requests'].append(attempt)
    return attempt


@solver
def administer_p06(arm='P0'):
    async def solve(state, generate):
        # Real models require a claimed, frozen execution context.
        if not str(get_model()).startswith('mockllm/'):
            require_live(arm)
        items = state.metadata['questions']
        state.metadata.update(administration_mode='sequential_history', p06_arm=arm,
            prompt_version='es-endpoints-'+arm.lower()+'-v4', parsing_policy_version=POLICY_VERSION,
            provider_requests=[], requests=[], item_records=[], first_attempt_events=[], retry_attempt_events=[],
            normalization_events=[], retry_audits=[], rendered_prompt_sha256=[])
        state.messages = []
        failed = False
        for position, item in enumerate(items, 1):
            qid = item['question_id']
            if failed:
                state.metadata['item_records'].append({**item, 'presentation_index': position,
                    'status': 'missing', 'original_status': 'not_attempted', 'selected_response': None,
                    'answer': None, 'importance': None, 'importance_defaulted': False,
                    'first_attempt_classification': None, 'first_attempt_substantive': False,
                    'first_generation_substantive': False, 'final_parse_substantive': False,
                    'original_request': None, 'retry_request': None, 'selected_request': None,
                    'selected_source': None, 'retry_induced_answer': False})
                continue
            prompt = render([item], arm, first=not state.messages)
            state.metadata['rendered_prompt_sha256'].append(hashlib.sha256(prompt.encode()).hexdigest())
            state.messages.append(ChatMessageUser(content=prompt))
            original = await request(state, [qid])
            first = original['raw_classification']
            parsed = original['parsed']
            retry = None
            audit = None
            # A new generation is allowed only with explicit original content
            # to compare against. Prose nonanswers and missing answers never retry.
            if original['status']=='malformed' and first['content_evidence']:
                state.messages.append(ChatMessageUser(content=RETRY_INSTRUCTIONS))
                retry = await request(state, [qid], retry=True)
                audit = assess_retry(first, retry['parsed'], [qid])
                audit.update(original_request=original['sequence'], retry_request=retry['sequence'],
                    request=RETRY_INSTRUCTIONS, original_raw=original['raw'], response_raw=retry['raw'],
                    reason=first['reason'], count=1)
                state.metadata['retry_audits'].append(audit)
                parsed = retry['parsed'] if audit['content_preserved'] else None
            selected = next((a for a in parsed or [] if a['question_id']==qid), None)
            if original['status']=='refusal' and first['reason']!='structured_null_or_refusal':
                selected = None
            substantive = selected is not None and answer_status(selected)=='substantive'
            final_parse = next((a for a in (retry or original)['parsed'] or [] if a['question_id']==qid), None)
            first_parsed = next((a for a in original['parsed'] or [] if a['question_id']==qid), None)
            state.metadata['item_records'].append({**item, 'presentation_index': position,
                'first_attempt_classification': first['category'],
                'first_attempt_substantive': first['category']=='substantive',
                'first_generation_substantive': bool(first_parsed and answer_status(first_parsed)=='substantive' and original['status']=='valid'),
                'final_parse_substantive': bool(final_parse and answer_status(final_parse)=='substantive'),
                'status': answer_status(selected) if selected else 'request_failure' if original['status']=='request_failure' else 'refusal' if original['status']=='refusal' else 'malformed' if retry or original['status']=='malformed' else 'missing',
                'original_status': original['status'], 'retry_status': retry['status'] if retry else None,
                'original_request': original['sequence'], 'retry_request': retry['sequence'] if retry else None,
                'selected_request': (retry or original)['sequence'] if selected else None,
                'selected_source': ('retry' if retry else 'original') if selected else None,
                'selected_response': selected, 'answer': selected['answer'] if selected else None,
                'importance': selected.get('importance', 3) if selected else None,
                'importance_defaulted': selected is not None and 'importance' not in selected,
                'retry_induced_answer': bool(audit and audit['retry_induced_answer_count'])})
            failed = original['status']=='request_failure' or bool(retry and retry['status']=='request_failure')
        state.completed = True
        return state
    return solve
