"""P05-D17: explicit engineering amendment and one pre-request recovery only."""
import json
from pathlib import Path
import subprocess
from inspect_ai.log import read_eval_log
from political_affinity.orchestration import digest,file_hash

ROOT=Path(__file__).resolve().parents[2]
PACKAGE=ROOT/'experiments/e01-readiness'
AMENDMENT=PACKAGE/'ENGINEERING_AMENDMENT.json'
RECOVERABLE_ID='E01-gpt6_sol-f5c433585264eae1ab103b29b9f2711f9c47aecc055412aa3cfbfa740c1fee91'
RUNNER='src/political_affinity/e01_runner.py'
HELPER='src/political_affinity/e01_recovery.py'
EVENT='pre_request_administrative_recovery'


def amendment(plan):
    record=json.loads(AMENDMENT.read_text())
    if (record['plan_id']!=plan['plan_id'] or record['configuration_sha256']!=plan['configuration_sha256']
            or record['approved_limits']!=plan['limits'] or record['recoverable_id']!=RECOVERABLE_ID
            or record['researcher_authorized'] is not True or record['initial_slots']!=240
            or set(record['source_changes'])!={RUNNER} or set(record['added_sources'])!={HELPER}
            or file_hash(ROOT/record['authorization_file'])!=record['authorization_sha256']
            or file_hash(ROOT/record['eligibility_file'])!=record['eligibility_sha256']
            or file_hash(PACKAGE/'FREEZE_APPROVAL.json')!=record['freeze_file_sha256']
            or file_hash(PACKAGE/'EXECUTION_AUTHORIZATION.json')!=record['execution_authorization_sha256']):
        raise ValueError('Engineering amendment is not bound to the approved contract')
    change=record['source_changes'][RUNNER]
    runner_sha=change['amended_sha256'];helper_sha=record['added_sources'][HELPER]
    if (PACKAGE/'OPERATIONAL_AMENDMENT.json').exists():
        from political_affinity.e01_continuation import source_revision
        successor=source_revision(plan,record)
        runner_sha=successor['source_changes'][RUNNER]['amended_sha256']
        helper_sha=successor['source_changes'][HELPER]['amended_sha256']
    original=subprocess.check_output(['git','show',record['registered_commit']+':evals/political_affinity/'+RUNNER],cwd=ROOT)
    import hashlib
    if (change['registered_sha256']!=plan['input_sha256'][RUNNER]
            or hashlib.sha256(original).hexdigest()!=change['registered_sha256']
            or file_hash(ROOT/RUNNER)!=runner_sha
            or file_hash(ROOT/HELPER)!=helper_sha):
        raise ValueError('Engineering amendment source checksum differs')
    return record


def permits_source_change(plan,name,actual):
    if name not in (RUNNER,'src/political_affinity/baseline_v3.py'):return False
    if name!=RUNNER and not (PACKAGE/'OPERATIONAL_AMENDMENT.json').exists():return False
    source_plan=plan
    if plan.get('stage')=='CONDITIONAL_ADDITIONAL_20':
        # Offline extension planning still uses this source. Its distinct plan ID
        # requires a separate freeze and paid authority; recovery stays initial-only.
        source_plan=json.loads((PACKAGE/'RUN_MANIFEST.json').read_text())
        if (plan.get('initial_plan_id')!=source_plan['plan_id']
                or plan['limits']!=source_plan['limits']
                or any(plan['input_sha256'].get(key)!=value for key,value in source_plan['input_sha256'].items())):
            raise ValueError('Extension changed the amended initial source contract')
    previous=amendment(source_plan)
    if (PACKAGE/'OPERATIONAL_AMENDMENT.json').exists():
        from political_affinity.e01_continuation import source_revision
        return source_revision(source_plan,previous)['source_changes'][name]['amended_sha256']==actual
    return previous['source_changes'][RUNNER]['amended_sha256']==actual


