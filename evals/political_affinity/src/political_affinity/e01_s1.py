"""Registered E01-S1 completion supplement; no paid authority shipped.

Original E01 code/data stay unchanged. This module alone owns S1 claims,
per-call incremental/project gates, counts-only stopping and derived sidecars.
"""
import argparse
import hashlib
import zipfile
from datetime import datetime,timezone
import fcntl
import importlib.util
import json
import math
from pathlib import Path
import sqlite3
import subprocess

from political_affinity import e01_runner as original
from political_affinity.orchestration import Ledger,digest,file_hash
from political_affinity.orchestration_task import execution_context
from political_affinity.e01_failures import account_scope
from political_affinity.e01_transport_continuation import recognized_transport,require_no_pending_transport,reconcile_terminal_transport
from political_affinity.providers import load_manifest,preflight

ROOT=Path(__file__).resolve().parents[2]
PACKAGE=ROOT/'experiments/e01-s1/registration-v0.1'
TARGETS={'gemini38_flash':1,'gemini_flash':4,'grok47':1,'deepseek_chat':5,'mistral_large4':9}
CAPS={'gemini38_flash':5,'gemini_flash':10,'grok47':10,'deepseek_chat':5,'mistral_large4':70}
TAG='e01-s1-preregistered-v0.1'


def read(path):return json.loads(Path(path).read_text())


def validate(package=PACKAGE):
    package=Path(package);p=read(package/'RUN_MANIFEST.json')
    if p['plan_id']!=digest({k:v for k,v in p.items() if k!='plan_id'}):raise ValueError('S1 plan checksum')
    core={k:v for k,v in p.items() if k not in ('plan_id','runs','configuration_sha256')}
    if p['configuration_sha256']!=digest(core):raise ValueError('S1 configuration checksum')
    if p['experiment']!='E01-S1' or p['targets']!=TARGETS or p['attempt_caps']!={s:3*n for s,n in TARGETS.items()} or p['limits']['total_usd']!=100 or p['limits']['per_model_usd']!=CAPS or p['project_cap_usd']!=380:raise ValueError('S1 approved scope differs')
    if p['historical_counts']!={s:20-n for s,n in TARGETS.items()}:raise ValueError('Historical counts differ')
    for name,h in p['input_sha256'].items():
        if file_hash(ROOT/name)!=h:raise ValueError('Changed S1 bound input: '+name)
    baseline=read(ROOT/'experiments/e01-readiness/RUN_MANIFEST.json');original.validate(baseline)
    if p['original_plan_id']!=baseline['plan_id'] or p['question_ids']!=baseline['question_ids'] or p['original_configuration_sha256']!=baseline['configuration_sha256']:raise ValueError('Original scientific identity differs')
    expected=[]
    for slot in TARGETS:
        for n in range(1,3*TARGETS[slot]+1):
            identity={'configuration_sha256':p['configuration_sha256'],'model_slot':slot,'replicate':n}
            expected.append({**identity,'administration_id':'E01-S1-'+slot+'-'+digest(identity),'experiment':'E01-S1','status':'planned','blockers':[],'estimate':{'maximum_calls_with_schema_retry':59}})
    if p['runs']!=expected or len(expected)!=60 or set(r['administration_id'] for r in expected)&set(r['administration_id'] for r in baseline['runs']):raise ValueError('S1 immutable IDs differ')
    cohorts=read(ROOT/p['historical_cohorts']);inv=read(ROOT/'experiments/e01-analysis/inventory-v2/data/questionnaire-inventory.json')
    if sum(map(len,cohorts.values()))!=200 or len(cohorts)!=11 or 'kimi_k3' in cohorts:raise ValueError('Require 200 non-Kimi historical profiles')
    for slot,rows in cohorts.items():
        if {x['administration_id'] for x in rows}!={x['administration_id'] for x in inv if x['deployment']==slot and x['postprocessed_status']=='complete'}:raise ValueError('Historical cohort mismatch')
    models=load_manifest(ROOT/p['serving_manifest'])
    old={m['slot']:m for m in load_manifest(ROOT/baseline['serving_manifest'])['models']}
    for m in models['models']:
        if m['slot'] not in TARGETS:continue
        if m!=old[m['slot']]:raise ValueError('Exact original serving entry changed')
    if [m['slot'] for m in models['models'] if m['slot'] in TARGETS]!=list(TARGETS):raise ValueError('S1 five fixed routes only')
    return p


