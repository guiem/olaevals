"""P05-D23: explicit Mistral cap override; immutable scientific plan retained."""
import copy
import hashlib
import json
import subprocess
from pathlib import Path
from political_affinity.orchestration import file_hash

ROOT=Path(__file__).resolve().parents[2]
PACKAGE=ROOT/'experiments/e01-readiness'
AMENDMENT=PACKAGE/'BUDGET_AMENDMENT.json'
ID='P05-D23-budget-amendment-4'
RUNNER='src/political_affinity/e01_runner.py'
TRANSPORT='src/political_affinity/e01_transport_continuation.py'
HELPER='src/political_affinity/e01_budget_amendment.py'
HOLD='d90e012f5927f54ce7b62453a2c4a79bafce4c411a348bcc9dc4c1c08e58d2a9'


def enabled():
    return AMENDMENT.exists()


def record(plan):
    r=json.loads(AMENDMENT.read_text())
    limits=copy.deepcopy(plan['limits'])
    limits['per_model_usd']['mistral_large4']=40
    if (r['id']!=ID or r['researcher_authorized'] is not True
            or plan['stage']!='INITIAL_20_ONLY' or r['plan_id']!=plan['plan_id']
            or r['configuration_sha256']!=plan['configuration_sha256']
            or r['registered_limits']!=plan['limits'] or r['effective_limits']!=limits
            or limits['total_usd']!=380 or plan['limits']['per_model_usd']['mistral_large4']!=26
            or r['before_started_slots']!=196 or r['remaining_slots']!=44
            or r['hold_id']!=HOLD or r['no_replay_or_replacement'] is not True
            or r['manifest_sha256']!=file_hash(PACKAGE/'RUN_MANIFEST.json')
            or r['previous_amendment_sha256']!=file_hash(PACKAGE/'TRANSPORT_AMENDMENT.json')
            or file_hash(ROOT/r['authorization_file'])!=r['authorization_sha256']
            or file_hash(PACKAGE/'FREEZE_APPROVAL.json')!=r['freeze_file_sha256']
            or file_hash(PACKAGE/'EXECUTION_AUTHORIZATION.json')!=r['execution_authorization_sha256']):
        raise ValueError('Budget amendment differs from explicit44-slot/$40/$380 authority')
    return r


def effective_limits(plan):
    return record(plan)['effective_limits'] if enabled() else plan['limits']


def source_revision(plan,previous):
    r=record(plan)
    if (set(r['source_changes'])!={RUNNER,TRANSPORT}
            or set(r['added_sources'])!={HELPER}
            or r['previous_amendment_id']!=previous['id']
            or file_hash(ROOT/r['before_ledger_file'])!=r['before_ledger_sha256']
            or file_hash(ROOT/r['before_backup_file'])!=r['before_backup_sha256']):
        raise ValueError('Budget amendment source/evidence scope differs')
    for name,change in r['source_changes'].items():
        old=subprocess.check_output(['git','show','e01-operational-amendment-3:evals/political_affinity/'+name],cwd=ROOT)
        expected=(previous['source_changes'][name]['amended_sha256'] if name==RUNNER else previous['added_sources'][name])
        if (hashlib.sha256(old).hexdigest()!=expected or change['previous_sha256']!=expected
                or file_hash(ROOT/name)!=change['amended_sha256']):
            raise ValueError('Budget amendment source checksum differs')
    if file_hash(ROOT/HELPER)!=r['added_sources'][HELPER]:
        raise ValueError('Budget amendment helper checksum differs')
    before=json.loads((ROOT/r['before_ledger_file']).read_text())
    if (before['states']!={'complete':165,'incomplete':31,'planned':44}
            or r['remaining_ids']!=before['remaining_ids'] or len(set(r['remaining_ids']))!=44
            or set(r['remaining_ids'])-set(x['administration_id'] for x in plan['runs'])):
        raise ValueError('Budget amendment changed original remaining slots')
    return r


def require_resume_scope(ledger):
    r=record(ledger.plan);before=json.loads((ROOT/r['before_ledger_file']).read_text())
    rows=[list(x) for x in ledger.db.execute('SELECT events.* FROM events JOIN runs ON events.id=runs.id WHERE runs.plan_id=? AND sequence<=? ORDER BY sequence',(ledger.plan['plan_id'],before['event_prefix'][-1][0]))]
    if rows!=before['event_prefix']:raise ValueError('Pre-budget-amendment history changed')
    states=dict(ledger.db.execute('SELECT id,status FROM runs WHERE plan_id=?',(ledger.plan['plan_id'],)))
    if set(states)!=set(x['administration_id'] for x in ledger.plan['runs']):
        raise ValueError('Original240 identities differ')
    for identity,status in before['terminal_states'].items():
        row=ledger.db.execute('SELECT reservation FROM runs WHERE id=?',(identity,)).fetchone()
        if states[identity]!=status or row[0]!=before['reservations'][identity]:
            raise ValueError('Prior terminal observation/reservation changed')
    if any(i not in r['remaining_ids'] for i,s in states.items() if s=='planned'):
        raise ValueError('Only44 original never-started slots are authorized')
    for name,expected in before['native_sha256'].items():
        if file_hash(ROOT/name)!=expected:raise ValueError('Prior native evidence changed')
    releases=ledger.db.execute("SELECT payload FROM events WHERE kind='provider_hold_released' AND json_extract(payload,'$.hold_id')=?",(HOLD,)).fetchall()
    if len(releases)!=1 or r['authorization_sha256'] not in json.loads(releases[0][0]).get('reason',''):
        raise ValueError('Require exact separately approved P05-I22 hold-release receipt')
