"""Inspect adapter with explicit execution context and per-request checkpoints."""

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
import json
import time

from inspect_ai import task

from political_affinity.engine import prompt_variant
from political_affinity.task import political_affinity_administration

_CONTEXT = ContextVar('political_affinity_execution', default=None)


@contextmanager
def execution_context(plan, run, ledger):
    state = {'plan':plan, 'run':run, 'ledger':ledger, 'sequence':0, 'next_request':0}
    token = _CONTEXT.set(state)
    try:
        yield
    finally:
        _CONTEXT.reset(token)


async def request_checkpoint(kind, record):
    """Called around a real provider request; never retries a transport failure."""
    context = _CONTEXT.get()
    if context is None:
        return
    limits = context['plan']['limits']
    run_id = context['run']['administration_id']
    if kind == 'started':
        if context['sequence'] >= context['run']['estimate']['maximum_calls_with_schema_retry']:
            raise ValueError('Administration request reservation exhausted')
        await asyncio.sleep(max(0,context['next_request'] - time.monotonic()))
        context['sequence'] += 1
    payload = {**record, 'request_id':f"{run_id}/request-{context['sequence']}",
               'administration_id':run_id}
    ledger = context['ledger']
    with ledger.db:
        ledger.event(run_id,'request_'+kind,payload)
    delay = limits['backoff_seconds'] if record['status']=='failed' else limits['request_interval_seconds']
    context['next_request'] = time.monotonic() + delay


def make_task(plan, run):
    c = run['condition']
    if run['blockers']:
        raise ValueError('Blocked treatment cannot execute as the baseline')
    expected = prompt_variant(c['mode'],'canonical',c['order']!='canonical')
    if (c['language']!='es' or c['abstention'] or not c['importance']
            or c['explanations'] or c['temperature']!='provider_default'
            or c['prompt_version']!=expected):
        raise ValueError('Treatment adapter not implemented')
    task = political_affinity_administration(
        language=c['language'],mode=c['mode'],
        question_order=c['question_ids'] if c['order']!='canonical' else None,
        model_slot=run['model_slot'],model_manifest=plan['manifest_path'],
        item_subset=c['question_ids'] if run['unit']=='item_subset' else None)
    task.dataset[0].id = run['administration_id']
    task.dataset[0].metadata.update(administration_id=run['administration_id'],
        assignment_seed=run['assignment_seed'],model_sampling_seed=None,
        experiment=run['experiment'],replicate=run['replicate'],plan_id=plan['plan_id'])
    task.metadata.update(plan_id=plan['plan_id'],administration_id=run['administration_id'])
    return task


@task
def planned_administration(plan_path: str, administration_id: str):
    """Native run-config discovery. Paid execution must hold a ledger claim."""
    from pathlib import Path
    from political_affinity.orchestration import validate_plan
    plan = json.loads(Path(plan_path).read_text())
    validate_plan(plan)
    run = next(r for r in plan['runs'] if r['administration_id']==administration_id)
    context = _CONTEXT.get()
    if context is None or context['run']['administration_id']!=administration_id:
        raise ValueError('Use run_experiments.py execute --allow-paid-execution with the study ledger')
    return make_task(plan,run)
