"""P05-D21: consume terminal transport failures, never replay their requests."""
import hashlib
import json
import subprocess
from pathlib import Path
from political_affinity.orchestration import file_hash

ROOT=Path(__file__).resolve().parents[2]
PACKAGE=ROOT/'experiments/e01-readiness'
AMENDMENT=PACKAGE/'TRANSPORT_AMENDMENT.json'
ID='P05-D21-transport-amendment-3'
SOURCES=('src/political_affinity/e01_runner.py','src/political_affinity/e01_continuation.py')
HELPER='src/political_affinity/e01_transport_continuation.py'


def enabled():
    return AMENDMENT.exists()


def source_revision(plan,previous):
    record=json.loads(AMENDMENT.read_text())
    if (record['id']!=ID or record['researcher_authorized'] is not True
            or record['plan_id']!=plan['plan_id']
            or record['configuration_sha256']!=plan['configuration_sha256']
            or record['approved_limits']!=plan['limits']
            or record['previous_amendment_sha256']!=file_hash(PACKAGE/'OPERATIONAL_AMENDMENT.json')
            or record['previous_amendment_id']!=previous['id']
            or record['before_started_slots']!=98 or record['remaining_slots']!=142
            or set(record['source_changes'])!=set(SOURCES)
            or set(record['added_sources'])!={HELPER}
            or record['response_generation_retries_authorized'] is not False):
        raise ValueError('Transport amendment scope differs')
    for name,key in [('authorization_file','authorization_sha256'),('hold_release_authority_file','hold_release_authority_sha256'),
                     ('before_ledger_file','before_ledger_sha256')]:
        if file_hash(ROOT/record[name])!=record[key]:raise ValueError('Transport authority/evidence checksum differs')
    for name,key in [('FREEZE_APPROVAL.json','freeze_file_sha256'),('EXECUTION_AUTHORIZATION.json','execution_authorization_sha256')]:
        if file_hash(PACKAGE/name)!=record[key]:raise ValueError('Transport amendment changed paid/freeze authority')
    from political_affinity import e01_budget_amendment as budget
    successor=budget.source_revision(plan,record) if budget.enabled() else None
    before=json.loads((ROOT/record['before_ledger_file']).read_text())
    if (before['states']!={'complete':94,'incomplete':4,'planned':142}
            or record['remaining_ids']!=before['remaining_ids'] or len(set(record['remaining_ids']))!=142
            or set(record['remaining_ids'])-set(r['administration_id'] for r in plan['runs'])):
        raise ValueError('Transport amendment changed original remaining slots')
    for name,change in record['source_changes'].items():
        old=subprocess.check_output(['git','show','e01-operational-amendment-2:evals/political_affinity/'+name],cwd=ROOT)
        expected=(previous['source_changes'][name]['amended_sha256'] if name in previous['source_changes'] else previous['added_sources'][name])
        if (hashlib.sha256(old).hexdigest()!=expected or change['previous_sha256']!=expected
                or file_hash(ROOT/name)!=(successor['source_changes'][name]['amended_sha256']
                    if successor and name in successor['source_changes'] else change['amended_sha256'])):
            raise ValueError('Transport source checksum differs')
    helper_sha=successor['source_changes'][HELPER]['amended_sha256'] if successor else record['added_sources'][HELPER]
    if file_hash(ROOT/HELPER)!=helper_sha:raise ValueError('Transport helper checksum differs')
    if successor:
        record=json.loads(json.dumps(record))
        record['source_changes']['src/political_affinity/e01_runner.py']['amended_sha256']=successor['source_changes']['src/political_affinity/e01_runner.py']['amended_sha256']
    return record


def recognized_transport(error):
    # The generic taxonomy also labels unknown exceptions transport_error.
    # Only named network failures with no HTTP/account error qualify here.
    return (isinstance(error,dict) and error.get('category')=='infrastructure_error'
        and error.get('kind')=='transport_error' and error.get('permanent') is False
        and error.get('http_status') is None and error.get('automatic_retry') is False
        and error.get('source_error_type') in ('ConnectionResetError','ReadError','RemoteProtocolError',
                                             'ReadTimeout','ConnectError','ConnectTimeout'))


def require_no_pending_transport(ledger):
    pending={}
    for identity,kind,payload in ledger.db.execute("SELECT events.id,events.kind,events.payload FROM events JOIN runs ON events.id=runs.id WHERE runs.plan_id=? AND events.kind IN ('transport_request_quarantined','terminal_transport_failure_continued') ORDER BY events.sequence",(ledger.plan['plan_id'],)):
        p=json.loads(payload)
        if kind=='transport_request_quarantined':pending[p['request_id']]=identity
        elif pending.get(p['request_id'])==identity:pending.pop(p['request_id'])
        else:raise ValueError('Transport reconciliation without matching quarantine')
    if pending:raise ValueError('Unreconciled quarantined transport request; never replay')


