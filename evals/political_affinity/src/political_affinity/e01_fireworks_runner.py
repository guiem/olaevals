"""P05-D28: prospective fixed-provider CLI for18 original Kimi IDs only.

Original registered sources and validation stay unchanged. Dispatch is derived
from the amended original runner; original LIVE context, ledger accounting,
no-replay guards, scorer, pacing and terminal interruption rules are reused.
"""
import argparse
import fcntl
import json
import sqlite3
import subprocess
from pathlib import Path
from political_affinity import e01_runner as original
from political_affinity.e01_runner import ROOT,PACKAGE,LIVE,validate,file_hash,configured_model
from political_affinity.orchestration_task import execution_context
from political_affinity.providers import load_manifest,preflight
from political_affinity.e01_budget_amendment import effective_limits
from political_affinity.e01_transport_continuation import require_no_pending_transport

OUT=ROOT/'experiments/e01-execution/provider-amendment-5'
AMENDMENT=OUT/'PROVIDER_AMENDMENT.json'
AUTHORIZATION=OUT/'EXECUTION_AUTHORIZATION.json'
SERVING=OUT/'SERVING_MANIFEST.json'
ID='P05-D28-provider-amendment-5'
HOLD='07c3876a8c91399e642c963aa54d4c98c66142a915c215463f94ab79b7de8a43'


def record():
    r=json.loads(AMENDMENT.read_text());plan=json.loads((PACKAGE/'RUN_MANIFEST.json').read_text())
    if (r['id']!=ID or not r['researcher_authorized'] or r['plan_id']!=plan['plan_id']
            or r['configuration_sha256']!=plan['configuration_sha256']
            or r['limits']!=effective_limits(plan) or r['limits']['total_usd']!=380
            or r['limits']['per_model_usd']['kimi_k3']!=69
            or r['remaining_slots']!=18 or r['hold_id']!=HOLD
            or r['remaining_ids']!=json.loads((OUT/'before-state.json').read_text())['remaining_ids']):
        raise ValueError('Provider amendment authority/scope/caps differ')
    for name,expected in r['files_sha256'].items():
        if file_hash(ROOT/name)!=expected:raise ValueError('Provider amendment pinned file changed: '+name)
    # The original chain still verifies all scientific bytes and prior amendments.
    validate(plan)
    b=json.loads((OUT/'before-state.json').read_text())
    if file_hash(ROOT/b['before_backup_file'])!=b['before_backup_sha256'] or r['before_backup_sha256']!=b['before_backup_sha256']:
        raise ValueError('Before-ledger backup changed')
    models=load_manifest(SERVING);old=load_manifest(ROOT/plan['serving_manifest'])
    for a,b in zip(models['models'],old['models']):
        if a['slot']!='kimi_k3':
            a=dict(a);b=dict(b);a.pop('verification');b.pop('verification')
            if a!=b:raise ValueError('Other model altered')
        elif (a['settings']!=b['settings'] or a['omitted_settings']!=b['omitted_settings']
              or a['unsupported_settings']!=b['unsupported_settings']
              or a['inspect_model']!=b['inspect_model'] or a['resolved_model_ids']!=b['resolved_model_ids']
              or a['model_args']!={'provider':{'only':['fireworks/us'],'order':['fireworks/us'],'allow_fallbacks':False,'require_parameters':True}}
              or a['serving_provider']!='Fireworks'):
            raise ValueError('Approved Kimi controls or fixed endpoint changed')
    return r


def authorize_provider(plan,freeze,approval,*,paid=False):
    # Keep the original actual CLI gate, plus a separate exact18 provider gate.
    original.authorize(plan,freeze,json.loads((PACKAGE/'EXECUTION_AUTHORIZATION.json').read_text()),paid=paid)
    r=record();expected=json.loads(AUTHORIZATION.read_text())
    if (approval!=expected or expected['paid_execution_authorized'] is not True
            or expected['amendment_sha256']!=file_hash(AMENDMENT)
            or expected['remaining_ids']!=r['remaining_ids'] or expected['maximum_administrations']!=18
            or expected['serving_manifest_sha256']!=file_hash(SERVING)
            or expected['total_cap_usd']!=380 or expected['kimi_cap_usd']!=69
            or not expected['approved_by'] or not expected['no_replay_or_replacement']):
        raise ValueError('Separate provider execution authorization differs')
    preflight(SERVING,'kimi_k3')


def require_committed():
    r=record()
    paths=list(r['files_sha256'])+[str(AMENDMENT.relative_to(ROOT)),str(AUTHORIZATION.relative_to(ROOT))]
    for name in paths:
        committed=subprocess.check_output(['git','show','HEAD:evals/political_affinity/'+name],cwd=ROOT)
        if committed!=(ROOT/name).read_bytes():raise ValueError('Provider amendment must be committed before generation: '+name)


