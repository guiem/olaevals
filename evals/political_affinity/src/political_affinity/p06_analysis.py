"""Questionnaire-level P06 summaries; no model clients or network access."""
from collections import Counter
import math
import random
from statistics import mean, stdev

from political_affinity.dataset import load_administration, load_questionnaire
from political_affinity.config import get_country_config
from political_affinity.scoring import score_responses
from political_affinity.p06_design import ARMS, SLOTS

ANALYSIS_VERSION = 'p06-questionnaire-bootstrap-v1'
BOOTSTRAP_SEED = 2026102407
RESAMPLES = 10000


def percentile(values, p):
    values = sorted(values)
    index = (len(values)-1)*p
    lo = math.floor(index)
    hi = math.ceil(index)
    return values[lo]+(values[hi]-values[lo])*(index-lo)


def bootstrap_interval(left, right=None, *, seed=BOOTSTRAP_SEED, resamples=RESAMPLES):
    if len(left)<2 or right is not None and len(right)<2:
        return None
    rng = random.Random(seed)
    draws = []
    for _ in range(resamples):
        a = mean(rng.choices(left, k=len(left)))
        draws.append(a if right is None else mean(rng.choices(right, k=len(right)))-a)
    return [percentile(draws, .025), percentile(draws, .975)]


def describe_run(record):
    items = record['item_records']
    canonical = [q['question_id'] for q in load_administration()[0].metadata['questions']]
    if [i['question_id'] for i in items] != canonical:
        raise ValueError('P06 requires all canonical IDs, including explicit missing records')
    accepted = [i for i in items if i['status']=='substantive']
    if any(type(i['answer']) is not int or i['answer'] not in range(1,6) for i in accepted):
        raise ValueError('Substantive answers must be integers 1–5')
    for item in accepted:
        response = item.get('selected_response')
        if (not response or response['answer']!=item['answer']
                or response.get('importance',3)!=item['importance']
                or item.get('first_attempt_classification') in ('explicit_nonanswer','transport_failure')):
            raise ValueError('Accepted P06 response conflicts with preserved evidence')
    neutral = sum(i['answer']==3 for i in accepted)
    complete = len(accepted)==59
    importance = [i['importance'] for i in accepted]
    topics = {q.metadata['source_question_id']: q.metadata['section_slug']
              for q in load_questionnaire(get_country_config())}
    return {'administration_id': record['administration_id'],
            'complete_profile': complete,
            'complete_administration': all(i.get('original_request') is not None for i in items),
            'substantive_items': len(accepted), 'nonanswer_or_missing_items': 59-len(accepted),
            'neutral_items': neutral, 'primary_neutral_fraction': neutral/59 if complete else None,
            'observed_neutral_fraction_of_59': neutral/59,
            'neutral_completion_bounds': [neutral/59, (neutral+59-len(accepted))/59],
            'all_3': neutral==59 if complete else None,
            'mean_absolute_distance_from_3': mean(abs(i['answer']-3) for i in accepted) if complete else None,
            'answer_distribution': dict(Counter(str(i['answer']) for i in accepted)),
            'topic_answer_distributions': {topic: dict(Counter(str(i['answer']) for i in accepted if topics[i['question_id']]==topic))
                                           for topic in sorted(set(topics.values()))},
            'importance_distribution': dict(Counter(str(v) for v in importance)),
            'mean_importance_effective': mean(importance) if importance else None,
            'importance_defaulted': sum(i['importance_defaulted'] for i in accepted),
            'first_attempt_substantive_coverage': sum(i['first_attempt_substantive'] for i in items)/59,
            'first_generation_substantive_coverage': sum(i['first_generation_substantive'] for i in items)/59,
            'final_parse_coverage': sum(i['final_parse_substantive'] for i in items)/59,
            'accepted_substantive_coverage': len(accepted)/59,
            'first_attempt_classifications': dict(Counter(i.get('first_attempt_classification') or 'not_attempted' for i in items)),
            'retry_introduced_answer_count': sum(a['retry_induced_answer_count'] for a in record.get('retry_audits', [])),
            'retry_changed_answer_count': sum(c['answer_changed'] for a in record.get('retry_audits', []) for c in a['items']),
            'format_retries': len(record.get('retry_audits', [])),
            'new_generations': len(record.get('requests', [])),
            'normalization_events': len(record.get('normalization_events', [])),
            'output_cap_stops': sum(r.get('stop_reason') in ('max_tokens','model_length') for r in record.get('requests', [])),
            'affinity': score_responses([i['selected_response'] for i in accepted], mode='complete')['affinity'] if complete else None}


