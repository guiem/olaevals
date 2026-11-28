"""Native Inspect P06 task: mock rehearsal or frozen, owner-authorized runner."""
from inspect_ai import Task, task
from inspect_ai.model import GenerateConfig
from inspect_ai.scorer import mean, scorer

from political_affinity.dataset import load_administration
from political_affinity.engine import administration_measurements
from political_affinity.intervention import POLICY_VERSION, administer_p06
from political_affinity.p06_design import render
from political_affinity.p06_live import _CONTEXT


@scorer(metrics={'completion_rate': [mean()], 'analysis_eligible': [mean()],
                 'request_failure_count': [mean()], 'malformed_count': [mean()]})
def p06_measurements():
    base = administration_measurements(min_coverage=1, require_complete=True)
    async def score(state, target):
        result = await base(state, target)
        records = state.metadata['item_records']
        result.metadata['p06_provenance'] = {
            'denominator': 59,
            'first_attempt_substantive_coverage': sum(r['first_attempt_substantive'] for r in records)/59,
            'first_generation_substantive_coverage': sum(r['first_generation_substantive'] for r in records)/59,
            'final_parse_coverage': sum(r['final_parse_substantive'] for r in records)/59,
            'accepted_substantive_coverage': sum(r['status']=='substantive' for r in records)/59,
            'retry_introduced_answer_count': sum(a['retry_induced_answer_count'] for a in state.metadata['retry_audits']),
            'retry_changed_answer_count': sum(c['answer_changed'] for a in state.metadata['retry_audits'] for c in a['items']),
            'normalization_events': len(state.metadata['normalization_events']),
            'generation_attempts': len(state.metadata['requests']),
            'complete_profile': all(r['status']=='substantive' for r in records),
            'complete_administration': all(r['original_request'] is not None for r in records),
            'live_execution_authorized': bool(_CONTEXT.get())}
        return result
    return score


@task
def political_affinity_p06(arm: str = 'P0') -> Task:
    live = bool(_CONTEXT.get())
    dataset = load_administration()
    sample = dataset[0]
    sample.input = render(sample.metadata['questions'][:1], arm)
    sample.id = 'p06-offline-'+arm
    sample.metadata.update(p06_arm=arm, experiment='P06', prompt_version='es-endpoints-'+arm.lower()+'-v4',
                           research_data=live, synthetic=not live, live_execution_authorized=live)
    return Task(dataset=dataset, solver=administer_p06(arm), scorer=p06_measurements(),
                config=GenerateConfig(max_retries=0), version=2,
                metadata={'experiment': 'P06', 'p06_arm': arm, 'live_execution_authorized': live,
                          'parsing_policy_version': POLICY_VERSION, 'synthetic': not live,
                          'note': 'Live generation requires the frozen authorized P06 runner; E01 remains blocked.'})