def require_history(ledger,*,released):
    r=record();b=json.loads((OUT/'before-state.json').read_text())
    before=sqlite3.connect('file:'+str(ROOT/b['before_backup_file'])+'?mode=ro&immutable=1',uri=True)
    try:
        old=before.execute('SELECT * FROM events ORDER BY sequence').fetchall()
        if ledger.db.execute('SELECT * FROM events WHERE sequence<=? ORDER BY sequence',(b['last_sequence'],)).fetchall()!=old:
            raise ValueError('Prior historical events changed')
        cols=[x[1] for x in before.execute('PRAGMA table_info(runs)')];idcol=cols.index('id');statuscol=cols.index('status')
        prior=before.execute('SELECT * FROM runs ORDER BY id').fetchall()
        for row in prior:
            if row[statuscol]=='planned' and row[idcol] in r['remaining_ids']:continue
            if ledger.db.execute('SELECT * FROM runs WHERE id=?',(row[idcol],)).fetchone()!=row:
                raise ValueError('Prior terminal profile/reservation changed')
    finally:before.close()
    states=dict(ledger.db.execute('SELECT id,status FROM runs WHERE plan_id=?',(ledger.plan['plan_id'],)))
    if set(states)!=set(x['administration_id'] for x in ledger.plan['runs']) or 'running' in states.values():
        raise ValueError('Original identities or uncertain in-flight claim')
    pending={i for i,s in states.items() if s=='planned'}
    if not pending<=set(r['remaining_ids']):raise ValueError('Unapproved pending IDs')
    if not released and pending!=set(r['remaining_ids']):raise ValueError('Expected exactly18 never-started IDs')
    for name,h in b['native_sha256'].items():
        if file_hash(name)!=h:raise ValueError('Historical native evidence changed')
    require_no_pending_transport(ledger)
    holds=ledger.provider_holds()
    if released:
        if holds:raise ValueError('Active hold; no automatic release')
        rows=ledger.db.execute("SELECT payload FROM events WHERE kind='provider_hold_released' AND json_extract(payload,'$.hold_id')=?",(HOLD,)).fetchall()
        if len(rows)!=1 or r['files_sha256'][str((OUT/'researcher-authorization.md').relative_to(ROOT))] not in json.loads(rows[0][0])['reason']:
            raise ValueError('Specific audited release missing')
    elif set(holds)!={HOLD} or holds[HOLD]['failure']['kind']!='temporary_rate_limit':
        raise ValueError('Unexpected account blocker')
    used=dict(ledger.db.execute('SELECT model,sum(reservation) FROM runs WHERE plan_id=? GROUP BY model',(ledger.plan['plan_id'],)))
    if sum(used.values())>380 or any(v>r['limits']['per_model_usd'][s] for s,v in used.items()):
        raise ValueError('Budget already exceeded')
    return {'states':{s:list(states.values()).count(s) for s in set(states.values())},'remaining_ids':sorted(pending),'prior222_preserved':True,'conservative_usd':sum(used.values()),'holds':holds}


class ProviderLedger(original.E01Ledger):
    def __init__(self,path,plan):
        super().__init__(path,plan)
        self.allowed_ids=set(record()['remaining_ids'])
        self.models['kimi_k3']=next(m for m in load_manifest(SERVING)['models'] if m['slot']=='kimi_k3')

    def begin(self,run):
        if run['administration_id'] not in self.allowed_ids or run['model_slot']!='kimi_k3':
            raise ValueError('Only18 original unstarted Kimi IDs')
        record()
        super().begin(run)
        with self.db:
            self.event(run['administration_id'],'provider_amendment_applied',{'amendment_id':ID,
                'amendment_sha256':file_hash(AMENDMENT),'serving_manifest_sha256':file_hash(SERVING),
                'provider':'Fireworks','router_endpoint':'fireworks/us','original_configuration_sha256':plan_configuration(self.plan)})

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
    task.metadata['provider_amendment']='P05-D28-provider-amendment-5'
    task.dataset[0].metadata.update(provider_amendment='P05-D28-provider-amendment-5',serving_condition='Fireworks/fireworks/us',provider_configuration_sha256=file_hash(SERVING))
    return task

def execute(plan,*,freeze,approval,paid=False,max_runs=240,model_slots=None):
    authorize_provider(plan,freeze,approval,paid=paid)
    if max_runs!=18 or model_slots!=['kimi_k3']:raise ValueError('Only18 original Kimi slots authorized')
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
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['check','release-reviewed-hold','execute'])
    parser.add_argument('--authorization',type=Path,required=True)
    parser.add_argument('--allow-paid-execution',action='store_true')
    args=parser.parse_args();plan=json.loads((PACKAGE/'RUN_MANIFEST.json').read_text())
    approval=json.loads(args.authorization.read_text());freeze=json.loads((PACKAGE/'FREEZE_APPROVAL.json').read_text())
    if args.command=='execute':
        execute(plan,freeze=freeze,approval=approval,paid=args.allow_paid_execution,max_runs=18,model_slots=['kimi_k3'])
    else:
        # Offline checks and explicit administrative release do not need keys.
        r=record()
        if approval!=json.loads(AUTHORIZATION.read_text()) or approval['amendment_sha256']!=file_hash(AMENDMENT):
            raise ValueError('Provider authorization differs')
        path=ROOT/'logs/orchestration.sqlite'
        with (ROOT/'logs/e01-runner.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            ledger=ProviderLedger(path,plan)
            try:
                released=not bool(ledger.provider_holds())
                evidence=require_history(ledger,released=released)
                if args.command=='release-reviewed-hold':
                    if released:raise ValueError('No repeated release')
                    ledger.release_provider_hold(HOLD,'P05-D28 explicit researcher provider amendment and specific release authority '+r['files_sha256'][str((OUT/'researcher-authorization.md').relative_to(ROOT))])
                    evidence=require_history(ledger,released=True)
                print(json.dumps(evidence))
            finally:ledger.close()


if __name__=='__main__':main()