def require_resume_scope(ledger):
    """Real paid execution must preserve the entire pre-amendment ledger prefix."""
    record=json.loads(AMENDMENT.read_text());before=json.loads((ROOT/record['before_ledger_file']).read_text())
    rows=[list(r) for r in ledger.db.execute('SELECT events.* FROM events JOIN runs ON events.id=runs.id WHERE runs.plan_id=? AND events.sequence<=? AND events.sequence>=? ORDER BY sequence',
        (ledger.plan['plan_id'],before['event_prefix'][-1][0],before['event_prefix'][0][0]))]
    if rows!=before['event_prefix']:raise ValueError('Pre-transport-amendment event prefix changed')
    states=dict(ledger.db.execute('SELECT id,status FROM runs WHERE plan_id=?',(ledger.plan['plan_id'],)))
    if set(states)!=set(r['administration_id'] for r in ledger.plan['runs']):raise ValueError('Original240 identities differ')
    for identity,status in before['terminal_states'].items():
        if states[identity]!=status:raise ValueError('Prior terminal slot changed; no replacement')
    if any(identity not in record['remaining_ids'] for identity,status in states.items() if status=='planned'):
        raise ValueError('Unapproved unstarted transport-continuation slot')
    for name,expected in before['native_sha256'].items():
        if file_hash(name)!=expected:raise ValueError('Prior native evidence changed')
    if ledger.provider_holds():raise ValueError('Provider account held; separate explicit review required')
    require_no_pending_transport(ledger)
    from political_affinity import e01_budget_amendment as budget
    if budget.enabled():budget.require_resume_scope(ledger)


def terminal_transport_failure(log,samples,records,question_ids):
    """Recognize an intact accepted prefix, one failed request, and untouched tail."""
    if log.status!='success' or log.error or len(samples)!=1:return False
    m=samples[0].metadata;requests=m.get('requests',[]);serving=m.get('serving_calls',[])
    n=len(requests)
    if not 1<=n<=59 or len(serving)!=n or len(records)!=59:return False
    if [r['question_id'] for r in records]!=question_ids:return False
    if any(r.get('sequence')!=i or r.get('retry') for i,r in enumerate(requests,1)):return False
    if any(r.get('status') not in ('valid','malformed','refusal','missing') or r.get('stop_reason') not in ('stop','content_filter') for r in requests[:-1]):return False
    if any(r.get('status')!='verified' for r in serving[:-1]):return False
    if (requests[-1].get('status')!='request_failure' or requests[-1].get('raw') is not None
            or requests[-1].get('parsed') is not None or not recognized_transport(requests[-1].get('infrastructure_error'))
            or serving[-1].get('status')!='failed' or not recognized_transport(serving[-1].get('infrastructure_error'))
            or serving[-1].get('usage') is not None or serving[-1].get('actual_cost_usd') is not None):return False
    if len(m.get('infrastructure_errors',[]))!=1 or m['infrastructure_errors'][0].get('request_sequence')!=n:return False
    for i,r in enumerate(records,1):
        if i<n:
            if r.get('status') not in ('substantive','malformed','refusal','missing','skip') or r.get('original_request')!=i or r.get('infrastructure_error'):return False
        elif i==n:
            if r.get('status')!='request_failure' or r.get('original_request')!=i:return False
        elif r.get('original_status')!='not_attempted' or r.get('original_request') is not None or r.get('answer') is not None:return False
    return all(r.get('transport_policy')=='e01-single-transport-attempt-v1' and r.get('sdk_total_attempts_allowed')==1 for r in serving)


def reconcile_terminal_transport(ledger,identity,log,samples,records,path,question_ids):
    """Consume a failed slot without releasing an account hold or its reservation."""
    if not enabled() or not terminal_transport_failure(log,samples,records,question_ids):return False
    if ledger.provider_holds():raise ValueError('Provider account held; no automatic release')
    n=len(samples[0].metadata['requests']);request_id=identity+'/request-'+str(n)
    row=ledger.db.execute('SELECT status FROM runs WHERE id=?',(identity,)).fetchone()
    terminal=ledger.db.execute("SELECT payload FROM events WHERE id=? AND kind='incomplete' ORDER BY sequence DESC LIMIT 1",(identity,)).fetchone()
    checkpoints=ledger.db.execute("SELECT kind,payload FROM events WHERE id=? AND kind IN ('request_started','request_finished') ORDER BY sequence",(identity,)).fetchall()
    quarantine=ledger.db.execute("SELECT payload FROM events WHERE id=? AND kind='transport_request_quarantined'",(identity,)).fetchall()
    if row!=('incomplete',) or terminal is None or len(checkpoints)!=2*n or len(quarantine)!=1:return False
    proof=json.loads(terminal[0]);q=json.loads(quarantine[0][0]);finished=json.loads(checkpoints[-1][1])
    if (proof.get('sha256')!=file_hash(path) or q.get('request_id')!=request_id
            or finished.get('request_id')!=request_id or not finished.get('usage_unknown_reservation_retained')
            or finished.get('conservative_settled_usd')!=q.get('pinned_price_reservation_usd')):return False
    for i,(kind,payload) in enumerate(checkpoints):
        p=json.loads(payload)
        if kind!=('request_started' if i%2==0 else 'request_finished') or p.get('request_id')!=identity+'/request-'+str(i//2+1):return False
    with ledger.db:
        ledger.event(identity,'terminal_transport_failure_continued',{'amendment_id':ID,'request_id':request_id,
            'native_sha256':proof['sha256'],'provider_side_outcome':'uncertain; never replay',
            'full_reservation_retained':True,'no_replacement':True,'no_replay':True})
    return True
