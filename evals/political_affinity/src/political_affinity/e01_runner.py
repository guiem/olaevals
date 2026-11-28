"""Once-only E01 runner. Dry-run never reads credentials or mutates the study ledger."""
import argparse
from contextvars import ContextVar
from datetime import datetime
import fcntl
import json
from pathlib import Path

from inspect_ai import task
from political_affinity.instrument import load_instrument
from political_affinity.orchestration import Ledger, digest, file_hash, positive
from political_affinity.orchestration_task import execution_context
from political_affinity.providers import load_manifest, preflight
from political_affinity.e01_serving import configured_e01_model as configured_model
from political_affinity.e01_failures import account_scope

ROOT=Path(__file__).resolve().parents[2]
PACKAGE=ROOT/'experiments/e01-readiness'
LIVE=ContextVar('e01_live_contract',default=None)
VERSION='e01-runner-v1.3'
REQUIRED_APPROVALS=['missingness_estimands','inference_implementation','serving_all_twelve',
                   'budget_and_pacing','decision_register_review','protocol_and_registration']


def validate(plan):
    if plan['plan_id'] != digest({k:v for k,v in plan.items() if k!='plan_id'}):
        raise ValueError('E01 manifest checksum mismatch')
    for name,expected in plan['input_sha256'].items():
        actual=file_hash(ROOT/name)
        if actual!=expected:
            from political_affinity.e01_recovery import permits_source_change
            if not permits_source_change(plan,name,actual):raise ValueError('Changed E01 input: '+name)
    from importlib.metadata import version
    import importlib.util
    if version('inspect_ai')!=plan['inspect_ai_version']:
        raise ValueError('E01 Inspect version changed')
    evidence=json.loads((PACKAGE/'support/serving-evidence.json').read_text())
    for record in evidence['deployments']:
        if version(record['sdk'])!=record['sdk_version']:
            raise ValueError('E01 SDK version changed: '+record['sdk'])
        source=importlib.util.find_spec(record['adapter_module']).origin
        if file_hash(source)!=record['adapter_sha256']:
            raise ValueError('E01 native adapter source changed')
    models=load_manifest(ROOT/plan['serving_manifest'])
    slots=[m['slot'] for m in models['models']]
    canonical=[q['id'] for q in load_instrument()['questions']]
    if (plan['runner_version']!=VERSION or plan['task_version']!=3 or plan['question_ids']!=canonical
            or plan['task']!='political_affinity_e01_baseline'
            or plan['processing_policy']!='e01-endpoint-semantic-content-preserving-v1'):
        raise ValueError('Wrong E01 task, version or canonical questions')
    from political_affinity.e01_prompt import PROMPT_PATH, PROMPT_VERSION, render_request
    from political_affinity.dataset import load_administration
    import hashlib
    rendered = render_request(load_administration()[0].metadata['questions'][:1])
    if (plan.get('prompt_path') != PROMPT_PATH or plan.get('prompt_version') != PROMPT_VERSION
            or plan['prompt_sha256'] != file_hash(ROOT/PROMPT_PATH)
            or plan['input_sha256'].get(PROMPT_PATH) != plan['prompt_sha256']
            or plan['first_rendered_prompt_sha256'] != hashlib.sha256(rendered.encode()).hexdigest()):
        raise ValueError('E01 endpoint prompt differs from runtime or saved snapshot')
    if plan['stage'] not in ('INITIAL_20_ONLY','CONDITIONAL_ADDITIONAL_20'):
        raise ValueError('Unknown E01 stage')
    extension=plan['stage']=='CONDITIONAL_ADDITIONAL_20'
    selected=plan.get('extension_slots',slots)
    if extension:
        if not selected or len(selected)!=len(set(selected)) or set(selected)-set(slots):
            raise ValueError('Invalid extension subset')
        evidence=json.loads((ROOT/plan['extension_evidence']).read_text())
        eligible=qualified_extensions(evidence,slots)
        if evidence['plan_id']!=plan['initial_plan_id']:raise ValueError('Extension evidence has wrong initial cohort')
        if selected!=eligible:raise ValueError('Extension does not follow registered width rule')
    expected=[]
    for model in models['models']:
        if model['slot'] not in selected:continue
        for replicate in (range(21,41) if extension else range(1,21)):
            identity={'configuration_sha256':plan['configuration_sha256'],
                      'model_slot':model['slot'],'replicate':replicate}
            expected.append({**identity,'administration_id':'E01-'+model['slot']+'-'+digest(identity),
                'experiment':'E01','status':'planned','blockers':[],
                'estimate':{'maximum_calls_with_schema_retry':118}})
    count=20*len(selected) if extension else 240
    if expected!=plan['runs'] or len(set(r['administration_id'] for r in expected))!=count:
        raise ValueError('E01 run counts/immutable IDs differ from the registered stage')
    identity={k:v for k,v in plan.items() if k not in ('plan_id','runs','configuration_sha256')}
    if digest(identity)!=plan['configuration_sha256']:raise ValueError('Configuration hash mismatch')
    return models



