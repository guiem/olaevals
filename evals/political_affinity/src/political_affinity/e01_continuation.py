"""P05-D19: prospective dispatch policy; scientific response processing unchanged."""
import json
import hashlib
import subprocess
from pathlib import Path
from political_affinity.orchestration import file_hash

ROOT=Path(__file__).resolve().parents[2]
PACKAGE=ROOT/'experiments/e01-readiness'
AMENDMENT=PACKAGE/'OPERATIONAL_AMENDMENT.json'
SOURCES=('src/political_affinity/e01_runner.py','src/political_affinity/e01_recovery.py',
         'src/political_affinity/baseline_v3.py')
HELPER='src/political_affinity/e01_continuation.py'


def source_revision(plan,previous):
    record=json.loads(AMENDMENT.read_text())
    if (record['id']!='P05-D19-operational-amendment-2'
            or record['researcher_authorized'] is not True
            or record['plan_id']!=plan['plan_id']
            or record['configuration_sha256']!=plan['configuration_sha256']
            or record['approved_limits']!=plan['limits']
            or record['previous_amendment_sha256']!=file_hash(PACKAGE/'ENGINEERING_AMENDMENT.json')
            or record['previous_amendment_id']!=previous['id']
            or record['before_started_slots']!=47 or record['remaining_slots']!=193
            or record['response_generation_retries_authorized'] is not False
            or set(record['source_changes'])!=set(SOURCES)
            or set(record['added_sources'])!={HELPER}
            or file_hash(ROOT/record['authorization_file'])!=record['authorization_sha256']
            or file_hash(ROOT/record['before_ledger_file'])!=record['before_ledger_sha256']
            or file_hash(PACKAGE/'FREEZE_APPROVAL.json')!=record['freeze_file_sha256']
            or file_hash(PACKAGE/'EXECUTION_AUTHORIZATION.json')!=record['execution_authorization_sha256']):
        raise ValueError('Operational amendment is not bound to the approved contract')
    before=json.loads((ROOT/record['before_ledger_file']).read_text())
    if (before['states']!={'complete':46,'incomplete':1,'planned':193}
            or record['remaining_ids']!=before['unstarted_ids']
            or len(set(record['remaining_ids']))!=193
            or set(record['remaining_ids'])-set(r['administration_id'] for r in plan['runs'])
            or before['no_running_or_uncertain_claims'] is not True):
        raise ValueError('Operational amendment changed the original remaining slots')
    from political_affinity.e01_transport_continuation import enabled, source_revision as transport_revision
    successor=transport_revision(plan,record) if enabled() else None
    effective=json.loads(json.dumps(record))
    if successor:
        for name,change in successor['source_changes'].items():
            if name in effective['source_changes']:
                effective['source_changes'][name]['amended_sha256']=change['amended_sha256']
            elif name==HELPER:effective['added_sources'][name]=change['amended_sha256']
    for name in SOURCES:
        change=record['source_changes'][name]
        old=subprocess.check_output(['git','show','e01-engineering-amendment-1:evals/political_affinity/'+name],cwd=ROOT)
        expected=(previous['source_changes'][name]['amended_sha256'] if name==SOURCES[0]
                  else previous['added_sources'][name] if name==SOURCES[1]
                  else plan['input_sha256'][name])
        if (change['previous_sha256']!=expected or hashlib.sha256(old).hexdigest()!=expected
                or file_hash(ROOT/name)!=effective['source_changes'][name]['amended_sha256']):
            raise ValueError('Operational amendment source checksum differs')
    if file_hash(ROOT/HELPER)!=effective['added_sources'][HELPER]:
        raise ValueError('Operational continuation helper checksum differs')
    return effective


def ordinary_response_failure(log,samples,records,question_ids):
    """Require successful verified transport and a whole, intact administration."""
    if log.status!='success' or log.error or len(samples)!=1:return False
    metadata=samples[0].metadata
    requests=metadata.get('requests',[])
    serving=metadata.get('serving_calls',[])
    return (len(records)==59 and [r['question_id'] for r in records]==question_ids
        and all(r['status'] in ('substantive','malformed','refusal','missing','skip')
                and r.get('original_status')!='not_attempted'
                and r.get('original_request') is not None
                and not r.get('infrastructure_error') for r in records)
        and not metadata.get('infrastructure_errors')
        and len(requests)==59 and len(serving)==59
        and all(not r.get('retry') for r in requests)
        and all(r['status'] in ('valid','malformed','refusal','missing')
                and r.get('stop_reason') in ('stop','content_filter') for r in requests)
        and all(r['status']=='verified' for r in serving))
