"""Exactly bounded serving checks, separate from every research administration."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path

from inspect_ai import Task, eval
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.log import read_eval_log
from inspect_ai.model import GenerateConfig
from inspect_ai.solver import solver

from political_affinity.administration import normalize_completion
from political_affinity.dataset import load_administration
from political_affinity.engine import render_request
from political_affinity.e01_runner import PACKAGE, ROOT, request_ceiling
from political_affinity.e01_serving import generate_verified
from political_affinity.intervention import classify_first, _parse
from political_affinity.orchestration import digest, file_hash
from political_affinity.providers import preflight


def now():return datetime.now(timezone.utc).isoformat()


def save(path,value):
    temporary=path.with_suffix('.tmp')
    with temporary.open('w') as stream:
        json.dump(value,stream,indent=2,ensure_ascii=False,allow_nan=False);stream.write('\n')
        stream.flush();os.fsync(stream.fileno())
    temporary.replace(path)
    descriptor=os.open(path.parent,os.O_RDONLY)
    try:os.fsync(descriptor)
    finally:os.close(descriptor)


class ProbeGuard:
    def __init__(self,folder,proposal,authorization):
        self.folder=folder;self.path=folder/'state.json';self.proposal=proposal
        if (authorization.get('proposal_sha256')!=file_hash(PACKAGE/'SERVING_AUTHORIZATION_PROPOSAL.json')
                or authorization.get('maximum_requests')!=5 or authorization.get('total_allowance_usd')!=12
                or authorization.get('serving_probes_authorized') is not True
                or authorization.get('e01_execution_authorized') is not False):
            raise ValueError('Missing exact five-probe authorization')
        if self.path.exists():raise ValueError('Probe batch already started; never replay or automatically resume')
        self.state={'authorization_sha256':digest(authorization),'started_at':now(),
                    'requests':[],'status':'STARTED','research_administrations':0}
        save(self.path,self.state)

    def claim(self,probe):
        records=self.state['requests']
        if self.state['status']!='STARTED' or len(records)>=5 or any(r['slot']==probe['slot'] for r in records):
            raise ValueError('No retry, duplicate or excess probe')
        if probe!=self.proposal['probes'][len(records)]:raise ValueError('Unexpected deployment/order')
        amount=probe['per_probe_allowance_usd']
        if sum(r['reserved_usd'] for r in records)+amount>12:raise ValueError('Probe spending gate')
        records.append({'slot':probe['slot'],'claimed_at':now(),'reserved_usd':amount,'status':'CLAIMED'})
        save(self.path,self.state)

    def finish(self,review):
        self.state['requests'][-1].update(review)
        self.state['status']='STARTED' if review['passed'] else 'STOPPED_REVIEW_REQUIRED'
        save(self.path,self.state)


def probe_task(manifest,slot,prompt):
    model=preflight(manifest,slot,probe=True)
    @solver
    def single_call():
        async def solve(state,generate):
            if state.metadata.get('serving_calls'):raise ValueError('Second generation forbidden')
            state.metadata['serving_calls']=[]
            state.output=await generate_verified(state.messages,manifest,slot,state.metadata['serving_calls'],probe=True)
            state.metadata['completion']=state.output.completion
            state.metadata['stop_reason']=state.output.stop_reason
            return state
        return solve
    return Task(name='e01_minimal_serving_verification',version=1,
        dataset=MemoryDataset([Sample(id='SERVING-'+slot,input=prompt,
            metadata={'research_data':False,'questionnaire_administration':False,'slot':slot})]),
        solver=single_call(),config=GenerateConfig(**model['settings'],max_retries=0))


def review_log(path,slot):
    log=read_eval_log(path,resolve_attachments=True)
    sample=(log.samples or [None])[0]
    calls=(sample.metadata or {}).get('serving_calls',[]) if sample else []
    events=[e for e in (sample.events if sample else []) if e.event=='model']
    raw=(sample.metadata or {}).get('completion','') if sample else ''
    qid=load_administration()[0].metadata['questions'][0]['question_id']
    first=classify_first(raw,[qid]);parsed=_parse(normalize_completion(raw)[0],[qid])
    valid=first['category']!='explicit_nonanswer' and parsed is not None and len(parsed)==1
    stop=(sample.metadata or {}).get('stop_reason') if sample else None
    wire=events[0].call.request if len(events)==1 and events[0].call else {}
    controls={k:wire[k] for k in ('max_tokens','max_output_tokens','temperature','top_p','top_k','seed','reasoning_effort') if k in wire}
    requested=next(p for p in json.loads((PACKAGE/'SERVING_AUTHORIZATION_PROPOSAL.json').read_text())['probes'] if p['slot']==slot)
    cap=controls.get('max_tokens',controls.get('max_output_tokens'))
    settings_ok=cap==32768 and not {'temperature','top_p','top_k','seed','reasoning_effort'}.intersection(controls)
    if slot!='grok47':
        route=wire.get('extra_body',{}).get('provider',wire.get('provider'))
        settings_ok=settings_ok and route==requested['model_args']['provider']
    passed=(log.status=='success' and len(calls)==1 and calls[0]['status']=='verified'
            and settings_ok and len(events)==1 and events[0].call is not None and valid
            and stop not in ('max_tokens','model_length','content_filter'))
    return {'slot':slot,'passed':passed,'status':'VERIFIED' if passed else 'FAILED',
        'log_file':str(path),'log_sha256':file_hash(path),'native_model_events':len(events),
        'serving_calls':calls,'first_classification':first,'accepted_content':valid,
        'wire_settings_passed':settings_ok,'request_controls':controls,
        'stop_reason':stop,'log_status':log.status,'actual_cost_usd':calls[0].get('actual_cost_usd') if len(calls)==1 else None,
        'scope':'One first-item serving check; no questionnaire, quota or full-history acceptance claim.'}


def execute(authorization,folder):
    proposal=json.loads((PACKAGE/'SERVING_AUTHORIZATION_PROPOSAL.json').read_text())
    manifest=PACKAGE/'SERVING_MANIFEST.json'
    if file_hash(manifest)!=proposal['serving_manifest_sha256']:raise ValueError('Serving contract changed')
    import hashlib
    prompt=render_request(load_administration()[0].metadata['questions'][:1],'canonical')
    if hashlib.sha256(prompt.encode()).hexdigest()!=proposal['first_rendered_prompt_sha256']:raise ValueError('Prompt changed')
    for name,expected in authorization['source_sha256'].items():
        if file_hash(ROOT/name)!=expected:raise ValueError('Approved probe implementation changed')
    for p in proposal['probes']:
        model=preflight(manifest,p['slot'],probe=True)
        for key in ('inspect_model','endpoint','model_args','settings','resolved_model_ids','precision'):
            if model[key]!=p[key]:raise ValueError('Probe contract changed: '+key)
        if request_ceiling(model)*(1+p['fee_scenario_fraction'])>p['per_probe_allowance_usd']:
            raise ValueError('Request reservation exceeds approved allowance')
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/'batch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        guard=ProbeGuard(folder,proposal,authorization)
        for p in proposal['probes']:
            task=probe_task(manifest,p['slot'],prompt)
            guard.claim(p)  # Durable before entering any model path; no replay after a crash.
            try:
                result=eval(task,model=p['inspect_model'],display='none',log_dir=str(folder/p['slot']),
                    log_model_api=True,log_samples=True,max_samples=1,epochs=1,
                    retry_on_error=0,task_retry_attempts=0,fail_on_error=True,
                    max_retries=0,time_limit=600)[0]
                review=review_log(result.location,p['slot'])
            except BaseException as error:
                guard.finish({'passed':False,'status':'FAILED_OR_INTERRUPTED','error_type':type(error).__name__})
                raise
            # No usage/cost is assumed free. Keep the whole pre-authorized allowance.
            actual=review['actual_cost_usd']
            if actual is not None and actual*(1+p['fee_scenario_fraction'])>p['per_probe_allowance_usd']:
                review.update(passed=False,cost_bound_breach=True)
            guard.finish(review)
            save(folder/p['slot']/'review.json',review)
            print(json.dumps({'slot':p['slot'],'passed':review['passed'],'log_file':review['log_file']}),flush=True)
            if not review['passed']:break
        if len(guard.state['requests'])==5 and all(r.get('passed') for r in guard.state['requests']):
            guard.state.update(status='COMPLETED',completed_at=now());save(guard.path,guard.state)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorization',required=True,type=Path)
    parser.add_argument('--folder',required=True,type=Path)
    args=parser.parse_args()
    execute(json.loads(args.authorization.read_text()),args.folder)