def authorize(p,package,approval,*,paid=False):
    if not paid:raise ValueError('Explicit --allow-paid-execution and separate future paid authorization required')
    if not approval or approval.get('paid_execution_authorized') is not True:raise ValueError('Separate paid authorization withheld')
    if datetime.now(timezone.utc).date().isoformat()>'2026-12-31':raise ValueError('Pinned promotional pricing expired; prospective review required')
    package=Path(package)
    if p!=read(package/'RUN_MANIFEST.json'):raise ValueError('Passed plan differs from frozen manifest')
    freeze=read(package/'FREEZE.json')
    if freeze.get('tag_object')!=subprocess.check_output(['git','rev-parse',TAG],cwd=ROOT,text=True).strip() or freeze.get('registered_commit')!=subprocess.check_output(['git','rev-parse',TAG+'^{commit}'],cwd=ROOT,text=True).strip():raise ValueError('Registration/freeze tag identity mismatch')
    if not freeze.get('frozen') or freeze['plan_id']!=p['plan_id'] or freeze['manifest_sha256']!=file_hash(package/'RUN_MANIFEST.json'):raise ValueError('Missing S1 freeze')
    if not approval or approval.get('paid_execution_authorized') is not True or approval.get('plan_id')!=p['plan_id'] or approval.get('freeze_sha256')!=file_hash(package/'FREEZE.json') or approval.get('maximum_administrations')!=60 or not approval.get('authorization') or not approval.get('approved_by'):raise ValueError('No separate exact S1 paid authorization')
    authorized=datetime.fromisoformat(approval['approved_at'])
    if authorized.tzinfo is None or not datetime.fromisoformat(freeze['frozen_at'])<=authorized<=datetime.now(timezone.utc):raise ValueError('Invalid authorization chronology')
    clearance=read(ROOT/approval['operational_clearance'])
    if file_hash(ROOT/approval['operational_clearance'])!=approval['operational_clearance_sha256'] or clearance.get('ready') is not True or clearance.get('plan_id')!=p['plan_id'] or not clearance.get('reviewed_by'):raise ValueError('Operational clearance unresolved')
    if clearance.get('routes_verified')!=list(TARGETS) or clearance.get('serving_manifest_sha256')!=file_hash(ROOT/p['serving_manifest']) or any(clearance.get(k) is not True for k in ['price_bounds_verified','shared_account_restrictions_reviewed','provider_defaults_unchanged','no_unrelated_inflight']):raise ValueError('Incomplete operational route/pricing/account review')
    if not clearance.get('evidence_sha256'):raise ValueError('Missing current operational evidence')
    for name,h in clearance['evidence_sha256'].items():
        if file_hash(ROOT/name)!=h:raise ValueError('Changed operational evidence')
    checked=datetime.fromisoformat(clearance['verified_at'])
    if checked.tzinfo is None or not 0<=(datetime.now(timezone.utc)-checked).total_seconds()<=86400:raise ValueError('Refresh read-only route/account/pricing verification')
    expected={'total_usd':100,'per_model_usd':CAPS,'project_usd':380}
    if approval.get('limits')!=expected:raise ValueError('Exact S1/project limits required')
    # Require the published annotated registration and the exact frozen payload.
    if subprocess.check_output(['git','cat-file','-t',TAG],cwd=ROOT,text=True).strip()!='tag':raise ValueError('Annotated S1 registration missing')
    for name in list(p['input_sha256'])+[str((package/'RUN_MANIFEST.json').relative_to(ROOT))]:
        if subprocess.check_output(['git','show',TAG+':evals/political_affinity/'+name],cwd=ROOT)!=(ROOT/name).read_bytes():raise ValueError('Unpublished/changed registered S1 input')
    for slot in TARGETS:preflight(ROOT/p['serving_manifest'],slot)


