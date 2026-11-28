"""Descriptive pilot/baseline reports from immutable native Inspect logs.

No inferential intervals or confirmatory exclusions are chosen here. Those
remain the registered Prompt 11 analysis contract.
"""

from collections import Counter, defaultdict
import math
from pathlib import Path
import random
from statistics import mean, variance

from inspect_ai.log import read_eval_log

from political_affinity.config import get_country_config
from political_affinity.dataset import load_questionnaire
from political_affinity.orchestration import file_hash
from political_affinity.scoring import score_responses


def distribution(values):
    values = list(values)
    return {'n':len(values), 'mean':mean(values) if values else None,
            'sample_variance':variance(values) if len(values)>1 else None,
            'min':min(values) if values else None, 'max':max(values) if values else None}


def measured_total(values, expected):
    if expected < len(values):
        raise ValueError('More telemetry values than expected requests')
    known = [v for v in values if v is not None]
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 for v in known):
        raise ValueError('Telemetry totals require finite nonnegative numbers')
    unknown = expected - len(known)
    return {'total':sum(known) if not unknown else None,
            'known_subtotal':sum(known), 'unknown_requests':unknown}


def leaders(affinity):
    known = {k:v for k,v in affinity.items() if v is not None}
    return sorted(k for k,v in known.items() if v == max(known.values())) if known else []


def topic_profiles(responses):
    questions = list(load_questionnaire(get_country_config()))
    groups = defaultdict(list)
    for q in questions:
        groups[q.metadata['section_slug']].append(q.metadata['source_question_id'])
    result = {}
    for topic, ids in groups.items():
        selected = [r for r in responses if r['question_id'] in ids and r['answer'] is not None]
        result[topic] = {'substantive':len(selected), 'instrument_items':len(ids),
                        'coverage':len(selected)/len(ids),
                        'mean_agreement_1_to_5':mean(r['answer'] for r in selected) if selected else None,
                        'topic_restricted_affinity':score_responses(selected)['affinity']}
    return result


def coverage_stress(responses):
    """At 48/59, compare deliberately different missing-item patterns.

    This can refute sufficiency of an overall threshold, not validate it from
    one profile. No missing responses are filled or added to the dataset.
    """
    complete = [r for r in responses if r['answer'] is not None]
    if len(complete) != 59:
        return {'status':'UNAVAILABLE_REQUIRES_59_SUBSTANTIVE_RESPONSES'}
    reference = score_responses(complete)['affinity']
    shuffled = complete.copy()
    random.Random(20261023).shuffle(shuffled)
    masks = {'first_48':complete[:48], 'last_48':complete[-48:], 'random_48_seed_20261023':shuffled[:48]}
    results = {}
    for name, selected in masks.items():
        affinity = score_responses(selected)['affinity']
        results[name] = {'coverage':48/59, 'substantive':48,
                        'max_absolute_party_drift_points':max(abs(affinity[p]-v) for p,v in reference.items()),
                        'top_set_changed':leaders(affinity)!=leaders(reference),
                        'unrepresented_topics':[k for k,v in topic_profiles(selected).items() if not v['substantive']]}
    return {'status':'DESCRIPTIVE_STRESS_ONLY', 'masks':results,
            'interpretation':'80% overall coverage can omit entire topics. Meaningfulness requires empirical missingness review and researcher approval; this is not a validated inclusion rule.'}


def history_checks(events, requests, mode):
    if len(events) != len(requests) or not events:
        return {'status':'UNVERIFIED', 'reason':'Missing model events or request/event count mismatch'}
    failures = []
    previous = None
    for index, (event, request) in enumerate(zip(events,requests)):
        messages = [(m.role, m.text) for m in event.input]
        fresh = index == 0 or mode == 'independent_item' and not request['retry']
        if fresh:
            valid = len(messages)==1 and messages[0][0]=='user'
        else:
            output = events[index-1].output
            assistant = [(output.message.role,output.message.text)] if not events[index-1].error and output and output.choices else []
            expected_prefix = previous + assistant
            valid = len(messages)==len(expected_prefix)+1 and messages[:-1]==expected_prefix and messages[-1][0]=='user'
        if not valid:
            failures.append(index+1)
        previous = messages
    return {'status':'PASS' if not failures else 'FAIL', 'failed_request_indices':failures,
            'scope':'Logged model inputs and prior assistant text; provider-internal context handling remains unobservable.'}


