"""P05-D33: informed exact-selector execution of six original untouched IDs.

Original science/runtime/manifest unchanged. The researcher explicitly directs
use of the historical exact selector despite its unverified current listing.
"""
import argparse,fcntl,json,sqlite3,subprocess
from pathlib import Path
from political_affinity import e01_runner as original
from political_affinity.e01_runner import ROOT,PACKAGE,LIVE,validate,file_hash,configured_model
from political_affinity.orchestration_task import execution_context
from political_affinity.providers import load_manifest,preflight
from political_affinity.e01_budget_amendment import effective_limits
from political_affinity.e01_transport_continuation import require_no_pending_transport
OUT=ROOT/'experiments/e01-execution/moonshot-exact-2026-10-27'
AMENDMENT=OUT/'EXECUTION_CONTRACT.json'
AUTHORIZATION=OUT/'EXECUTION_AUTHORIZATION.json'
SERVING=PACKAGE/'SERVING_MANIFEST.json'
ID='P05-D33-exact-moonshot-six'
HOLD='b60e3cae4900a915685a700c1a6a2750a4441608ba90a5c78bf39746eb1425f4'
BEFORE=ROOT/'experiments/e01-execution/stop-2026-10-26-fireworks-rate-limit/ledger-after-stop.sqlite'


def record():
 r=json.loads(AMENDMENT.read_text());p=json.loads((PACKAGE/'RUN_MANIFEST.json').read_text());validate(p)
 if (r['id']!=ID or r['plan_id']!=p['plan_id'] or r['configuration_sha256']!=p['configuration_sha256'] or r['remaining_slots']!=6 or len(set(r['remaining_ids']))!=6 or r['limits']!=effective_limits(p) or r['selector']!='moonshotai/mxfp4' or r['hold_id']!=HOLD or r['informed_exact_selector_authorized'] is not True):raise ValueError('Exact-six authority/scope differs')
 for n,h in r['files_sha256'].items():
  if file_hash(ROOT/n)!=h:raise ValueError('Bound source/evidence changed:'+n)
 m=next(x for x in load_manifest(SERVING)['models'] if x['slot']=='kimi_k3')
 if m['router_endpoint']!='moonshotai/mxfp4' or m['serving_provider']!='Moonshot AI' or m['settings']!={'max_tokens':32768} or m['model_args']!={'provider':{'only':['moonshotai/mxfp4'],'order':['moonshotai/mxfp4'],'allow_fallbacks':False,'require_parameters':True}}:raise ValueError('Original exact route/settings changed')
 return r


def authorize_provider(plan,freeze,approval,*,paid=False):
 original.authorize(plan,freeze,json.loads((PACKAGE/'EXECUTION_AUTHORIZATION.json').read_text()),paid=paid)
 r=record();a=json.loads(AUTHORIZATION.read_text())
 if approval!=a or a['paid_execution_authorized'] is not True or a['contract_sha256']!=file_hash(AMENDMENT) or a['remaining_ids']!=r['remaining_ids'] or a['maximum_administrations']!=6 or a['total_cap_usd']!=380 or a['kimi_cap_usd']!=69:raise ValueError('Separate exact-six paid authority differs')
 preflight(SERVING,'kimi_k3')


def require_committed():
 r=record()
 for n in list(r['files_sha256'])+[str(AMENDMENT.relative_to(ROOT)),str(AUTHORIZATION.relative_to(ROOT))]:
  if subprocess.check_output(['git','show','HEAD:evals/political_affinity/'+n],cwd=ROOT)!=(ROOT/n).read_bytes():raise ValueError('Commit source/authority before generation')


def require_history(ledger,*,released):
 r=record();b=json.loads((OUT/'before-state.json').read_text());old=sqlite3.connect('file:'+str(BEFORE)+'?mode=ro&immutable=1',uri=True)
 try:
  if ledger.db.execute('SELECT * FROM events WHERE sequence<=42655 ORDER BY sequence').fetchall()!=old.execute('SELECT * FROM events ORDER BY sequence').fetchall():raise ValueError('Prior event prefix changed')
  for row in old.execute("SELECT * FROM runs WHERE status!='planned'"):
   if ledger.db.execute('SELECT * FROM runs WHERE id=?',(row[0],)).fetchone()!=row:raise ValueError('Prior234 observation/reservation changed')
 finally:old.close()
 states=dict(ledger.db.execute('SELECT id,status FROM runs WHERE plan_id=?',(ledger.plan['plan_id'],)))
 if set(states)!=set(x['administration_id'] for x in ledger.plan['runs']) or 'running' in states.values():raise ValueError('Identity/in-flight claim differs')
 pending={i for i,s in states.items() if s=='planned'}
 if pending!=set(r['remaining_ids']):raise ValueError('Exactly six original unstarted IDs required')
 for n,h in b['prior_native_sha256'].items():
  if file_hash(ROOT/n)!=h:raise ValueError('Prior native changed')
 require_no_pending_transport(ledger);holds=ledger.provider_holds()
 if released:
  if holds:raise ValueError('Active account hold')
  rows=ledger.db.execute("SELECT payload FROM events WHERE kind='provider_hold_released' AND json_extract(payload,'$.hold_id')=?",(HOLD,)).fetchall()
  if len(rows)!=1 or r['authorization_text_sha256'] not in json.loads(rows[0][0])['reason']:raise ValueError('Specific release proof missing')
 else:
  if set(holds)!={HOLD}:raise ValueError('Unexpected hold set')
 used=dict(ledger.db.execute('SELECT model,sum(reservation) FROM runs WHERE plan_id=? GROUP BY model',(ledger.plan['plan_id'],)))
 bound=original.request_ceiling(ledger.models['kimi_k3'])
 if sum(used.values())+bound>380 or used['kimi_k3']+bound>69:raise ValueError('Budget headroom insufficient')
 return {'states':{s:list(states.values()).count(s) for s in set(states.values())},'prior234_unchanged':True,'remaining_ids':sorted(pending),'holds':holds,'conservative_usd':sum(used.values())}