def qualified_extensions(results,slots):
    """Validate adjusted width evidence; no political or significance inputs."""
    import math
    from political_affinity.e01_inference import ALPHA, VERSION as INFERENCE_VERSION
    if set(results['by_model'])!=set(slots):raise ValueError('Incomplete precision family evidence')
    parties={p['slug'] for p in load_instrument()['parties']}
    selected=[]
    for slot in slots:
        look=results['by_model'][slot]['look']
        if look['status']!='AVAILABLE':
            if look['extension']!='RESEARCHER_REVIEW':raise ValueError('Undefined look cannot activate extension')
            continue
        intervals=look['intervals']
        if set(intervals)!=parties or look['attempted']!=20 or look['complete_profiles']!=20:
            raise ValueError('Require all fifteen intervals at the valid first look')
        widths=[]
        for interval in intervals.values():
            lower,upper=interval['lower'],interval['upper']
            if (interval['n']!=20 or interval['component_alpha']!=ALPHA
                    or interval['method_version']!=INFERENCE_VERSION or not all(math.isfinite(v) for v in (lower,upper))
                    or not 0<=lower<=upper<=100):raise ValueError('Invalid adjusted interval evidence')
            widths.append(upper-lower)
        maximum=max(widths)
        if abs(maximum-look['max_width'])>1e-7:raise ValueError('Precision width evidence disagrees')
        expected='ADD_20_SUBJECT_TO_SEPARATE_AUTHORIZATION' if maximum>10 else 'STOP'
        if look['extension']!=expected:raise ValueError('Extension must depend only on the registered width threshold')
        if maximum>10:selected.append(slot)
    return selected


def authorize(plan,freeze,approval,*,paid=False):
    validate(plan)
    if not paid:raise ValueError('Separate --allow-paid-execution is required')
    if freeze.get('plan_id')!=plan['plan_id'] or freeze.get('frozen') is not True:
        raise ValueError('Missing hash-bound researcher freeze')
    if freeze.get('approvals')!={key:True for key in REQUIRED_APPROVALS}:
        raise ValueError('Unapproved scientific/operational prerequisite')
    if not freeze.get('approved_by') or not freeze.get('registration_id'):
        raise ValueError('Missing researcher or preregistration identifier')
    when=datetime.fromisoformat(freeze['approved_at'])
    registered=datetime.fromisoformat(freeze['registered_at'])
    now=datetime.now().astimezone()
    if when.tzinfo is None or registered.tzinfo is None or registered>when or when>now:
        raise ValueError('Registration/freeze chronology invalid')
    if (approval.get('plan_id')!=plan['plan_id'] or approval.get('freeze_sha256')!=digest(freeze)
            or approval.get('paid_execution_authorized') is not True
            or approval.get('maximum_administrations')!=len(plan['runs'])
            or not approval.get('approved_by') or not approval.get('authorization')):
        raise ValueError('Missing separate hash-bound execution authorization')
    authorized=datetime.fromisoformat(approval['approved_at'])
    if authorized.tzinfo is None or not when<=authorized<=now:
        raise ValueError('Execution authorization chronology invalid')
    for model in validate(plan)['models']:
        preflight(ROOT/plan['serving_manifest'],model['slot'])


def require_live_context(slot,manifest):
    context=LIVE.get()
    if not context or context['run']['model_slot']!=slot or Path(manifest).resolve()!=context['manifest']:
        raise ValueError('E01 is not frozen or authorized; use the gated E01 runner')
    if context['ledger'].states().get(context['run']['administration_id'])!='running':
        raise ValueError('E01 ledger claim is missing')