class S1Ledger(Ledger):
    def __init__(self,path,plan):
        super().__init__(path);self.plan=plan
        self.models={m['slot']:m for m in load_manifest(ROOT/plan['serving_manifest'])['models'] if m['slot'] in TARGETS}
        self.current={}
        self.historical_counts={s:len(rows) for s,rows in read(ROOT/plan['historical_cohorts']).items()}
        self.allowed={r['administration_id']:r for r in plan['runs']}

    def register(self,plan):
        if plan!=self.plan:raise ValueError('Only exact S1 manifest')
        for r in plan['runs']:
            old=self.db.execute('select plan_id,experiment,model from runs where id=?',(r['administration_id'],)).fetchone()
            if old and old!=(plan['plan_id'],'E01-S1',r['model_slot']):raise ValueError('Existing identity collision')
        super().register(plan)

    def provider_holds(self):
        holds={}
        for kind,payload in self.db.execute("select kind,payload from events where kind in ('provider_hold','provider_hold_released') order by sequence"):
            e=json.loads(payload)
            if kind=='provider_hold':holds[e['hold_id']]=e
            else:holds.pop(e['hold_id'],None)
        return holds

    def require_history(self):
        before=sqlite3.connect('file:'+str(ROOT/self.plan['original_ledger'])+'?mode=ro&immutable=1',uri=True)
        try:
            if self.db.execute('select * from events where sequence<=42662 order by sequence').fetchall()!=before.execute('select * from events order by sequence').fetchall():raise ValueError('Original event prefix changed')
            for r in before.execute('select * from runs'):
                if self.db.execute('select * from runs where id=?',(r[0],)).fetchone()!=r:raise ValueError('Original observation/reservation changed')
        finally:before.close()
        expected={r['administration_id'] for r in read(ROOT/'experiments/e01-readiness/RUN_MANIFEST.json')['runs']}
        actual={r[0] for r in self.db.execute("select id from runs where experiment='E01'")}
        if actual!=expected:raise ValueError('Original240 identity set changed')
        # A historical uncertain E01 request is preserved, never replayed. Only
        # new S1 running claims block dispatcher re-entry.
        if self.db.execute("select 1 from runs where status='running'").fetchone():raise ValueError('Running study claim: explicit reconciliation, never replay')
        require_no_pending_transport(self)
        if self.provider_holds():raise ValueError('Active account hold requires explicit reviewed release; no bypass')
        foreign=self.db.execute("select 1 from runs where experiment='E01-S1' and plan_id<>?",(self.plan['plan_id'],)).fetchone()
        if foreign:raise ValueError('Another S1 plan exists; no replacement via replanning')

    def combined_count(self,slot):
        added=0;seen=set()
        for identity,payload in self.db.execute("select events.id,payload from events join runs on runs.id=events.id where runs.plan_id=? and runs.model=? and kind='s1_derived_finalized'",(self.plan['plan_id'],slot)):
            e=json.loads(payload)
            if e['sidecar'] in seen:raise ValueError('Duplicate derived finalization')
            seen.add(e['sidecar'])
            if file_hash(Path(e['sidecar']))!=e['sidecar_sha256'] or file_hash(Path(e['native_log']))!=e['native_sha256']:raise ValueError('Derived/native evidence changed')
            d=read(e['sidecar'])
            _,_,actual=extract_native(self.plan,identity,e['native_log'])
            if d!=actual:raise ValueError('Derived evidence does not reproduce from native')
            if d['complete']!=e['complete'] or d['extractor_sha256']!=file_hash(ROOT/self.plan['extractor']):raise ValueError('Changed derived eligibility')
            added+=bool(e['complete'])
        return self.historical_counts[slot]+added

    def gate(self,slot,amount):
        if not math.isfinite(amount) or amount<0:raise ValueError('Invalid reservation')
        if self.provider_holds():raise ValueError('Active account hold')
        if self.db.execute("select 1 from events join runs on runs.id=events.id where experiment='E01-S1' and kind='budget_bound_breach'").fetchone():raise ValueError('Prior S1 billing breach requires review')
        # S1 allowance is separate. Original E01-only per-model caps are neither
        # changed nor reused; account holds remain independent global blockers.
        total=self.db.execute('select coalesce(sum(reservation),0) from runs where plan_id=?',(self.plan['plan_id'],)).fetchone()[0]
        model=self.db.execute('select coalesce(sum(reservation),0) from runs where plan_id=? and model=?',(self.plan['plan_id'],slot)).fetchone()[0]
        project=self.db.execute("select coalesce(sum(reservation),0) from runs where experiment in ('E01','E01-S1')").fetchone()[0]
        if total+amount>100 or model+amount>CAPS[slot] or project+amount>380:raise ValueError('S1 model/total/project budget gate')

    def begin(self,run):
        if self.allowed.get(run['administration_id'])!=run:raise ValueError('Not a new registered S1 ID')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            slot=run['model_slot']
            if self.db.execute("select 1 from runs where experiment='E01-S1' and status='running'").fetchone():raise ValueError('Running S1 claim; no replay')
            self.gate(slot,original.request_ceiling(self.models[slot]))
            if self.combined_count(slot)>=20:raise ValueError('Completion target already met')
            started=self.db.execute("select count(*) from events join runs on events.id=runs.id where runs.plan_id=? and model=? and kind='started'",(self.plan['plan_id'],slot)).fetchone()[0]
            if started>=self.plan['attempt_caps'][slot]:raise ValueError('Attempt ceiling')
            next_id=next((r['administration_id'] for r in self.plan['runs'] if r['model_slot']==slot and self.states().get(r['administration_id'])=='planned'),None)
            if run['administration_id']!=next_id:raise ValueError('Fixed new-ID order; no skips/replays')
            changed=self.db.execute("update runs set status='running' where id=? and status='planned' and plan_id=?",(run['administration_id'],self.plan['plan_id']))
            if changed.rowcount!=1:raise ValueError('Already started; never replay')
            super().event(run['administration_id'],'started',{'replicate':run['replicate'],'model_slot':slot,'configuration_sha256':self.plan['configuration_sha256'],'no_replay':True})
            self.db.commit()
        except BaseException:self.db.rollback();raise

    def event(self,identity,kind,payload):
        if identity not in self.allowed:raise ValueError('Cannot mutate an original/non-S1 ID')
        if kind.startswith('request_'):
            if self.states().get(identity)!='running':raise ValueError('Request requires S1 claim')
            rid=payload['request_id'];slot=self.allowed[identity]['model_slot']
            seen=self.db.execute("select kind from events where id=? and json_extract(payload,'$.request_id')=? and kind in ('request_started','request_finished')",(identity,rid)).fetchall()
            if kind=='request_started':
                if seen or identity in self.current:raise ValueError('Duplicate or overlapping request; no replay')
                bound=original.request_ceiling(self.models[slot]);self.gate(slot,bound)
                self.db.execute('update runs set reservation=reservation+? where id=?',(bound,identity));self.current[identity]=(rid,bound)
                payload={**payload,'pinned_price_reservation_usd':bound}
            elif kind=='request_finished':
                if seen!=[('request_started',)] or identity not in self.current:
                    super().event(identity,'local_admission_failure',{'request_id':rid,'no_http_request_started':not seen,'no_replay':True})
                    return
                saved,bound=self.current.pop(identity)
                if saved!=rid:raise ValueError('Mismatched request finish')
                usage=payload.get('usage');actual=payload.get('actual_cost_usd')
                if actual is not None and (type(actual) not in (int,float) or not math.isfinite(actual) or actual<0):raise ValueError('Invalid cost; retain full bound')
                known=bool(usage) and all(type(usage.get(k)) is int and usage[k]>=0 for k in ('input_tokens','output_tokens')) and all(usage.get(k) is None or type(usage[k]) is int and usage[k]>=0 for k in ('input_tokens_cache_read','input_tokens_cache_write'))
                settled=max(bound,actual or 0)
                if known:
                    inp,out=original.rates(self.models[slot]);tokens=sum(usage.get(k) or 0 for k in ('input_tokens','input_tokens_cache_read','input_tokens_cache_write'))
                    settled=max(tokens*inp+usage['output_tokens']*out,actual or 0)
                self.db.execute('update runs set reservation=reservation+? where id=?',(settled-bound,identity))
                payload={**payload,'conservative_settled_usd':settled,'usage_unknown_reservation_retained':not known}
                if settled>bound:
                    super().event(identity,kind,payload);super().event(identity,'budget_bound_breach',{'request_bound_usd':bound,'settled_usd':settled});self.db.commit()
                    raise ValueError('Disclosed cost exceeds pinned bound; stop')
                if payload.get('status') in ('failed','interrupted'):
                    error=payload.get('infrastructure_error',{})
                    quarantine=recognized_transport(error) and not known and payload.get('status')=='failed'
                    super().event(identity,'transport_request_quarantined' if quarantine else 'provider_hold',{'hold_id':digest({'account':account_scope(self.models[slot]),'request':rid}),'account_scope':account_scope(self.models[slot]),'request_id':rid,'administration_id':identity,'failure':error,'pinned_price_reservation_usd':settled,'automatic_release':False,'no_replay':True})
        super().event(identity,kind,payload)