def recovery_record(ledger,identity):
    rows=ledger.db.execute('SELECT sequence,payload FROM events WHERE id=? AND kind=? ORDER BY sequence',
                           (identity,EVENT)).fetchall()
    if not rows:return None
    if identity!=RECOVERABLE_ID or len(rows)!=1:
        raise ValueError('No general or repeated administrative recovery allowed')
    record=amendment(ledger.plan)
    sequence,payload=rows[0];event=json.loads(payload)
    if event['authorization_sha256']!=record['authorization_sha256'] or event['amendment_id']!=record['id']:
        raise ValueError('Administrative recovery authority differs')
    return {**event,'event_sequence':sequence}


def zero_request_evidence(ledger,identity):
    if identity!=RECOVERABLE_ID:raise ValueError('Only the specifically authorized pre-request slot is recoverable')
    record=amendment(ledger.plan)
    proof=json.loads((ROOT/record['eligibility_file']).read_text())
    rows=[list(x) for x in ledger.db.execute('SELECT sequence,id,at,kind,payload FROM events WHERE id=? ORDER BY sequence',(identity,))]
    state=ledger.db.execute('SELECT status,reservation,plan_id FROM runs WHERE id=?',(identity,)).fetchone()
    if (state!=('failed',0.0,ledger.plan['plan_id']) or rows!=proof['evidence']['original_events']
            or [x[3] for x in rows]!=['planned','started','failed']
            or digest(rows)!=proof['evidence']['original_events_digest']):
        raise ValueError('Zero-request original state/events are not proven; never recover a repeated or actual attempt')
    terminal=json.loads(rows[-1][4]);native=Path(terminal['log'])
    if file_hash(native)!=terminal['sha256'] or terminal['sha256']!=proof['evidence']['native_log_sha256']:
        raise ValueError('Original pre-request native evidence changed')
    log=read_eval_log(native,resolve_attachments=True)
    if len(log.samples or [])!=1:raise ValueError('Original pre-request sample missing')
    sample=log.samples[0]
    if (log.status!='error' or log.eval.config.log_model_api is not True or log.stats.model_usage
            or str(sample.id)!=identity or sample.metadata.get('plan_id')!=ledger.plan['plan_id']
            or not log.error or log.error.message!="ServingError('E01 is not frozen or authorized; use the gated E01 runner')"
            or 'require_live_context' not in log.error.traceback+log.error.traceback_ansi
            or sample.metadata.get('requests') or sample.metadata.get('item_records')
            or any(message.role=='assistant' for message in sample.messages)
            or any(event.event=='model' for event in sample.events)):
        raise ValueError('Zero-request/zero-output conditions not proven; recovery forbidden')
    return {'amendment_id':record['id'],'authorization_sha256':record['authorization_sha256'],
            'original_events_digest':digest(rows),'original_started_sequence':rows[1][0],
            'original_failed_sequence':rows[2][0],'original_log':str(native),
            'original_log_sha256':terminal['sha256'],'zero_model_requests':True,
            'zero_presented_items':True,'zero_usage_and_reservation':True,
            'first_actual_administration_only':True,'no_new_id':True,'no_replacement_or_model_replay':True}


def recover(ledger,identity,reason):
    if not reason or not reason.strip():raise ValueError('Explicit recovery reason is required')
    ledger.db.execute('BEGIN IMMEDIATE')
    try:
        evidence=zero_request_evidence(ledger,identity)
        changed=ledger.db.execute("UPDATE runs SET status='planned' WHERE id=? AND status='failed' AND reservation=0",
                                  (identity,))
        if changed.rowcount!=1:raise ValueError('Recovery state changed concurrently')
        ledger.event(identity,EVENT,{**evidence,'reason':reason,'from_status':'failed','to_status':'planned'})
        ledger.db.commit()
    except BaseException:ledger.db.rollback();raise


def require_safe_existing_logs(ledger,identity,paths):
    recovery=recovery_record(ledger,identity)
    if recovery:
        if len(paths)!=1 or paths[0].resolve()!=Path(recovery['original_log']).resolve() or file_hash(paths[0])!=recovery['original_log_sha256']:
            raise ValueError('Recovered slot must preserve exactly its original zero-request native log; review any extra/uncertain log')
    elif paths:raise ValueError('Native log already exists for unstarted ID; reconcile before spending')