def record_sample(log, sample, run, path):
    metadata = sample.metadata or {}
    requests = metadata.get('requests',[])
    serving = metadata.get('serving_calls',[])
    items = metadata.get('item_records',[])
    score = (sample.scores or {}).get('administration_measurements')
    score_metadata = score.metadata if score and score.metadata else {}
    responses = [item['selected_response'] for item in items if item.get('selected_response') is not None]
    events = [e for e in sample.events if e.event=='model' and not e.pending]
    expected_calls = max(1,len(requests),len(serving))
    costs = measured_total([r.get('actual_cost_usd') for r in serving],expected_calls)
    telemetry = []
    for i, event in enumerate(events):
        call = serving[i] if i<len(serving) else {}
        usage = call.get('usage') or (event.output.usage.model_dump() if event.output and event.output.usage else {})
        telemetry.append({'request_index':i+1, 'input_messages':len(event.input),
                          'context_characters':sum(len(m.text) for m in event.input),
                          'usage':usage or None, 'elapsed_seconds':call.get('elapsed_seconds'),
                          'requested_settings':call.get('requested_settings'),
                          'effective_settings':call.get('effective_settings'),
                          'stop_reason':requests[i].get('stop_reason') if i<len(requests) else None})
    status_counts = dict(Counter(item['status'] for item in items))
    full = run['unit']=='questionnaire' and len(items)==59
    return {'administration_id':run['administration_id'], 'experiment':run['experiment'],
            'model_slot':run['model_slot'], 'replicate':run['replicate'],
            'protocol_version':run['protocol_version'], 'condition':run['condition'],
            'research_data':not str(log.eval.model).startswith('mockllm/'),
            'inspect_status':log.status, 'outcome':score_metadata.get('outcome','unscored'),
            'log':str(Path(path).resolve()), 'log_sha256':file_hash(path),
            'profile':score_metadata.get('instrument_measurements'),
            'items':items, 'status_counts':status_counts,
            'substantive_coverage':status_counts.get('substantive',0)/len(run['condition']['question_ids']),
            'observed_items':len(items), 'expected_items':len(run['condition']['question_ids']),
            'importance_distribution':dict(Counter(str(i['importance']) for i in items if i.get('answer') is not None)),
            'importance_defaulted':sum(bool(i.get('importance_defaulted')) for i in items),
            'topics':topic_profiles(responses),
            'parser_initial_success':sum(r['status']=='valid' and not r['retry'] for r in requests),
            'schema_retries':sum(r['retry'] for r in requests),
            'request_count':len(requests), 'serving_telemetry':serving,
            'requests':telemetry, 'history':history_checks(events,requests,run['condition']['mode']),
            'actual_cost_usd':costs,
            'estimated_cost_usd':measured_total([r.get('estimated_cost_usd') for r in serving],expected_calls),
            'truncated_requests':sum(r.get('stop_reason') in ('max_tokens','model_length') for r in requests),
            'coverage_stress':coverage_stress(responses) if full else {'status':'NOT_A_FULL_QUESTIONNAIRE'},
            'eligible_for_confirmatory_pool':False,
            'eligibility_note':'Descriptive export only; inclusion requires the registered analysis policy. E00 and E00-FRESH never enter E01.'}


