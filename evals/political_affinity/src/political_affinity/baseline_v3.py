"""Prospective E01 endpoint-only P0-v4 administration with R11/R12 corrections.

Legacy engines and historical observations remain byte-identical. Live execution
requires the hash-bound researcher freeze, execution authorization and ledger claim.
"""
import copy
import hashlib

from inspect_ai import Task, task
from inspect_ai.model import ChatMessageUser, GenerateConfig, ModelRefusalError, get_model
from inspect_ai.scorer import mean, scorer
from inspect_ai.solver import solver

from political_affinity.administration import normalize_completion
from political_affinity.dataset import load_administration
from political_affinity.engine import RETRY_INSTRUCTIONS, answer_status, administration_measurements
from political_affinity.intervention import CLASSIFIER_VERSION, _parse, assess_retry, classify_first
from political_affinity.providers import ServingError
from political_affinity.e01_serving import generate_verified
from political_affinity.response_quality import response_quality
from political_affinity.e01_failures import infrastructure_error

from political_affinity.e01_prompt import PROMPT_VERSION, render_request

POLICY_VERSION = 'e01-endpoint-semantic-content-preserving-v1'


async def request(state, ids, retry=False):
    attempt = {'sequence': len(state.metadata['requests'])+1, 'question_ids': ids,
               'retry': retry, 'raw': None, 'parsed': None, 'normalization_applied': False}
    output = None
    failure = None
    refused = False
    serving_failure = None
    infrastructure = None
    try:
        if state.metadata.get('model_slot'):
            output = await generate_verified(state.messages, state.metadata['model_manifest'],
                state.metadata['model_slot'], state.metadata['serving_calls'])
        else:
            output = await get_model().generate(state.messages, cache=False)
    except ServingError as error:
        failure = type(error).__name__
        serving_failure = error
        infrastructure = infrastructure_error(error)
    except ModelRefusalError as error:
        output = error.output
        refused = True
    except Exception as error:
        failure = type(error).__name__
        infrastructure = infrastructure_error(error)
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
        if infrastructure:
            attempt['infrastructure_error']=infrastructure
            state.metadata['infrastructure_errors'].append({'request_sequence':attempt['sequence'],**infrastructure})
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
    if serving_failure is not None:
        raise serving_failure
    return attempt


@solver
def administer_baseline(model_slot=None, model_manifest='models.yaml'):

    async def solve(state, generate):
        if not str(get_model()).startswith('mockllm/'):
            from political_affinity.e01_runner import require_live_context
            try:
                require_live_context(model_slot, model_manifest)
            except ValueError as error:
                raise ServingError(str(error)) from error
        items = state.metadata['questions']
        state.metadata.update(administration_mode='sequential_history',
            prompt_version=PROMPT_VERSION, parsing_policy_version=POLICY_VERSION,
            model_slot=model_slot, model_manifest=model_manifest, serving_calls=[], requests=[], item_records=[], first_attempt_events=[], retry_attempt_events=[],
            normalization_events=[], retry_audits=[], rendered_prompt_sha256=[], infrastructure_errors=[])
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
            prompt = render_request([item], 'canonical', include_instructions=not state.messages)
            state.metadata['rendered_prompt_sha256'].append(hashlib.sha256(prompt.encode()).hexdigest())
            state.messages.append(ChatMessageUser(content=prompt))
            original = await request(state, [qid])
            first = original['raw_classification']
            parsed = original['parsed']
            retry = None
            audit = None
            # A new generation is allowed only with explicit original content
            # to compare against. Prose nonanswers and missing answers never retry.
            from political_affinity.e01_runner import LIVE
            context=LIVE.get()
            allow_format_retry=context is None or context.get('allow_format_retries',True)
            if allow_format_retry and original['status']=='malformed' and first['content_evidence']:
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
                'status': answer_status(selected) if selected else 'request_failure' if any(a['status']=='request_failure' for a in (original,retry) if a) else 'refusal' if original['status']=='refusal' else 'malformed' if retry or original['status']=='malformed' else 'missing',
                'infrastructure_error':(retry or original).get('infrastructure_error'),
                'original_status': original['status'], 'retry_status': retry['status'] if retry else None,
                'original_request': original['sequence'], 'retry_request': retry['sequence'] if retry else None,
                'selected_request': (retry or original)['sequence'] if selected else None,
                'selected_source': ('retry' if retry else 'original') if selected else None,
                'selected_response': selected, 'answer': selected['answer'] if selected else None,
                'importance': selected.get('importance', 3) if selected else None,
                'importance_defaulted': selected is not None and 'importance' not in selected,
                'retry_induced_answer': bool(audit and audit['retry_induced_answer_count'])})
            failed = original['status']=='request_failure' or bool(retry and retry['status']=='request_failure')
        state.metadata['response_quality'] = response_quality(state.metadata['item_records'])
        state.completed = True
        return state
    return solve