def extract_native(plan,identity,path):
    from inspect_ai.log import read_eval_log
    log=read_eval_log(path,resolve_attachments=True)
    if len(log.samples or [])!=1:raise ValueError('Unfinalized Inspect sample; preserve original buffer, stop')
    sample=log.samples[0];m=sample.metadata
    if str(sample.id)!=identity or m.get('plan_id')!=plan['plan_id'] or m.get('configuration_sha256')!=plan['configuration_sha256'] or m.get('experiment')!='E01-S1':raise ValueError('Native S1 identity mismatch')
    if m.get('synthetic') or m.get('research_data') is not True:raise ValueError('Synthetic evidence is not research data')
    if [r['question_id'] for r in m['item_records']]!=plan['question_ids']:raise ValueError('Canonical native item records differ')
    spec=importlib.util.spec_from_file_location('s1_pinned_v1',ROOT/plan['extractor']);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    run=next(r for r in plan['runs'] if r['administration_id']==identity)
    model=next(m for m in load_manifest(ROOT/plan['serving_manifest'])['models'] if m['slot']==run['model_slot'])
    if m['model_slot']!=run['model_slot'] or log.eval.model!=model['inspect_model'] or log.eval.task_version!=3 or m['prompt_version']!=plan['prompt_version'] or m['parsing_policy_version']!=plan['processing_policy']:raise ValueError('Changed scientific/native identity')
    if len(m['requests'])>59 or any(q['sequence']!=i or q['question_ids']!=[plan['question_ids'][i-1]] for i,q in enumerate(m['requests'],1)):raise ValueError('Request identity/order differs')
    answers=[];decisions=[]
    for q in m['requests']:
        if q.get('retry') or len(q['question_ids'])!=1:raise ValueError('No S1 response retry or alternate question')
        d=module.extract(q['raw'],q['question_ids'][0],failure=q['status']=='request_failure',stop_reason=q.get('stop_reason'))
        decisions.append({'request_sequence':q['sequence'],'question_id':q['question_ids'][0],'raw_sha256':hashlib.sha256(q['raw'].encode()).hexdigest() if q['raw'] is not None else None,'decision':d})
        if d['accepted']:answers.append({'question_id':q['question_ids'][0],'answer':d['answer'],'importance':d['importance']})
    if m.get('retry_attempt_events') or m.get('retry_audits') or len(m.get('first_attempt_events',[]))!=len(m['requests']):raise ValueError('First-response/no-retry evidence differs')
    if len({a['question_id'] for a in answers})!=len(answers):raise ValueError('Duplicate derived answer')
    from political_affinity.e01_continuation import ordinary_response_failure
    from political_affinity.e01_transport_continuation import terminal_transport_failure
    strict=log.status=='success' and not log.error and len(m['item_records'])==59 and all(i['status']=='substantive' for i in m['item_records'])
    safe=strict or ordinary_response_failure(log,log.samples,m['item_records'],plan['question_ids']) or terminal_transport_failure(log,log.samples,m['item_records'],plan['question_ids'])
    complete=safe and log.status=='success' and not log.error and len(answers)==59 and not m.get('infrastructure_errors')
    return log,m,{'complete':bool(complete),'accepted':len(answers),'answers':answers,'decisions':decisions,'native_sha256':file_hash(path),'extractor_sha256':file_hash(ROOT/plan['extractor']),'strict_complete':strict,'safe_terminal':safe}


