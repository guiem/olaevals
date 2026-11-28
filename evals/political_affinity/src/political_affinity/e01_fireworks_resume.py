"""P05-D30: explicit continuation of14 untouched originals after P05-I29.

Adds a narrower authorization gate, then invokes the unchanged D28 dispatcher.
Never reconstructs a native log or resumes an interrupted administration.
"""
import argparse
import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path
from political_affinity import e01_fireworks_runner as fw
from political_affinity.e01_transport_continuation import require_no_pending_transport

ROOT=fw.ROOT
OUT=ROOT/'experiments/e01-execution/fireworks-continuation-2026-10-26'
AUTH=OUT/'EXECUTION_AUTHORIZATION.json'
BEFORE=ROOT/'experiments/e01-execution/stop-2026-10-26-fireworks-dispatcher-death/ledger-after-reconciliation.sqlite'
ID='P05-D30-fireworks-continuation'


def check(path,*,db_path=None):
    a=json.loads(path.read_text());p=json.loads((fw.PACKAGE/'RUN_MANIFEST.json').read_text());r=fw.record()
    if (a!=json.loads(AUTH.read_text()) or a['id']!=ID or a['paid_execution_authorized'] is not True
            or a['plan_id']!=p['plan_id'] or a['configuration_sha256']!=p['configuration_sha256']
            or a['provider_amendment_sha256']!=fw.file_hash(fw.AMENDMENT)
            or a['serving_sha256']!=fw.file_hash(fw.SERVING)
            or a['maximum_administrations']!=14 or len(set(a['remaining_ids']))!=14
            or a['total_cap_usd']!=380 or a['kimi_cap_usd']!=69
            or a['provider']!='Fireworks' or a['router_endpoint']!='fireworks/us'
            or a['no_replay_or_replacement'] is not True):
        raise ValueError('Separate exact14 continuation authority differs')
    for name,h in a['files_sha256'].items():
        if fw.file_hash(ROOT/name)!=h:raise ValueError('Continuation authority/evidence changed: '+name)
    db=sqlite3.connect('file:'+str((db_path or ROOT/'logs/orchestration.sqlite').resolve())+'?mode=ro',uri=True)
    old=sqlite3.connect('file:'+str(BEFORE)+'?mode=ro&immutable=1',uri=True)
    try:
        if db.execute('select * from runs order by id').fetchall()!=old.execute('select * from runs order by id').fetchall():
            raise ValueError('Expected unchanged226 observations and14 untouched slots')
        if db.execute('select * from events order by sequence').fetchall()!=old.execute('select * from events order by sequence').fetchall():
            raise ValueError('Expected original event history through41776, with no new claims')
        pending={i for i, in db.execute("select id from runs where plan_id=? and status='planned'",(p['plan_id'],))}
        if pending!=set(a['remaining_ids']) or not pending<=set(r['remaining_ids']):raise ValueError('Exactly14 original unstarted IDs required')
        states=dict(db.execute('select status,count(*) from runs where plan_id=? group by status',(p['plan_id'],)))
        if states!={'complete':176,'incomplete':50,'planned':14}:raise ValueError('Unexpected current states/in-flight claim')
        ledger=fw.ProviderLedger.__new__(fw.ProviderLedger);ledger.plan=p;ledger.db=db
        if ledger.provider_holds():raise ValueError('Active account hold; no release authorized')
        require_no_pending_transport(ledger)
        for name,h in a['prior_native_sha256'].items():
            if fw.file_hash(ROOT/name)!=h:raise ValueError('Prior native log changed')
        unresolved=[json.loads(q) for q, in db.execute("select payload from events where sequence=41775 and kind='request_started'")]
        if len(unresolved)!=1 or unresolved[0]['pinned_price_reservation_usd']!=5.455872:raise ValueError('Full uncertain request57 reservation must remain')
        if db.execute("select 1 from events where sequence>41775 and kind='request_finished'").fetchone():raise ValueError('Do not fabricate/replay uncertain request57')
        amounts=dict(db.execute('select model,sum(reservation) from runs where plan_id=? group by model',(p['plan_id'],)))
        limits=r['limits'];ceiling=fw.original.request_ceiling(next(x for x in fw.load_manifest(fw.SERVING)['models'] if x['slot']=='kimi_k3'))
        if sum(amounts.values())+ceiling>380 or amounts['kimi_k3']+ceiling>69:raise ValueError('Budget gate before continuation')
        return {'states':states,'remaining_ids':a['remaining_ids'],'prior226_and_all_events_unchanged':True,'unknown_request57_full_reservation_retained':True,'conservative_usd':sum(amounts.values()),'no_account_hold':True}
    finally:db.close();old.close()


def require_committed(a):
    fw.require_committed()
    for name in list(a['files_sha256'])+[str(AUTH.relative_to(ROOT))]:
        raw=subprocess.check_output(['git','show','HEAD:evals/political_affinity/'+name],cwd=ROOT)
        if raw!=(ROOT/name).read_bytes():raise ValueError('Continuation must be committed before generation')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['check','execute']);parser.add_argument('--authorization',type=Path,required=True);parser.add_argument('--allow-paid-execution',action='store_true');args=parser.parse_args()
    evidence=check(args.authorization)
    if args.command=='check':print(json.dumps(evidence));return
    if not args.allow_paid_execution:raise ValueError('Explicit paid flag required')
    a=json.loads(args.authorization.read_text());require_committed(a)
    p=json.loads((fw.PACKAGE/'RUN_MANIFEST.json').read_text());freeze=json.loads((fw.PACKAGE/'FREEZE_APPROVAL.json').read_text());parent=json.loads(fw.AUTHORIZATION.read_text())
    # D28's18-ID gate is retained as the outer bound. This exact14 gate excludes
    # all four already-attempted Fireworks IDs; atomic original claims enforce it.
    fw.execute(p,freeze=freeze,approval=parent,paid=True,max_runs=18,model_slots=['kimi_k3'])


if __name__=='__main__':main()