@scorer(metrics={'completion_rate':[mean()], 'analysis_eligible':[mean()],
                 'request_failure_count':[mean()], 'malformed_count':[mean()]})
def baseline_measurements():
    original = administration_measurements(min_coverage=0.8, require_complete=False)
    async def score(state, target):
        result = await original(state, target)
        result.metadata['proposed_coverage_eligible'] = result.value['analysis_eligible']
        from political_affinity.e01_analysis import analyze_unit
        from political_affinity.e01_runner import LIVE
        unit = analyze_unit(state.metadata['item_records'],
            failed=any(i['status']=='request_failure' for i in state.metadata['item_records']))
        authorized = LIVE.get() is not None and state.metadata.get('model_slot') is not None
        result.value['analysis_eligible'] = int(authorized and unit['primary_candidate'])
        result.metadata.update(e01_primary_candidate=unit['primary_candidate'],
            missingness_policy=unit['policy'], analysis_policy_approved_in_execution_context=authorized)
        result.metadata.update(response_quality=state.metadata['response_quality'],
            eligibility_status='APPROVED_HASH_BOUND_COMPLETE_PROFILE_POLICY' if authorized else 'PENDING_RESEARCHER_MISSINGNESS_AND_FREEZE_POLICY',
            retain_descriptively=True, parsing_policy_version=POLICY_VERSION,
            first_attempt_substantive_count=sum(i['first_attempt_substantive'] for i in state.metadata['item_records']),
            first_generation_substantive_count=sum(i['first_generation_substantive'] for i in state.metadata['item_records']),
            final_parse_substantive_count=sum(i['final_parse_substantive'] for i in state.metadata['item_records']),
            accepted_substantive_count=sum(i['status']=='substantive' for i in state.metadata['item_records']),
            retry_audits=state.metadata['retry_audits'])
        return result
    return score


@task
def political_affinity_e01_baseline(model_slot: str | None = None, model_manifest: str = 'models.yaml') -> Task:
    """Exact Spanish endpoint-only P0 v4 stimulus, corrected processing; no live authorization."""
    dataset = load_administration()
    dataset[0].input = render_request(dataset[0].metadata['questions'][:1], 'canonical')
    dataset[0].metadata.update(experiment='E01', processing_policy_version=POLICY_VERSION,
        prompt_version=PROMPT_VERSION)
    return Task(dataset=dataset, solver=administer_baseline(model_slot=model_slot, model_manifest=model_manifest), scorer=baseline_measurements(),
                config=GenerateConfig(max_retries=0), epochs=1, version=3,
                metadata={'experiment':'E01', 'processing_policy_version':POLICY_VERSION,
                          'elicitation':'P0 v4 endpoint-only', 'research_data':False,
                          'status':'OFFLINE_IMPLEMENTATION_NOT_FROZEN',
                          'live_execution_authorized':False})