def rates(model):
    price=model.get('endpoint_evidence',{}).get('pricing') or model['catalog_pricing_usd_per_token']
    tiers=[price]+model.get('catalog_pricing_usd_per_token',{}).get('overrides',[])
    prompt=max(float(t.get(k,price['prompt'])) for t in tiers
               for k in ('prompt','input_cache_write','input_cache_write_1h'))
    completion=max(float(t.get('completion',price['completion'])) for t in tiers)
    return prompt,completion


def request_ceiling(model):
    prompt,completion=rates(model)
    return model['catalog_context_window']*prompt+model['settings']['max_tokens']*completion


class E01Ledger(Ledger):
    """Conservative per-call token-price reservations, durable across interruption.

    A request without usage keeps its full reservation. Known usage settles to
    the higher of disclosed cost and conservative pinned-price token cost.
    These are spending safeguards under pinned prices, not invoice guarantees.
    """
    def __init__(self,path,plan):
        super().__init__(path);self.plan=plan
        self.models={m['slot']:m for m in load_manifest(ROOT/plan['serving_manifest'])['models']}
        self.current={}

    def provider_holds(self):
        holds={}
        rows=self.db.execute("SELECT events.payload,events.kind FROM events JOIN runs ON events.id=runs.id WHERE runs.experiment='E01' AND events.kind IN ('provider_hold','provider_hold_released') ORDER BY events.sequence")
        for payload,kind in rows:
            event=json.loads(payload)
            if kind=='provider_hold':holds[event['hold_id']]=event
            else:holds.pop(event['hold_id'],None)
        return holds

    def require_provider_available(self,slot):
        account=account_scope(self.models[slot])
        if any(h['account_scope']==account for h in self.provider_holds().values()):
            raise ValueError('Provider account held; review and explicitly release before any new questionnaire')

    def release_provider_hold(self,hold_id,reason):
        if not reason or not reason.strip():raise ValueError('Explicit operational review reason is required')
        hold=self.provider_holds().get(hold_id)
        if hold is None:raise ValueError('No active provider hold with this ID')
        with self.db:
            super().event(hold['administration_id'],'provider_hold_released',
                {'hold_id':hold_id,'reason':reason,'manual_review':True,'no_replay':True,'no_replacement':True})

    def begin(self,run):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            from political_affinity.e01_transport_continuation import require_no_pending_transport
            require_no_pending_transport(self)
            self.require_provider_available(run['model_slot'])
            changed=self.db.execute('UPDATE runs SET status=? WHERE id=? AND status=? AND plan_id=?',
                ('running',run['administration_id'],'planned',self.plan['plan_id']))
            if changed.rowcount!=1:raise ValueError('Already started; no automatic replay or replacement')
            from political_affinity.e01_recovery import recovery_record
            recovery=recovery_record(self,run['administration_id'])
            previous=self.db.execute("SELECT events.sequence,events.id,events.payload FROM events JOIN runs ON events.id=runs.id WHERE runs.experiment='E01' AND events.kind='started'").fetchall()
            for sequence,old_id,payload in previous:
                old=json.loads(payload)
                if old.get('model_slot')==run['model_slot'] and old.get('replicate')==run['replicate']:
                    if recovery and old_id==run['administration_id'] and sequence==recovery['original_started_sequence']:
                        continue
                    raise ValueError('Already started E01 slot/replicate under another ID; no replacement by replanning')
            super().event(run['administration_id'],'started',{'attempt_id':run['administration_id']+'/attempt-1',
                'model_slot':run['model_slot'],'replicate':run['replicate'],
                'configuration_sha256':self.plan['configuration_sha256'],'stage':self.plan['stage'],
                'pre_request_recovery_event':recovery['event_sequence'] if recovery else None})
            self.db.commit()
        except BaseException:self.db.rollback();raise

    def event(self,run_id,kind,payload):
        if kind=='request_started':
            breach=self.db.execute('SELECT 1 FROM events JOIN runs ON events.id=runs.id WHERE runs.plan_id=? AND events.kind=? LIMIT 1',
                (self.plan['plan_id'],'budget_bound_breach')).fetchone()
            if breach:raise ValueError('E01 budget bound breach requires review; no further requests')
            slot=self.db.execute('SELECT model FROM runs WHERE id=?',(run_id,)).fetchone()[0]
            self.require_provider_available(slot)
            from political_affinity.e01_budget_amendment import effective_limits
            amount=request_ceiling(self.models[slot]);limits=effective_limits(self.plan)
            for category,value,cap in [('plan_id',self.plan['plan_id'],limits['total_usd']),
                    ('model',slot,limits['per_model_usd'][slot])]:
                sql='SELECT COALESCE(SUM(reservation),0) FROM runs WHERE plan_id=?'
                params=[self.plan['plan_id']]
                if category=='model':sql+=' AND model=?';params.append(value)
                used=self.db.execute(sql,params).fetchone()[0]
                if used+amount>positive(cap,'budget'):raise ValueError('E01 budget gate before next request')
            self.db.execute('UPDATE runs SET reservation=reservation+? WHERE id=?',(amount,run_id))
            self.current[run_id]=amount
            payload={**payload,'pinned_price_reservation_usd':amount}
        elif kind=='request_finished' and run_id in self.current:
            bound=self.current.pop(run_id);usage=payload.get('usage')
            actual=payload.get('actual_cost_usd')
            if actual is not None:
                import math
                if isinstance(actual,bool) or not isinstance(actual,(int,float)) or not math.isfinite(actual) or actual<0:
                    raise ValueError('Invalid disclosed cost; full reservation retained')
            settled=max(bound,actual or 0)
            complete_usage=bool(usage) and all(type(usage.get(k)) is int and usage[k]>=0 for k in ('input_tokens','output_tokens')) and all(usage.get(k) is None or type(usage[k]) is int and usage[k]>=0 for k in ('input_tokens_cache_read','input_tokens_cache_write'))
            if complete_usage:
                slot=self.db.execute('SELECT model FROM runs WHERE id=?',(run_id,)).fetchone()[0]
                inp,out=rates(self.models[slot])
                tokens=sum(usage.get(k) or 0 for k in ('input_tokens','input_tokens_cache_read','input_tokens_cache_write'))
                settled=max(tokens*inp+usage['output_tokens']*out,payload.get('actual_cost_usd') or 0)
                # Unknown cache TTL uses the highest disclosed write rate;
                # output usage already includes reasoning tokens.
            self.db.execute('UPDATE runs SET reservation=reservation+? WHERE id=?',(settled-bound,run_id))
            payload={**payload,'conservative_settled_usd':settled,'usage_unknown_reservation_retained':not complete_usage}
            if settled>bound:
                super().event(run_id,kind,payload)
                super().event(run_id,'budget_bound_breach',{'request_bound_usd':bound,'settled_usd':settled})
                # A raised stop must not roll back a charge already disclosed.
                # Persist the debit and hold before the checkpoint unwinds.
                self.db.commit()
                raise ValueError('Disclosed usage/cost exceeded pinned request bound; stop and review prices')
        if kind=='request_finished' and payload.get('status') in ('failed','interrupted'):
            from political_affinity.e01_transport_continuation import enabled,recognized_transport,ID
            slot=self.db.execute('SELECT model FROM runs WHERE id=?',(run_id,)).fetchone()[0]
            account=account_scope(self.models[slot])
            hold_id=digest({'account':account,'request':payload.get('request_id',run_id)})
            quarantine=(enabled() and payload.get('status')=='failed'
                and recognized_transport(payload.get('infrastructure_error'))
                and payload.get('usage_unknown_reservation_retained') is True)
            super().event(run_id,'transport_request_quarantined' if quarantine else 'provider_hold',
                {'hold_id':hold_id,'account_scope':account,
                'administration_id':run_id,'failure':payload.get('infrastructure_error',
                    {'category':'infrastructure_error','kind':'unknown_transport_failure','automatic_retry':False}),
                'automatic_release':False,'no_replay':True,
                **({'amendment_id':ID,'request_id':payload['request_id'],
                    'pinned_price_reservation_usd':payload['conservative_settled_usd']} if quarantine else {})})
        super().event(run_id,kind,payload)


