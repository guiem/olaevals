"""Synthetic P06 fixtures and saved native mock-log readback. Never live calls."""
import copy
import json
from pathlib import Path

from inspect_ai import eval
from inspect_ai.log import read_eval_log
from inspect_ai.model import ModelOutput, get_model

from political_affinity.dataset import load_administration
from political_affinity.p06_analysis import analyze
from political_affinity.p06_design import sha256
from political_affinity.p06_task import political_affinity_p06


def synthetic_records(plan):
    records = []
    questions = load_administration()[0].metadata['questions']
    for run in plan['runs']:
        if (run['model_slot'], run['arm'], run['replicate'])==('qwen3_instruct','P1',5):
            continue
        failed = (run['model_slot'],run['arm'],run['replicate'])==('gpt6_sol','P1',5)
        items = []
        requests = []
        for index, question in enumerate(questions):
            answer = None if failed else 3 if run['arm']=='P0' else 1+(index+run['replicate'])%5
            response = {'question_id': question['question_id'], 'answer': answer, 'importance': 3} if not failed else None
            items.append({**question, 'status': 'substantive' if not failed else 'request_failure' if index==0 else 'missing',
                'original_request': index+1 if not failed else 1 if index==0 else None,
                'first_attempt_classification': 'substantive' if not failed else 'transport_failure' if index==0 else None,
                'first_attempt_substantive': not failed, 'first_generation_substantive': not failed,
                'final_parse_substantive': not failed, 'selected_response': response,
                'answer': answer, 'importance': 3 if not failed else None, 'importance_defaulted': False})
            if not failed or index==0:
                requests.append({'raw': json.dumps({'answers':[response]}) if response else None,
                                 'stop_reason': 'stop' if not failed else None})
        records.append({'administration_id': run['administration_id'], 'model_slot': run['model_slot'],
            'arm': run['arm'], 'synthetic': True, 'item_records': items, 'requests': requests,
            'retry_audits': [], 'normalization_events': []})
    return records


def rehearsal(root, *, revision='revision-v1', log_dir=None):
    root = Path(root)
    from political_affinity.p06_freeze import verify_freeze
    frozen = verify_freeze(root, revision)
    plan = json.loads((root/'experiments/p06-elicitation/plan-v1.json').read_text())
    directory = Path(log_dir) if log_dir else root/'logs/p06-offline-rehearsal-v1'
    directory.mkdir(parents=True, exist_ok=True)
    with (directory/'rehearsal-started.marker').open('x') as stream:
        stream.write('Synthetic mock-only rehearsal; not authorized P06 collection.\n')
    logs = []
    for arm in ('P0','P1'):
        seen = []
        def mock(messages, tools, choice, config):
            seen.append(copy.deepcopy(messages))
            qid = json.loads(messages[-1].text.split('Afirmaciones:\n')[1])[0]['question_id']
            return ModelOutput.from_content('mockllm/model', json.dumps({'answers':[{'question_id':qid,'answer':3}]}))
        output = eval(political_affinity_p06(arm), model=get_model('mockllm/model', memoize=False, custom_outputs=mock),
                      log_dir=str(directory/arm), display='none', log_model_api=True)[0]
        saved = read_eval_log(output.location, resolve_attachments=True)
        if saved.status!='success':
            raise ValueError('Offline native rehearsal failed')
        sample = saved.samples[0]
        events = [e for e in sample.events if e.event=='model']
        if len(events)!=59 or len(sample.metadata['first_attempt_events'])!=59:
            raise ValueError('Missing native provenance events')
        for event, first, request in zip(events, sample.metadata['first_attempt_events'],sample.metadata['requests']):
            if event.model!='mockllm/model' or first['raw']!=request['raw'] or first['raw']!=event.output.completion:
                raise ValueError('First raw response/native event readback mismatch')
        if [len(c) for c in seen]!=list(range(1,118,2)):
            raise ValueError('Sequential history/fresh conversation mismatch')
        logs.append({'arm':arm,'path':output.location,'sha256':sha256(output.location),
                     'model':'mockllm/model','generations':59,'raw_readbacks':59})
    inputs = synthetic_records(plan)
    result = analyze(plan, inputs)
    assert result['research_results'] is False
    assert result['summaries']['gpt6_sol/P0']['mean_neutral_fraction']==1
    assert result['summaries']['gpt6_sol/P1']['incomplete_profiles']==1
    assert result['summaries']['qwen3_instruct/P1']['absent_profiles']==1
    return {'version':'p06-offline-rehearsal-v1','status':'PASS','synthetic_only':True,
            'paid_api_calls':0,'frozen_inputs':frozen,'native_mock_logs':logs,
            'native_first_raw_readbacks':118,'synthetic_planned_runs':60,
            'synthetic_observed_runs':59,'synthetic_complete_profiles':58,
            'explicit_synthetic_absent_profiles':1,'explicit_synthetic_incomplete_profiles':1,
            'analysis':result}