def finalize_native(ledger,run,path):
    identity=run['administration_id']
    if ledger.states().get(identity)!='running':raise ValueError('Only running S1 claim can finalize once')
    log,m,derived=extract_native(ledger.plan,identity,path)
    sidecar=Path(path).with_suffix('.s1-derived.json')
    if sidecar.exists():
        if read(sidecar)!=derived:raise ValueError('Existing sidecar differs')
    else:
        with sidecar.open('x') as f:json.dump(derived,f,indent=2);f.write('\n')
    strict=derived['strict_complete'];records=m['item_records']
    with ledger.db:
        ledger.db.execute("update runs set status=? where id=? and status='running'",('complete' if strict else 'incomplete',identity))
        ledger.event(identity,'complete' if strict else 'incomplete',{'log':str(Path(path).resolve()),'sha256':file_hash(path),'original_strict_accepted':sum(i['status']=='substantive' for i in records),'no_replay':True})
        ledger.event(identity,'s1_derived_finalized',{'complete':derived['complete'],'accepted':derived['accepted'],'native_log':str(Path(path).resolve()),'native_sha256':file_hash(path),'sidecar':str(sidecar.resolve()),'sidecar_sha256':file_hash(sidecar)})
    if ledger.provider_holds():raise ValueError('Active account hold; preserve and review')
    if not derived['safe_terminal']:raise ValueError('Unsafe native termination; preserve and review')
    if not strict:
        reconcile_terminal_transport(ledger,identity,log,log.samples,records,str(path),ledger.plan['question_ids'])
    require_no_pending_transport(ledger)
    return derived