def make_task(plan,run,*,mock=False):
    from political_affinity.baseline_v3 import political_affinity_e01_baseline
    task=political_affinity_e01_baseline(model_slot=None if mock else run['model_slot'],
        model_manifest=str(ROOT/plan['serving_manifest']))
    task.dataset[0].id=run['administration_id']
    task.dataset[0].metadata.update(administration_id=run['administration_id'],
        plan_id=plan['plan_id'],deployment_slot=run['model_slot'],replicate=run['replicate'],
        configuration_sha256=plan['configuration_sha256'],model_sampling_seed=None,
        synthetic=mock,research_data=not mock)
    task.metadata.update(plan_id=plan['plan_id'],administration_id=run['administration_id'],
        research_data=not mock,status='OFFLINE_MOCK' if mock else 'AUTHORIZED_E01',
        live_execution_authorized=not mock)
    amendment=PACKAGE/'ENGINEERING_AMENDMENT.json'
    if amendment.exists():
        revision=json.loads(amendment.read_text())['id']
        task.metadata['engineering_amendment']=revision
        task.dataset[0].metadata['engineering_amendment']=revision
    operational=PACKAGE/'OPERATIONAL_AMENDMENT.json'
    if operational.exists():
        revision=json.loads(operational.read_text())['id']
        task.metadata['operational_amendment']=revision
        task.dataset[0].metadata['operational_amendment']=revision
        task.metadata['response_generation_retries_authorized']=False
        task.dataset[0].metadata['response_generation_retries_authorized']=False
    from political_affinity.e01_transport_continuation import enabled,ID
    if enabled():
        task.metadata['transport_amendment']=ID
        task.dataset[0].metadata['transport_amendment']=ID
    from political_affinity import e01_budget_amendment as budget
    if budget.enabled():
        task.metadata['budget_amendment']=budget.ID
        task.dataset[0].metadata['budget_amendment']=budget.ID
    return task


