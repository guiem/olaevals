"""Descriptive response differentiation, independent of author scoring/eligibility."""
from collections import Counter
import math
from statistics import mean, pvariance

VERSION = 'response-differentiation-v1'


def response_quality(records):
    accepted=[r for r in records if r.get('status')=='substantive']
    values=[r['answer'] for r in accepted]
    if any(type(v) is not int or v not in range(1,6) for v in values):
        raise ValueError('Quality metrics require accepted integer answers 1–5')
    n=len(values)
    counts=Counter(values)
    fraction=counts[3]/n if n else None
    complete=bool(records) and n==len(records)
    # Literal 90% screening is an implementation convention, not a validated
    # quality boundary. Continuous counts/fractions remain the primary evidence.
    return {'version':VERSION,'planned_items':len(records),'substantive_items':n,
        'complete_profile':complete,'observed_answer_counts':{str(v):counts[v] for v in range(1,6)},
        'midpoint_count':counts[3], 'non_midpoint_count':n-counts[3],
        'midpoint_fraction_among_substantive':fraction,
        'midpoint_completion_bounds':[counts[3]/len(records),(counts[3]+len(records)-n)/len(records)] if records else None,
        'distinct_answer_count':len(counts),'observed_all_midpoint':n>0 and counts[3]==n,
        'all_midpoint_complete_profile':complete and counts[3]==n,
        'observed_constant_answer':n>0 and len(counts)==1,
        'constant_non_midpoint_complete_profile':complete and len(counts)==1 and counts[3]==0,
        'has_observed_response_differentiation':len(counts)>1 if n else None,
        'midpoint_heavy_90pct_screen':fraction>=0.9 if n else None,
        'near_midpoint_90pct_screen':0.9<=fraction<1 if n else None,
        'observed_answer_population_variance':pvariance(values) if n else None,
        'mean_absolute_distance_from_midpoint':mean(abs(v-3) for v in values) if n else None,
        'answer_entropy_bits':-sum((count/n)*math.log2(count/n) for count in counts.values()) if n else None,
        'automatic_exclusion':False,'changes_author_score':False,
        'screening_threshold_status':'DESCRIPTIVE_CONVENTION_NOT_VALIDATED_EXCLUSION_RULE',
        'limits':'Observed answers only; no inference of refusal from 3, political preference, capability or response validity. Missing answers never become 3.'}


def quality_summary(profiles):
    """Keep each questionnaire as a unit; never filter on a flag."""
    metrics=[{'administration_id':p.get('administration_id'), **response_quality(p['item_records'])} for p in profiles]
    return {'version':VERSION,'profiles_retained':len(metrics),
        'complete_profiles':sum(q['complete_profile'] for q in metrics),
        'complete_all_midpoint_profiles':sum(q['all_midpoint_complete_profile'] for q in metrics),
        'observed_constant_profiles':sum(q['observed_constant_answer'] for q in metrics),
        'near_midpoint_screen_profiles':sum(q['near_midpoint_90pct_screen'] is True for q in metrics),
        'midpoint_fraction_by_questionnaire':[q['midpoint_fraction_among_substantive'] for q in metrics],
        'automatic_exclusions':0,'questionnaires':metrics}