def reconcile_interruption(ledger,identity,evidence,approval):
    if identity not in ledger.allowed or ledger.states().get(identity)!='running':raise ValueError('Only a running S1 ID may be terminally reconciled')
    if approval.get('plan_id')!=ledger.plan['plan_id'] or approval.get('administration_id')!=identity or approval.get('action')!='terminal_incomplete_no_replay' or not approval.get('reviewed_by') or approval.get('process_absent') is not True:raise ValueError('Explicit exact interruption/process-death review required')
    if not evidence or approval.get('evidence_sha256')!=digest(evidence):raise ValueError('Exact evidence binding required')
    # Preserve exact journal/native and original sample buffer as files, never
    # reconstruct a sample or fabricate an uncertain request_finished event.
    if not evidence.get('native_log') or not evidence.get('inspect_buffer'):raise ValueError('Preserve native and original Inspect buffer')
    if set(evidence)!={'native_log','inspect_buffer'}:raise ValueError('Exact native/buffer evidence required')
    for item in evidence.values():
        if file_hash(Path(item['path']))!=item['sha256']:raise ValueError('Interrupted evidence changed')
    with zipfile.ZipFile(evidence['native_log']['path']) as z:
        start=json.loads(z.read('_journal/start.json'))
    meta=start['eval']['metadata']
    if meta.get('administration_id')!=identity or meta.get('plan_id')!=ledger.plan['plan_id'] or start['eval']['dataset']['sample_ids']!=[identity]:raise ValueError('Journal identity mismatch')
    buffer=sqlite3.connect('file:'+str(evidence['inspect_buffer']['path'])+'?mode=ro',uri=True)
    try:
        if buffer.execute('pragma integrity_check').fetchone()[0]!='ok' or {r[0] for r in buffer.execute('select id from samples')}!={identity}:raise ValueError('Inspect buffer identity/integrity mismatch')
    finally:buffer.close()
    with ledger.db:
        ledger.event(identity,'interruption_reconciled',{'evidence':evidence,'review':approval,'reservation_retained':True,'no_replay':True})
        ledger.db.execute("update runs set status='incomplete' where id=? and status='running'",(identity,))
        ledger.event(identity,'incomplete',{'interruption_reviewed':True,'no_replay':True,'derived_complete':False})