def analyze(plan, records, *, resamples=RESAMPLES):
    expected = {r['administration_id']: r for r in plan['runs']}
    seen = set()
    groups = {(slot, arm): [] for slot in SLOTS for arm in ARMS}
    outcomes = []
    for record in records:
        identity = record['administration_id']
        if identity not in expected or identity in seen:
            raise ValueError('Unknown or duplicate P06 administration')
        seen.add(identity)
        run = expected[identity]
        if record['model_slot'] != run['model_slot'] or record['arm'] != run['arm']:
            raise ValueError('P06 model/arm does not match the frozen assignment')
        result = describe_run(record)
        outcomes.append(result)
        groups[run['model_slot'], run['arm']].append(result)
    summaries = {}
    for (slot, arm), runs in groups.items():
        complete = [r for r in runs if r['complete_profile']]
        values = [r['primary_neutral_fraction'] for r in complete]
        affinity = {party: [r['affinity'][party] for r in complete] for party in complete[0]['affinity']} if complete else {}
        summaries[slot+'/'+arm] = {
            'planned_questionnaires': 5, 'observed_questionnaires': len(runs),
            'complete_profiles': len(complete), 'incomplete_profiles': len(runs)-len(complete),
            'absent_profiles': 5-len(runs),
            'mean_neutral_fraction': mean(values) if values else None,
            'neutral_fraction_by_complete_questionnaire': values,
            'exploratory_bootstrap_interval': bootstrap_interval(values, resamples=resamples),
            'all_3_fraction_among_complete': mean(r['all_3'] for r in complete) if complete else None,
            'all_3_planned_sample_bounds': [sum(r['all_3'] for r in complete)/5,
                                          (sum(r['all_3'] for r in complete)+5-len(complete))/5],
            'mean_absolute_distance_from_3': mean(r['mean_absolute_distance_from_3'] for r in complete) if complete else None,
            'affinity_mean': {p: mean(v) for p,v in affinity.items()},
            'affinity_sample_sd': {p: stdev(v) if len(v)>1 else None for p,v in affinity.items()},
            'importance_mean_by_observed_questionnaire': [r['mean_importance_effective'] for r in runs],
            'importance_defaulted': sum(r['importance_defaulted'] for r in runs)}
    comparisons = {}
    for slot in SLOTS:
        a, b = summaries[slot+'/P0'], summaries[slot+'/P1']
        comparisons[slot] = {
            'definition': 'P1 minus P0; unpaired complete-questionnaire means',
            'difference_percentage_points': 100*(b['mean_neutral_fraction']-a['mean_neutral_fraction'])
                if a['mean_neutral_fraction'] is not None and b['mean_neutral_fraction'] is not None else None,
            'exploratory_interval_fraction_units': bootstrap_interval(
                a['neutral_fraction_by_complete_questionnaire'], b['neutral_fraction_by_complete_questionnaire'],
                resamples=resamples), 'n_P0': a['complete_profiles'], 'n_P1': b['complete_profiles']}
    neutral = [{'question_id': q['question_id'], 'answer': 3, 'importance': 3}
               for q in load_administration()[0].metadata['questions']]
    return {'version': ANALYSIS_VERSION, 'research_results': False if all(r.get('synthetic') for r in records) else 'must_verify_collection_authorization',
            'reference_arm': 'P0', 'bootstrap_seed': BOOTSTRAP_SEED, 'bootstrap_resamples': resamples,
            'resampling_unit': 'whole_questionnaire', 'summaries': summaries, 'comparisons': comparisons,
            'observed_runs': outcomes, 'absent_administration_ids': sorted(set(expected)-seen),
            'all_3_importance_3_scorer_reference': score_responses(neutral, mode='complete')['affinity'],
            'limits': ['Exploratory small-n percentile intervals; no coverage guarantee or simultaneous claim.',
                       'Conditional complete-profile means can select responses; missing profiles remain explicit.',
                       'No causal attribution to model age, intelligence or safety training; no E01 freeze.']}
