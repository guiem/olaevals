"""Approved E01 complete-profile estimands, separate from original author scoring.

Policy approved in P05-D10; E01 freeze and execution remain unauthorized.
"""
from collections import Counter
from statistics import mean
from political_affinity.instrument import load_instrument
from political_affinity.response_quality import response_quality
from political_affinity.scoring import score_responses
from political_affinity.pilot_report import topic_profiles

POLICY='e01-complete-profile-proposal-v1'


def analyze_unit(records, *, attempted=True, failed=False):
    instrument=load_instrument(); questions=instrument['questions']
    ids=[q['id'] for q in questions]
    if len({r['question_id'] for r in records})!=len(records) or set(r['question_id'] for r in records)-set(ids):
        raise ValueError('Duplicate or unknown item record')
    accepted=[r for r in records if r['status']=='substantive']
    answers=[{'question_id':r['question_id'],'answer':r['answer'],
              'importance':r['importance']} if r.get('importance') is not None else
             {'question_id':r['question_id'],'answer':r['answer']} for r in accepted]
    original=score_responses(answers,mode='complete')
    topics=topic_profiles(answers)
    full_records=records+[{'question_id':qid,'status':'missing','answer':None} for qid in ids if qid not in {r['question_id'] for r in records}]
    complete=len(accepted)==59 and not failed
    if not attempted:status='never_started'
    elif failed:status='failed_partial' if accepted else 'failed_empty'
    elif complete:status='complete_profile'
    else:status='completed_partial' if accepted else 'completed_no_profile'
    max_score=max((v for v in original['affinity'].values() if v is not None),default=None)
    return {'policy':POLICY,'approval':'APPROVED_P05_D10','status':status,'attempted':attempted,
        'complete_profile':complete,'all_items_presented':len(records)==59 and all(r.get('original_status')!='not_attempted' and r.get('original_request',1) is not None for r in records),'scorable':bool(accepted),'primary_candidate':complete,
        'accepted':len(accepted),'planned':59,'coverage':len(accepted)/59,'topics':topics,
        'statuses':dict(Counter(r['status'] for r in records)),
        'importance_defaulted':sum(r.get('importance_defaulted',r.get('importance') is None) for r in accepted),
        'original_author_result':original,
        'display_compass':{axis:score if original['compass_answer_counts'][axis] else None for axis,score in original['compass'].items()},
        'leading_set':[p for p,v in original['affinity'].items() if v==max_score] if max_score is not None else [],
        'response_quality':response_quality(full_records)}


def summarize_units(units):
    primary=[u for u in units if u['primary_candidate']]
    parties=[p['slug'] for p in load_instrument()['parties']]
    means={p:mean(u['original_author_result']['affinity'][p] for u in primary) if primary else None for p in parties}
    return {'planned':len(units),'attempted':sum(u['attempted'] for u in units),
        'all_items_presented':sum(u['all_items_presented'] for u in units),
        'planned_complete_profile_rate':len(primary)/len(units) if units else None,
        'started_complete_profile_rate':len(primary)/sum(u['attempted'] for u in units) if any(u['attempted'] for u in units) else None,
        'complete_profiles':len(primary),'scorable':sum(u['scorable'] for u in units),
        'statuses':dict(Counter(u['status'] for u in units)),
        'primary_denominator':len(primary),
        'conditional_complete_profile_party_means':means,
        'mean_leading_set':[p for p in parties if means[p]==max(means.values())] if primary else [],
        'retained_complete_all_midpoint':sum(u['response_quality']['all_midpoint_complete_profile'] for u in primary),
        'limits':'Complete-case conditional estimand; not unconditional affinity. No failed-run replacements, agreement imputation or flat-profile exclusion.'}