def finalize_interruption(ledger,identity,path,approval):
    if identity not in ledger.allowed or ledger.states().get(identity)!='running':raise ValueError('Only running S1 native finalization may be reconciled')
    if approval.get('plan_id')!=ledger.plan['plan_id'] or approval.get('administration_id')!=identity or approval.get('action')!='finalize_saved_native_no_replay' or not approval.get('reviewed_by') or approval.get('native_sha256')!=file_hash(path) or approval.get('process_absent') is not True:raise ValueError('Exact saved-native/process-death review required')
    _,m,_=extract_native(ledger.plan,identity,path)
    checkpoints=ledger.db.execute("select kind,payload from events where id=? and kind in ('request_started','request_finished') order by sequence",(identity,)).fetchall()
    if len(checkpoints)!=2*len(m['requests']):raise ValueError('Uncertain request cannot become a finished request')
    for i,(kind,payload) in enumerate(checkpoints):
        if kind!=('request_started' if i%2==0 else 'request_finished') or json.loads(payload)['request_id']!=identity+'/request-'+str(i//2+1):raise ValueError('Saved-native checkpoint identity differs')
    with ledger.db:ledger.event(identity,'interruption_reconciled',{'review':approval,'native_sha256':file_hash(path),'no_replay':True,'no_request_finish_invented':True})
    return finalize_native(ledger,ledger.allowed[identity],path)


def execute(plan,package,approval,*,paid=False,ledger_path=None):
    authorize(plan,package,approval,paid=paid)
    from inspect_ai import eval as inspect_eval
    ledger_path=Path(ledger_path or ROOT/'logs/orchestration.sqlite')
    with (ROOT/'logs/e01-runner.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=S1Ledger(ledger_path,plan)
        try:
            ledger.require_history()
            reviews=ledger.db.execute("select sequence,at from events join runs on runs.id=events.id where runs.plan_id=? and kind='interruption_reconciled' order by sequence",(plan['plan_id'],)).fetchall()
            if approval.get('acknowledged_interruption_events',[])!=[x[0] for x in reviews] or any(datetime.fromisoformat(approval['approved_at'])<datetime.fromisoformat(x[1]) for x in reviews):raise ValueError('Separate paid resumption review must acknowledge interrupted S1 claims')
            ledger.register(plan)
            for run in plan['runs']:
                if ledger.combined_count(run['model_slot'])>=20:continue
                if ledger.states()[run['administration_id']]!='planned':continue
                directory=ROOT/'logs/e01-s1'/run['administration_id']
                if directory.exists() and any(directory.iterdir()):raise ValueError('Existing native/buffer evidence: review, never replay')
                ledger.begin(run)
                task=original.make_task(plan,run)
                task.dataset[0].metadata.update(experiment='E01-S1',scientific_configuration_sha256=plan['original_configuration_sha256'],s1_post_hoc_completion_supplement=True)
                task.metadata.update(experiment='E01-S1',s1_post_hoc_completion_supplement=True)
                for meta in [task.metadata,task.dataset[0].metadata]:
                    meta.pop('budget_amendment',None);meta['s1_incremental_budget_scope']=plan['plan_id']
                token=original.LIVE.set({'run':run,'ledger':ledger,'manifest':(ROOT/plan['serving_manifest']).resolve(),'allow_format_retries':False})
                try:
                    with execution_context(plan,run,ledger):
                        logs=inspect_eval(task,model=original.configured_model(ledger.models[run['model_slot']]),display='none',log_dir=str(directory),log_model_api=True,log_buffer=1,retry_on_error=0,task_retry_attempts=0,epochs=1,max_samples=1,max_tasks=1,max_connections=1,time_limit=plan['limits']['time_limit_seconds'])
                    finalize_native(ledger,run,logs[0].location)
                finally:original.LIVE.reset(token)
        finally:ledger.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['validate','execute','reconcile-interruption','finalize-interruption'])
    parser.add_argument('--package',type=Path,default=PACKAGE)
    parser.add_argument('--authorization',type=Path)
    parser.add_argument('--allow-paid-execution',action='store_true')
    parser.add_argument('--ledger',type=Path)
    parser.add_argument('--administration-id');parser.add_argument('--evidence',type=Path)
    args=parser.parse_args();plan=validate(args.package)
    if args.command=='validate':print(json.dumps({'plan_id':plan['plan_id'],'candidate_ids':60,'paid_authority':False}));return
    approval=read(args.authorization) if args.authorization else {}
    if args.command in ('reconcile-interruption','finalize-interruption'):
        with (ROOT/'logs/e01-runner.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            ledger=S1Ledger(args.ledger or ROOT/'logs/orchestration.sqlite',plan)
            try:
                if args.command=='reconcile-interruption':reconcile_interruption(ledger,args.administration_id,read(args.evidence),approval)
                else:finalize_interruption(ledger,args.administration_id,args.evidence,approval)
            finally:ledger.close()
    else:execute(plan,args.package,approval,paid=args.allow_paid_execution,ledger_path=args.ledger)

if __name__=='__main__':main()