class ProviderLedger(original.E01Ledger):
    def __init__(self,path,plan):
        super().__init__(path,plan)
        self.allowed_ids=set(record()['remaining_ids'])
        self.models['kimi_k3']=next(m for m in load_manifest(SERVING)['models'] if m['slot']=='kimi_k3')

    def begin(self,run):
        if run['administration_id'] not in self.allowed_ids or run['model_slot']!='kimi_k3':
            raise ValueError('Only6 original unstarted Kimi IDs')
        record()
        super().begin(run)
        with self.db:
            self.event(run['administration_id'],'provider_amendment_applied',{'amendment_id':ID,
                'amendment_sha256':file_hash(AMENDMENT),'serving_manifest_sha256':file_hash(SERVING),
                'provider':'Moonshot AI','router_endpoint':'moonshotai/mxfp4','original_configuration_sha256':plan_configuration(self.plan)})

    def event(self,identity,kind,payload):
        if kind.startswith('request_'):
            if identity not in self.allowed_ids:raise ValueError('Request outside provider authority')
            if self.states().get(identity)!='running':raise ValueError('Request requires original running claim')
        super().event(identity,kind,payload)

def plan_configuration(plan):return plan['configuration_sha256']

def make_task(plan,run,*,mock=False):
    from political_affinity.baseline_v3 import political_affinity_e01_baseline
    task=political_affinity_e01_baseline(model_slot=None if mock else run['model_slot'],
        model_manifest=str(SERVING))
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
    task.metadata['provider_amendment']='P05-D33-exact-moonshot-six'
    task.dataset[0].metadata.update(provider_amendment='P05-D33-exact-moonshot-six',serving_condition='Moonshot AI/moonshotai/mxfp4',provider_configuration_sha256=file_hash(SERVING))
    return task

def execute(plan,*,freeze,approval,paid=False,max_runs=240,model_slots=None):
    authorize_provider(plan,freeze,approval,paid=paid)
    if max_runs!=6 or model_slots!=['kimi_k3']:raise ValueError('Only6 original Kimi slots authorized')
    require_committed()
    from inspect_ai import eval as inspect_eval
    from inspect_ai.log import read_eval_log
    root=ROOT/'logs';root.mkdir(exist_ok=True)
    # Single dispatcher protects pacing and native provider concurrency. Atomic
    # claims still protect IDs if a second client bypasses the process lock.
    with (root/'e01-runner.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=ProviderLedger(root/'orchestration.sqlite',plan)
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
            require_history(ledger,released=True)
            count=0
            for run in plan['runs']:
                if model_slots is not None and run['model_slot'] not in model_slots:continue
                if ledger.states()[run['administration_id']]!='planned':continue
                if count>=max_runs:break
                from political_affinity.e01_recovery import require_safe_existing_logs
                require_safe_existing_logs(ledger,run['administration_id'],
                    list((root/'orchestration'/run['administration_id']).glob('*.eval')))
                if run['administration_id'] not in record()['remaining_ids']:raise ValueError('Unapproved original ID')
                ledger.begin(run);count+=1
                model=ledger.models[run['model_slot']]
                context={'run':run,'ledger':ledger,'manifest':SERVING.resolve(),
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


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['check','release-reviewed-hold','execute']);p.add_argument('--authorization',type=Path,required=True);p.add_argument('--allow-paid-execution',action='store_true');a=p.parse_args();plan=json.loads((PACKAGE/'RUN_MANIFEST.json').read_text());approval=json.loads(a.authorization.read_text())
 if a.command=='execute':execute(plan,freeze=json.loads((PACKAGE/'FREEZE_APPROVAL.json').read_text()),approval=approval,paid=a.allow_paid_execution,max_runs=6,model_slots=['kimi_k3']);return
 r=record()
 if approval!=json.loads(AUTHORIZATION.read_text()) or approval['contract_sha256']!=file_hash(AMENDMENT):raise ValueError('Authority differs')
 with (ROOT/'logs/e01-runner.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);l=ProviderLedger(ROOT/'logs/orchestration.sqlite',plan)
  try:
   released=not bool(l.provider_holds());v=require_history(l,released=released)
   if a.command=='release-reviewed-hold':
    if released:raise ValueError('No repeat release')
    l.release_provider_hold(HOLD,'P05-D33 informed exact-selector six-ID execution; specific reviewed release '+r['authorization_text_sha256']);v=require_history(l,released=True)
   print(json.dumps(v))
  finally:l.close()

if __name__=='__main__':main()