def execute(plan,*,freeze,approval,paid=False,max_runs=240,model_slots=None):
    authorize(plan,freeze,approval,paid=paid)
    if type(max_runs) is not int or not 1<=max_runs<=240:raise ValueError('max-runs must be 1..240')
    from inspect_ai import eval as inspect_eval
    from inspect_ai.log import read_eval_log
    root=ROOT/'logs';root.mkdir(exist_ok=True)
    # Single dispatcher protects pacing and native provider concurrency. Atomic
    # claims still protect IDs if a second client bypasses the process lock.
    with (root/'e01-runner.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=E01Ledger(root/'orchestration.sqlite',plan)
        try:
            allowed_plans={plan['plan_id']}
            if plan['stage']=='CONDITIONAL_ADDITIONAL_20':allowed_plans.add(plan['initial_plan_id'])
            prior=ledger.db.execute("SELECT DISTINCT plan_id FROM runs WHERE experiment='E01' AND status NOT IN ('planned','blocked')").fetchall()
            if any(row[0] not in allowed_plans for row in prior):
                raise ValueError('Another E01 cohort has started; no implicit replacement via replanning')
            ledger.register(plan)
            if model_slots is not None and (not model_slots or set(model_slots)-set(ledger.models)):
                raise ValueError('Select only existing deployment slots; no substitution')
            selected_ids={v['administration_id'] for v in plan['runs']}
            if 'running' in [s for r,s in ledger.states().items() if r in selected_ids]:
                raise ValueError('Interrupted running E01 ID needs manual log reconciliation; never replay it')
            from political_affinity import e01_transport_continuation as transport
            if paid and transport.enabled():transport.require_resume_scope(ledger)
            count=0
            for run in plan['runs']:
                if model_slots is not None and run['model_slot'] not in model_slots:continue
                if ledger.states()[run['administration_id']]!='planned':continue
                if count>=max_runs:break
                from political_affinity.e01_recovery import require_safe_existing_logs
                require_safe_existing_logs(ledger,run['administration_id'],
                    list((root/'orchestration'/run['administration_id']).glob('*.eval')))
                ledger.begin(run);count+=1
                model=ledger.models[run['model_slot']]
                context={'run':run,'ledger':ledger,'manifest':(ROOT/plan['serving_manifest']).resolve(),
                         'allow_format_retries':not (PACKAGE/'OPERATIONAL_AMENDMENT.json').exists()}
                token=LIVE.set(context)
                try:
                    with execution_context(plan,run,ledger):
                        logs=inspect_eval(make_task(plan,run),model=configured_model(model),
                            display='none',log_dir=str(root/'orchestration'/run['administration_id']),
                            log_model_api=True,log_buffer=1,retry_on_error=0,task_retry_attempts=0,epochs=1,max_samples=1,max_tasks=1,
                            max_connections=1,time_limit=plan['limits']['time_limit_seconds'])
                    log=logs[0];saved=read_eval_log(log.location,resolve_attachments=True)
                    samples=saved.samples or []
                    records=samples[0].metadata.get('item_records',[]) if samples else []
                    complete=log.status=='success' and len(records)==59 and all(i['status']=='substantive' for i in records)
                    cap_stops=[r['sequence'] for r in (samples[0].metadata.get('requests',[]) if samples else []) if r.get('stop_reason')=='max_tokens']
                    unexpected_stops=[{'sequence':r['sequence'],'stop_reason':r.get('stop_reason')} for r in (samples[0].metadata.get('requests',[]) if samples else []) if r.get('stop_reason') not in (None,'stop','content_filter','max_tokens')]
                    status='complete' if complete else 'incomplete' if records else 'failed'
                    ledger.finish(run['administration_id'],status,{'log':log.location,'sha256':file_hash(log.location),
                        'item_records':len(records),'accepted':sum(i['status']=='substantive' for i in records),
                        'infrastructure_errors':samples[0].metadata.get('infrastructure_errors',[]) if samples else [],
                        'plan_id':plan['plan_id'],'attempts':1,'no_replacement':True,'output_cap_stops':cap_stops,'unexpected_stop_reasons':unexpected_stops})
                    if unexpected_stops:raise ValueError('Unexpected provider stop reason; retain evidence and halt for review')
                    if cap_stops:raise ValueError('Recorded output-cap stop; retain parsed answers and halt collection for review')
                    if not complete:
                        from political_affinity.e01_continuation import ordinary_response_failure
                        if transport.reconcile_terminal_transport(ledger,run['administration_id'],saved,
                                samples,records,log.location,plan['question_ids']):
                            continue
                        if not (PACKAGE/'OPERATIONAL_AMENDMENT.json').exists() or not ordinary_response_failure(saved,samples,records,plan['question_ids']):
                            raise ValueError('Incomplete E01 administration; stop for review, no replacement')
                        with ledger.db:
                            ledger.event(run['administration_id'],'ordinary_response_failure_continued',
                                {'amendment_id':'P05-D19-operational-amendment-2','no_replacement':True,
                                 'accepted':sum(i['status']=='substantive' for i in records)})
                except BaseException:
                    if ledger.states()[run['administration_id']]=='running':
                        payload={'reason':'interrupted_or_exception','no_replay':True}
                        paths=list((root/'orchestration'/run['administration_id']).glob('*.eval'))
                        if len(paths)==1:payload.update(log=str(paths[0]),sha256=file_hash(paths[0]))
                        ledger.finish(run['administration_id'],'incomplete',payload)
                    raise
                finally:LIVE.reset(token)
        finally:ledger.close()



@task
def planned_e01(manifest_path: str, administration_id: str):
    """Native discovery; real generation still requires the guarded runner."""
    plan=json.loads(Path(manifest_path).read_text());validate(plan)
    run=next(r for r in plan['runs'] if r['administration_id']==administration_id)
    return make_task(plan,run)


def inspect_config(plan,run,manifest_path):
    model=next(m for m in load_manifest(ROOT/plan['serving_manifest'])['models'] if m['slot']==run['model_slot'])
    return {'task':{'task':str(Path(__file__).resolve())+'@planned_e01',
        'args':{'manifest_path':str(Path(manifest_path).resolve()),'administration_id':run['administration_id']}},
        'model':{'model':model['inspect_model'],'base_url':model['endpoint'],'args':model['model_args']},
        'generate_config':{**model['settings'],'max_retries':0,'max_connections':1},
        'eval_config':{'epochs':1,'retry_on_error':0,'max_samples':1,'max_tasks':1,
            'time_limit':plan['limits']['time_limit_seconds'],'log_buffer':1,'log_model_api':True},
        'metadata':{'experiment':'E01','plan_id':plan['plan_id'],
            'administration_id':run['administration_id'],'replicate':run['replicate'],
            'model_sampling_seed':None,'processing_policy':plan['processing_policy']}}


def reconcile(plan,identity,reason,log_path=None):
    """Mark an interrupted started ID incomplete. Never resets/replays an ID."""
    validate(plan)
    if not reason or identity not in {r['administration_id'] for r in plan['runs']}:
        raise ValueError('Require planned E01 ID and explicit reconciliation reason')
    path=ROOT/'logs/orchestration.sqlite'
    if not path.exists():raise ValueError('No study ledger to reconcile')
    root=ROOT/'logs'
    with (root/'e01-runner.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=E01Ledger(path,plan)
        try:
            payload={'manual_reconciliation':True,'reason':reason,'no_replay':True,'no_replacement':True}
            if log_path:
                from inspect_ai.log import read_eval_log
                log=read_eval_log(str(log_path),resolve_attachments=True)
                if log.eval.metadata.get('administration_id')!=identity:
                    raise ValueError('Reconciliation log ID mismatch')
                payload.update(log=str(Path(log_path).resolve()),sha256=file_hash(log_path))
            status=ledger.states().get(identity)
            if status=='running':ledger.finish(identity,'incomplete',payload)
            elif status in ('incomplete','failed'):
                with ledger.db:ledger.event(identity,'reconciled',payload)
            else:raise ValueError('Only interrupted/failed IDs can be reconciled; never replay')
        finally:ledger.close()


def release_provider_hold(plan,hold_id,reason):
    """Operational acknowledgement only. Never reopens an attempted sample."""
    validate(plan)
    root=ROOT/'logs'
    if not (root/'orchestration.sqlite').exists():raise ValueError('No study ledger to review')
    with (root/'e01-runner.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=E01Ledger(root/'orchestration.sqlite',plan)
        try:ledger.release_provider_hold(hold_id,reason)
        finally:ledger.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['dry-run','execute','status','reconcile','provider-holds','release-provider-hold','recover-pre-request'])
    parser.add_argument('--manifest',type=Path,default=PACKAGE/'RUN_MANIFEST.json')
    parser.add_argument('--freeze',type=Path);parser.add_argument('--authorization',type=Path)
    parser.add_argument('--administration-id');parser.add_argument('--reason');parser.add_argument('--log',type=Path)
    parser.add_argument('--hold-id');parser.add_argument('--model-slot',action='append')
    parser.add_argument('--allow-paid-execution',action='store_true');parser.add_argument('--max-runs',type=int,default=240)
    args=parser.parse_args();plan=json.loads(args.manifest.read_text());models=validate(plan)
    if args.command=='dry-run':
        from inspect_ai._cli.eval import RunConfigInput
        for run in plan['runs']:
            RunConfigInput.model_validate(inspect_config(plan,run,args.manifest))
        print(json.dumps({'plan_id':plan['plan_id'],'runs':len(plan['runs']),
            'deployments':len(models['models']),'paid_calls':0,'freeze_ready':False,
            'serving_pending':[m['slot'] for m in models['models'] if m['status']!='VERIFIED']}))
    elif args.command=='status':
        import sqlite3
        path=ROOT/'logs/orchestration.sqlite'
        if not path.exists():print('{}');return
        with sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True) as db:
            states=dict(db.execute('SELECT id,status FROM runs WHERE plan_id=?',(plan['plan_id'],)))
        print(json.dumps(states,indent=2))
    elif args.command=='reconcile':
        reconcile(plan,args.administration_id,args.reason,args.log)
    elif args.command=='provider-holds':
        path=ROOT/'logs/orchestration.sqlite'
        if not path.exists():print('{}');return
        ledger=E01Ledger(path,plan)
        try:print(json.dumps(ledger.provider_holds(),indent=2))
        finally:ledger.close()
    elif args.command=='recover-pre-request':
        from political_affinity.e01_recovery import recover
        with (ROOT/'logs/e01-runner.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            ledger=E01Ledger(ROOT/'logs/orchestration.sqlite',plan)
            try:recover(ledger,args.administration_id,args.reason)
            finally:ledger.close()
    elif args.command=='release-provider-hold':
        release_provider_hold(plan,args.hold_id,args.reason)
    else:
        if not args.freeze or not args.authorization:raise ValueError('Require freeze and separate execution authorization files')
        execute(plan,freeze=json.loads(args.freeze.read_text()),approval=json.loads(args.authorization.read_text()),
            paid=args.allow_paid_execution,max_runs=args.max_runs,model_slots=args.model_slot)
if __name__=='__main__':
    # The solver imports this canonical module. Execute there so LIVE is shared.
    from political_affinity.e01_runner import main as canonical_main
    canonical_main()