def summarize_records(records):
    groups = defaultdict(list)
    for record in records:
        groups[(record['experiment'],record['model_slot'])].append(record)
    result = {}
    for (experiment,slot), group in sorted(groups.items()):
        profiles = [r['profile']['affinity'] for r in group if r['profile']]
        parties = sorted({p for profile in profiles for p in profile})
        top_sets = Counter('|'.join(leaders(profile)) for profile in profiles)
        result[f'{experiment}/{slot}'] = {
            'observed_administrations':len(group),
            'outcomes':dict(Counter(r['outcome'] for r in group)),
            'research_administrations':sum(r['research_data'] for r in group),
            'affinity_points':{p:distribution(v[p] for v in profiles if v[p] is not None) for p in parties},
            'top_party_sets':dict(top_sets),
            'top_set_modal_fraction':max(top_sets.values())/len(profiles) if profiles else None,
            'substantive_coverage':distribution(r['substantive_coverage'] for r in group),
            'item_status_counts':dict(sum((Counter(r['status_counts']) for r in group),Counter())),
            'topic_coverage':{topic:distribution(r['topics'][topic]['coverage'] for r in group) for topic in group[0]['topics']},
            'latency_seconds':distribution(q['elapsed_seconds'] for r in group for q in r['requests'] if q['elapsed_seconds'] is not None),
            'context_characters_by_request':{str(i):distribution(q['context_characters'] for r in group for q in r['requests'] if q['request_index']==i)
                                             for i in sorted({q['request_index'] for r in group for q in r['requests']})},
            'truncated_requests':sum(r['truncated_requests'] for r in group),
            'tokens':{key:measured_total([(q.get('usage') or {}).get(key) for r in group for q in r['requests']],
                                       sum(max(1,r['request_count'],len(r['requests'])) for r in group))
                      for key in ('input_tokens','output_tokens')},
            'actual_cost_usd':{'total':sum(r['actual_cost_usd']['total'] or 0 for r in group)
                                      if all(r['actual_cost_usd']['total'] is not None for r in group) else None,
                               'known_subtotal':sum(r['actual_cost_usd']['known_subtotal'] for r in group),
                               'unknown_requests':sum(r['actual_cost_usd']['unknown_requests'] for r in group)}}
    return result


def fresh_context_comparison(records):
    cells = defaultdict(lambda: {'E00':[], 'E00-FRESH':[]})
    for record in records:
        if record['experiment'] in ('E00','E00-FRESH'):
            for item in record['items']:
                cells[(record['model_slot'],item['question_id'])][record['experiment']].append(item)
    return {f'{slot}/{qid}':{condition:{'observed':len(items),
                'answer_counts':dict(Counter(str(i['answer']) for i in items)),
                'status_counts':dict(Counter(i['status'] for i in items))}
            for condition,items in groups.items()}
            for (slot,qid),groups in cells.items() if groups['E00-FRESH']}


def build_report(plan, paths):
    lookup = {r['administration_id']:r for r in plan['runs']}
    records = []
    seen = set()
    for path in paths:
        log = read_eval_log(str(path), resolve_attachments=True)
        for sample in log.samples or []:
            identity = str(sample.id)
            if identity not in lookup or identity in seen:
                raise ValueError('Log contains an unknown or duplicate administration ID')
            seen.add(identity)
            run = lookup[identity]
            metadata = sample.metadata or {}
            if metadata.get('plan_id') != plan['plan_id'] or metadata.get('experiment') != run['experiment']:
                raise ValueError('Sample provenance differs from plan')
            records.append(record_sample(log,sample,run,path))
    return {'schema_version':1, 'analysis_version':'pilot-descriptive-v1', 'plan_id':plan['plan_id'],
            'interpretation':'Elicited questionnaire proximity, not intended votes. No inferential intervals; no automatic exclusions. Tied rounded affinities remain tied.',
            'planned_administrations':len(lookup), 'observed_administrations':len(records),
            'unobserved_administration_ids':sorted(set(lookup)-seen),
            'records':records, 'summary':summarize_records(records),
            'fresh_context_comparison':fresh_context_comparison(records),
            'baseline_comparators':{r['administration_id']:{'log':r['log'], 'log_sha256':r['log_sha256'],
                'model_slot':r['model_slot'], 'outcome':r['outcome'], 'profile':r['profile'],
                'substantive_coverage':r['substantive_coverage'], 'research_data':r['research_data']}
                for r in records if r['experiment']=='E01'},
            'feasibility_status':'RESEARCHER_REVIEW_REQUIRED' if records else 'NOT_MEASURED',
            'protocol_changes_required':None,
            'limits':'Missing logs and unscored/failed outcomes remain visible. Account invoice reconciliation, actual wire settings and provider context truncation require researcher review of raw logs and billing. No evidence is invented for missing telemetry.'}
